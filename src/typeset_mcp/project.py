"""typeset_project: build multiple Markdown chapters into one PDF book."""

from __future__ import annotations

import re
from pathlib import Path

from .engine import compile_layout
from .gallery import DEFAULT_LAYOUT
from .errors import TypesetError
from .imageresize import batch_optimize
from .layout import PAPER_COLUMN_PT, design
from .mdconvert import (
    build_preamble,
    convert_markdown_body,
    front_pages,
    _escape,
    _decode_image_paths,
    _escape_tildes,
    _constrain_images,
    _fix_big_delimiters,
    _inline_stylesheets,
    _cjk_spacing_rule,
    _running_header_rule,
)
from .columns import convert_columns
from .xref import convert_references
from .mdlint import _split_frontmatter
from .nbsp import loosen_lists
from .publish import _fingerprint
from .tablewidth import constrain_wide_tables


def _strip_chapter(text: str):
    fm, body, _ = _split_frontmatter(text, [])
    return body, fm if isinstance(fm, dict) else {}


def _replace_h1_with_chapter(body: str, chapter_title: str = "") -> str:
    """Replace the leading H1 with a chapter heading (preserves title in TOC)."""
    match = re.search(r"(?m)^= (.+)$", body)
    if match and match.start() < 300:
        title = chapter_title or match.group(1).strip()
        # keep as level-1 heading so Typst numbers it as a chapter
        return body[: match.start()] + f"= {title}" + body[match.end() :]
    if chapter_title:
        return f"= {chapter_title}\n\n" + body
    return body


def typeset_project(manifest_path: Path):
    import yaml

    if not manifest_path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{manifest_path} does not exist")
    try:
        config = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except Exception as error:
        raise TypesetError("PROJECT_CONFIG_INVALID", f"cannot parse: {error}")
    if not isinstance(config, dict) or "chapters" not in config:
        raise TypesetError("PROJECT_CONFIG_INVALID", "must have a 'chapters' list")
    chapters = config["chapters"]
    if not isinstance(chapters, list) or not chapters:
        raise TypesetError("PROJECT_CONFIG_INVALID", "chapters must be non-empty")

    base_dir = manifest_path.parent
    theme = config.get("theme") or config.get("projectTheme") or "report"
    lang = config.get("lang", "zh")
    style, family, accent = design({**config, "theme": theme})
    modern = style != "classic" or theme == "academic"
    numbering = config.get("numbering", True)
    heading_numbering = config.get("headingNumbering", True)
    footer = config.get("footer", "")
    title = config.get("title", manifest_path.stem)
    author = config.get("author", "")
    subtitle = config.get("subtitle")
    date = str(config.get("date", ""))

    parts = []
    chapter_info = []
    for chapter_file in chapters:
        chapter_path = base_dir / chapter_file
        if not chapter_path.is_file():
            raise TypesetError("FILE_NOT_FOUND", f"chapter {chapter_file} not found")
        text = chapter_path.read_text(encoding="utf-8")
        body, _fm = _strip_chapter(text)
        body = loosen_lists(body)
        # full conversion pipeline (same as markdown_to_typst)
        typst_body = convert_markdown_body(body, modern=modern, lang=lang, base_dir=base_dir,
                                           theme=theme, image_layout=config.get("imageLayout", DEFAULT_LAYOUT),
                                           long_images=config.get("longImages", "fit"))
        typst_body = _decode_image_paths(typst_body, base_dir)
        typst_body = _fix_big_delimiters(typst_body)
        typst_body = _escape_tildes(typst_body)
        typst_body = _constrain_images(typst_body, base_dir, theme)
        typst_body = convert_columns(typst_body, theme)
        typst_body = convert_references(typst_body)
        if modern:
            typst_body = constrain_wide_tables(
                typst_body, PAPER_COLUMN_PT if theme == "academic" else None)
        # escape bare $ that would enter Typst math mode
        typst_body = re.sub(r"(?<!\\)\$(?!\$)", r"\\$", typst_body)
        chapter_title = _fm.get("title") if isinstance(_fm.get("title"), str) else ""
        typst_body = _replace_h1_with_chapter(typst_body, chapter_title)
        parts.append(typst_body.strip())
        chapter_info.append({"file": chapter_file, "chars": len(body)})

    combined = ("\n\n" if theme == "academic" else "\n\n#pagebreak()\n\n").join(parts)
    optimize_manifest = batch_optimize(base_dir, theme)

    preamble = build_preamble(
        lang, numbering, theme, heading_numbering, accent, footer,
        title=str(title) if modern else "", author=str(author),
        font_family=family, style=style,
    )
    preamble += _cjk_spacing_rule(config)
    preamble += _running_header_rule(config, theme)
    # inject stylesheet from manifest (same as document flow)
    if config.get("pagination") == "balanced" and theme != "beamer":
        preamble += "// typeset-mcp pagination slot\n"
    stylesheet_settings = {"stylesheet": config.get("stylesheet")} if config.get("stylesheet") else {}
    preamble += _inline_stylesheets(stylesheet_settings, base_dir)
    doc_parts = []
    if title:
        doc_parts.append("title: [" + _escape(str(title)) + "]")
    if author:
        doc_parts.append('author: ("' + _escape(str(author)) + '")')
    doc_block = ("#set document(" + ", ".join(doc_parts) + ")\n") if doc_parts else ""

    cover = ""
    if modern or theme == "report":
        cover = front_pages(config, theme, title)
    elif theme == "beamer" and title:
        cover_lines = ["#align(center + horizon)["]
        cover_lines.append("  #text(size: 26pt, weight: 700)[" + _escape(str(title)) + "]")
        if subtitle:
            cover_lines.append("  #v(0.8em)")
            cover_lines.append("  #text(size: 14pt, fill: luma(90))[" + _escape(str(subtitle)) + "]")
        meta = " \u00b7 ".join(_escape(str(p)) for p in (author, date) if p)
        if meta:
            cover_lines.append("  #v(1.6em)")
            cover_lines.append("  #text(size: 12pt, fill: luma(100))[" + meta + "]")
        cover_lines += ["]", "#pagebreak()"]
        cover = "\n".join(cover_lines)

    combined = _decode_image_paths(combined, base_dir)
    combined = _escape_tildes(combined)
    combined = _constrain_images(combined, base_dir, theme)

    source = preamble + doc_block + cover + "\n" + combined

    typ_path = manifest_path.with_name(manifest_path.stem + ".project.typ")
    pdf_path = manifest_path.with_name(manifest_path.stem + ".project.pdf")
    receipt = compile_layout(source, typ_path, pdf_path, base_dir, {**config, "theme": theme})

    from pypdf import PdfReader
    pages = len(PdfReader(str(pdf_path)).pages)
    receipt["manifest"] = str(manifest_path)
    receipt["typstSource"] = str(typ_path)
    receipt["pages"] = pages
    receipt["chapters"] = chapter_info
    receipt["fingerprint"] = _fingerprint(pdf_path)
    if optimize_manifest:
        receipt["optimizedImages"] = optimize_manifest
    return receipt
