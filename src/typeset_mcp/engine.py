"""Typst compilation engine and the typeset pipeline.

Build artifacts land next to the Markdown source as <stem>.build.typ and
<stem>.build.pdf so relative asset paths resolve and the agent can read
the generated Typst source; publish_document turns a draft into the
final file.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

import typst
from pypdf import PdfReader

from .errors import TypesetError
from .imagefetch import localize_images
from .imageresize import batch_optimize
from .mdconvert import TABLE_SPACING_SLOT, markdown_to_typst, relocate_image_paths
from .mdlint import validate_markdown
from .nbsp import loosen_lists
from .pageindex import indexed_source, index_settings_error, verify_index
from .publish import _fingerprint
from .quality import near_empty_pages, page_geometry, pagination_cost, sparse_pages

_cache_dir: Path | None = None


def set_cache_dir(path: Path) -> None:
    global _cache_dir
    _cache_dir = Path(path)


def cache_dir() -> Path:
    """Package cache; a project-local default because the system default
    temporary location is not reliably writable on Windows."""
    return _cache_dir or Path.cwd() / ".typeset-cache"


def default_font_paths() -> list[str]:
    if sys.platform == "win32":
        return [r"C:\Windows\Fonts"]
    if sys.platform == "darwin":
        return ["/System/Library/Fonts", "/Library/Fonts"]
    return ["/usr/share/fonts", "/usr/local/share/fonts"]


# Typst packages shipped inside the wheel, laid out as Typst looks for them:
# preview/<name>/<version>/. Converting a document that has math, or a Mermaid
# diagram, adds an import of such a package, and compiling it would otherwise
# fetch it over the network on first use. typst.compile has no timeout, so an
# offline user would wait for ever with no error. Given here as package_path, a
# shipped package resolves locally; one that is not shipped still downloads into
# the cache, so documents that use other packages keep working.
SHIPPED_PACKAGES = Path(__file__).resolve().parent / "data" / "typst-packages"


def shipped_package_path() -> str | None:
    """Where shipped Typst packages live, or None when none are installed."""
    return str(SHIPPED_PACKAGES) if (SHIPPED_PACKAGES / "preview").is_dir() else None


def compile_pdf(
    source: Path,
    output: Path,
    *,
    font_paths: list[str] | None = None,
    package_cache_path: Path | None = None,
    root: Path | None = None,
) -> dict:
    """Compile one .typ file; returns a receipt or raises COMPILE_FAILED."""
    cache = Path(package_cache_path) if package_cache_path else cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    try:
        typst.compile(
            str(source),
            output=str(output),
            root=str(root if root is not None else source.parent),
            font_paths=default_font_paths() if font_paths is None else font_paths,
            package_path=shipped_package_path(),
            package_cache_path=str(cache),
        )
    except typst.TypstError as error:
        raise TypesetError(
            "COMPILE_FAILED", f"typst compilation failed: {error}"
        ) from error
    return {
        "output": str(output),
        "bytes": output.stat().st_size,
        "ms": round((time.perf_counter() - started) * 1000),
    }


def compile_layout(source: str, typ: Path, pdf: Path, root: Path, settings: dict) -> dict:
    """Build the index only after the final body pagination is known."""
    if error := index_settings_error(settings):
        raise TypesetError("INVALID_PAGE_INDEX", error)
    result = _compile_body(source, typ, pdf, root, settings)
    if not settings.get("pageIndex"):
        return result
    winner = typ.read_text(encoding="utf-8")
    indexed, info = indexed_source(winner, pdf, settings)
    with tempfile.TemporaryDirectory(dir=pdf.parent) as scratch:
        output = Path(scratch) / "indexed.pdf"
        try:
            typ.write_text(indexed, encoding="utf-8")
            final = compile_pdf(typ, output, root=root)
            verify_index(output, info)
            output.replace(pdf)
        except Exception:
            typ.write_text(winner, encoding="utf-8")
            raise
    result["ms"] += final["ms"]
    result.update(bytes=final["bytes"], pageIndex=info)
    return result


def _compile_body(source: str, typ: Path, pdf: Path, root: Path, settings: dict) -> dict:
    """Compare line spacing options using actual output, keeping the winning draft pair."""
    typ.write_text(source, encoding="utf-8")
    result = compile_pdf(typ, pdf, root=root)
    if settings.get("pagination") != "balanced" or settings.get("theme") == "beamer":
        return result
    baseline = page_geometry(pdf)
    best = pagination_cost(baseline)

    def summary(name, pages):
        sparse = sparse_pages(pages)
        short = set(sparse)
        return dict(name=name, pages=len(pages), overflowPages=sum(p["overflow"] for p in pages),
                    nearEmptyPages=near_empty_pages(pages), sparsePages=sparse,
                    sparseDepths=[p["depth"] for p in pages if p["page"] in short])

    report = dict(selected="normal", selectedPages=len(baseline), attempts=1, beforePages=len(baseline),
                  beforeSparse=sparse_pages(baseline), afterSparse=sparse_pages(baseline),
                  candidates=[summary("normal", baseline)])
    result["pagination"] = report
    if len(baseline) <= 1:
        return result
    paper = settings.get("theme") == "academic"
    variants = [("compact", .50, .48), ("open", .60, .62)] if paper else [
        ("compact", .68, .56), ("open", .87, .78)]
    slot = "// typeset-mcp pagination slot"

    def trials():
        if slot not in source:
            return
        for name, leading, spacing in variants:
            rule = f"#set par(leading: {leading}em, spacing: {spacing}em)"
            yield name, source.replace(slot, rule, 1)

        # The caller has compared the three ordinary layouts by now. Preserve
        # the winning line spacing and give its paragraphs or long tables
        # more breathing room only if an interior page still looks short.
        if not report["afterSparse"] or TABLE_SPACING_SLOT not in source:
            return
        if report["selected"] == "compact":
            trial = source.replace(slot, "#set par(leading: 0.68em, spacing: 0.68em)", 1)
        elif "#table(" in winner:
            trial = winner
        else:
            return
        report["refinedFrom"] = report["selected"]
        yield "relaxed", trial.replace(TABLE_SPACING_SLOT, "let ts-relax-tables = true", 1)

    # Keep source-relative links working by compiling at the real source path.
    # Trial PDFs stay private until a candidate wins. Explicit stylesheets
    # come after the insertion point and retain their precedence.
    winner = source
    with tempfile.TemporaryDirectory(dir=pdf.parent) as scratch:
        try:
            for name, trial in trials():
                typ.write_text(trial, encoding="utf-8")
                output = Path(scratch) / f"{name}.pdf"
                report["attempts"] += 1
                try:
                    candidate = compile_pdf(typ, output, root=root)
                    pages = page_geometry(output)
                except (TypesetError, RuntimeError, ValueError) as exc:
                    report.setdefault("skipped", []).append({"name": name, "reason": str(exc)[:160]})
                    continue
                result["ms"] += candidate["ms"]
                report["candidates"].append(summary(name, pages))
                cost = pagination_cost(pages)
                limit = report["selectedPages"] if name == "relaxed" else len(baseline)
                if cost < best and len(pages) <= limit:
                    output.replace(pdf)
                    winner, best = trial, cost
                    result["bytes"] = candidate["bytes"]
                    report.update(selected=name, selectedPages=len(pages), afterSparse=sparse_pages(pages))
        finally:
            typ.write_text(winner, encoding="utf-8")
    return result


def _artifact_paths(path: Path, settings: dict) -> tuple[Path, Path, str]:
    """Draft pair locations; buildDir moves them into a subdirectory."""
    build_dir = settings.get("buildDir")
    if isinstance(build_dir, str) and build_dir:
        directory = path.parent / build_dir
        directory.mkdir(parents=True, exist_ok=True)
        prefix = os.path.relpath(path.parent, directory).replace(os.sep, "/")
        return (
            directory / (path.stem + ".build.typ"),
            directory / (path.stem + ".build.pdf"),
            "" if prefix == "." else prefix,
        )
    return (
        path.with_name(path.stem + ".build.typ"),
        path.with_name(path.stem + ".build.pdf"),
        "",
    )


def typeset_markdown(path: Path) -> dict:
    """Validate, convert, and compile one Markdown document."""
    report = validate_markdown(path)
    if not report["ok"]:
        raise TypesetError(
            "VALIDATION_FAILED",
            f"{report['errorCount']} error finding(s); run validate_document for details",
            details={"validation": report},
        )
    frontmatter = {
        key: value
        for key, value in report["frontmatter"].items()
        if value is not None
    }
    settings = {**report.get("config", {}), **frontmatter}
    text = path.read_text(encoding="utf-8")
    text = loosen_lists(text)
    text, localized = localize_images(text, path.parent)
    optimize_manifest = batch_optimize(path.parent, settings.get("theme", "minimal"))
    source = markdown_to_typst(text, settings, base_dir=path.parent)
    typ_path, pdf_path, prefix = _artifact_paths(path, settings)
    if prefix:
        source = relocate_image_paths(source, prefix)
    receipt = compile_layout(source, typ_path, pdf_path, path.parent, settings)
    pages = len(PdfReader(str(pdf_path)).pages)
    receipt.update(
        {
            "markdown": str(path),
            "typstSource": str(typ_path),
            "pages": pages,
            "advisoryCount": report["advisoryCount"],
            "fingerprint": _fingerprint(pdf_path),
        }
    )
    if report.get("projectConfig"):
        receipt["projectConfig"] = report["projectConfig"]
    if localized:
        receipt["localizedImages"] = localized
    if optimize_manifest:
        receipt["optimizedImages"] = optimize_manifest
    return receipt
