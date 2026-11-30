"""Typst compilation engine and the typeset pipeline.

Build artifacts land next to the Markdown source as <stem>.build.typ and
<stem>.build.pdf so relative asset paths resolve and the agent can read
the generated Typst source; publish_document turns a draft into the
final file.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import typst
from pypdf import PdfReader

from .errors import TypesetError
from .imagefetch import localize_images
from .imageresize import batch_optimize
from .mdconvert import markdown_to_typst, relocate_image_paths
from .mdlint import validate_markdown
from .publish import _fingerprint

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
            package_path=None,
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
    text, localized = localize_images(text, path.parent)
    optimize_manifest = batch_optimize(path.parent, settings.get("theme", "minimal"))
    source = markdown_to_typst(text, settings, base_dir=path.parent)
    typ_path, pdf_path, prefix = _artifact_paths(path, settings)
    if prefix:
        source = relocate_image_paths(source, prefix)
    typ_path.write_text(source, encoding="utf-8")
    receipt = compile_pdf(typ_path, pdf_path, root=path.parent)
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
