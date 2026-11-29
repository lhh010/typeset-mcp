"""Markdown to Typst source conversion with built-in themes.

Themes: minimal (running text), report (cover + outline), beamer (16:9
slides, one section per slide). Frontmatter title/author/keywords flow into
the PDF document metadata via #set document.

md2typst.convert() is called in-process on a decoded string, which also
sidesteps its CLI bug of reading files with the Windows default codec.
Mermaid fences become #mermaid(...) rendered by the @preview/mmdr package
at compile time.
"""

from __future__ import annotations

import re
from pathlib import Path

import md2typst

from .errors import TypesetError
from .imageinfo import probe_image
from .layout import TEXT_WIDTH_PT

IMAGE_CALL_RE = re.compile(r'#image\(\s*"([^"]+)"\s*(?:,\s*([^)]*))?\)')
HEADING_LINE_RE = re.compile(r"(?m)^= (.+)$")
MAKE_TITLE_CALL_RE = re.compile(r"(?m)^#doc-make-title\(\)\s*\n?")
KNOWN_THEMES = ("minimal", "report", "beamer")


def build_preamble(lang: str, numbering: bool, theme: str = "minimal") -> str:
    page_numbering = 'numbering: "1"' if numbering else "numbering: none"
    slide_numbering = 'numbering: "1 / 1"' if numbering else "numbering: none"
    language = f'lang: "{lang}"' + (', region: "cn"' if lang == "zh" else "")
    if theme == "beamer":
        return f"""// ---- typeset-mcp theme: beamer (CJK-first) ----
#set page(paper: "presentation-16-9", margin: (x: 1.8cm, y: 1.5cm), {slide_numbering})
#set text({language}, size: 18pt, font: ("Times New Roman", "Microsoft YaHei"))
#set par(justify: false, leading: 1.0em)
#set heading(numbering: none)
#show heading.where(level: 1): set text(size: 30pt, weight: 700)
#show heading.where(level: 2): set text(size: 26pt, weight: 700)
#show heading.where(level: 1): it => {{ pagebreak(weak: true); it }}
#show heading.where(level: 2): it => {{ pagebreak(weak: true); it }}
#show raw.where(block: true): set block(fill: luma(245), inset: 10pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Microsoft YaHei"), size: 13pt)
#show raw.where(block: false): set text(font: ("Consolas", "Microsoft YaHei"))
"""
    return f"""// ---- typeset-mcp theme: {theme} (CJK-first) ----
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.5cm), {page_numbering})
#set text({language}, size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))
#set par(justify: true, leading: 0.8em)
#set heading(numbering: "1.1")
#show raw.where(block: true): set block(fill: luma(245), inset: 8pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Microsoft YaHei"), size: 9pt)
#show raw.where(block: false): set text(font: ("Consolas", "Microsoft YaHei"))
"""


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _document_block(settings: dict, title: str | None) -> str:
    parts: list[str] = []
    if title:
        parts.append(f"title: [{_escape(title)}]")
    author = settings.get("author")
    if isinstance(author, str) and author:
        parts.append(f'author: ("{_escape(author)}",)')
    elif isinstance(author, list) and author:
        inner = ", ".join(f'"{_escape(str(part))}"' for part in author)
        parts.append(f"author: ({inner},)")
    keywords = settings.get("keywords")
    if isinstance(keywords, list) and keywords:
        inner = ", ".join(f'"{_escape(str(part))}"' for part in keywords)
        parts.append(f"keywords: ({inner},)")
    if not parts:
        return ""
    return "#set document(" + ", ".join(parts) + ")\n"


def _cover_block(title, subtitle, author, date, sizes=(26, 14, 12)) -> str:
    if isinstance(author, list):
        author = ", ".join(str(part) for part in author)
    title_size, subtitle_size, meta_size = sizes
    lines = [
        "#align(center + horizon)[",
        f'  #text(size: {title_size}pt, weight: 700)[{_escape(title)}]',
    ]
    if subtitle:
        lines.append("  #v(0.8em)")
        lines.append(
            f'  #text(size: {subtitle_size}pt, fill: luma(90))[{_escape(str(subtitle))}]'
        )
    meta = " \u00b7 ".join(_escape(str(part)) for part in (author, date) if part)
    if meta:
        lines.append("  #v(1.6em)")
        lines.append(f"  #text(size: {meta_size}pt, fill: luma(100))[{meta}]")
    lines.append("]")
    lines.append("#pagebreak()")
    return "\n".join(lines)


def _inline_stylesheets(settings: dict, base_dir: Path) -> str:
    """Inline custom .typ stylesheets after the theme, before content."""
    entries = settings.get("stylesheet")
    if isinstance(entries, str):
        entries = [entries]
    if not entries:
        return ""
    blocks: list[str] = []
    for entry in entries:
        path = Path(base_dir) / entry
        try:
            content = path.read_text(encoding="utf-8")
        except OSError as error:
            raise TypesetError(
                "STYLESHEET_NOT_FOUND",
                f"stylesheet '{entry}' cannot be read: {error}",
            ) from error
        blocks.append(f"// ---- stylesheet: {entry} ----\n{content.strip()}\n")
    return "\n".join(blocks)


def relocate_image_paths(source: str, prefix: str) -> str:
    """Rewrite #image() paths for a .typ file moved into a build directory."""
    if not prefix:
        return source

    def replace(match) -> str:
        path = match.group(1)
        if re.match(r"^(https?://|data:|/)", path, re.IGNORECASE):
            return match.group(0)
        return f'#image("{prefix}/{path}"'

    return re.sub(r'#image\("([^"]+)"', replace, source)


def _constrain_images(body: str, base_dir: Path) -> str:
    """Wider-than-text-area images gain width: 100% so they fit."""

    def replace(match) -> str:
        path, extra = match.group(1), (match.group(2) or "").strip()
        if (extra and "width" in extra) or re.match(
            r"^(https?://|data:)", path, re.IGNORECASE
        ):
            return match.group(0)
        candidate = base_dir / path
        if not candidate.is_file():
            return match.group(0)
        info = probe_image(candidate)
        if info["width"] and info["width"] * 72.0 / 96.0 > TEXT_WIDTH_PT:
            args = "width: 100%" + (f", {extra}" if extra else "")
            return f'#image("{path}", {args})'
        return match.group(0)

    return IMAGE_CALL_RE.sub(replace, body)


def _strip_leading_heading(body: str, title: str) -> str:
    match = HEADING_LINE_RE.search(body)
    if match and match.group(1).strip() == title.strip():
        return body[: match.start()] + body[match.end() :].lstrip("\n")
    return body


HEADING_ANY_RE = re.compile(r"(?m)^(={2,6}) (.+)$")


def _promote_headings(body: str) -> str:
    """Shift headings up one level when the top level is '=='.

    A document whose sections start at '##' would otherwise number them
    0.1, 0.2, ... in the outline. Applies to minimal and report; beamer
    keeps '==' as the slide boundary by design.
    """
    if re.search(r"(?m)^= ", body) or not re.search(r"(?m)^== ", body):
        return body

    def shift(match) -> str:
        return "=" * (len(match.group(1)) - 1) + " " + match.group(2)

    return HEADING_ANY_RE.sub(shift, body)


def markdown_to_typst(markdown: str, frontmatter: dict | None = None, base_dir: Path | None = None) -> str:
    """Convert Markdown text to compilable Typst source."""
    settings = frontmatter or {}
    lang = settings.get("lang") if isinstance(settings.get("lang"), str) else "zh"
    numbering = settings.get("numbering", True)
    if not isinstance(numbering, bool):
        numbering = True
    theme = settings.get("theme") if isinstance(settings.get("theme"), str) else None
    if theme not in KNOWN_THEMES:
        theme = "minimal"
    try:
        body = md2typst.convert(markdown)
    except Exception as error:  # parser internals raise assorted types
        raise TypesetError("CONVERT_FAILED", f"markdown conversion failed: {error}") from error
    # md2typst renders its own title block from frontmatter title keys; the
    # themes here own title rendering, so drop the call (the #let variables
    # stay, inert and reusable by custom stylesheets).
    body = MAKE_TITLE_CALL_RE.sub("", body)
    if base_dir is not None:
        body = _constrain_images(body, Path(base_dir))

    title = settings.get("title")
    heading = HEADING_LINE_RE.search(body)
    heading_text = heading.group(1).strip() if heading else None
    resolved = title if isinstance(title, str) and title else heading_text
    front = build_preamble(lang, numbering, theme)
    if resolved:
        front += _document_block(settings, resolved)
    if base_dir is not None:
        front += _inline_stylesheets(settings, Path(base_dir))

    if theme == "report":
        cover = ""
        if resolved:
            body = _strip_leading_heading(body, resolved)
            body = _promote_headings(body)
            subtitle = str(settings["subtitle"]) if settings.get("subtitle") else None
            author = settings.get("author") if settings.get("author") else ""
            date = str(settings["date"]) if settings.get("date") else ""
            cover = (
                _cover_block(resolved, subtitle, author, date)
                + "\n#outline(title: [目录], depth: 2)\n#pagebreak()\n"
            )
        return front + "\n" + cover + "\n" + body
    if theme == "beamer":
        cover = ""
        if resolved:
            body = _strip_leading_heading(body, resolved)
            subtitle = str(settings["subtitle"]) if settings.get("subtitle") else None
            author = settings.get("author") if settings.get("author") else ""
            date = str(settings["date"]) if settings.get("date") else ""
            cover = _cover_block(resolved, subtitle, author, date, sizes=(32, 18, 14))
        return front + "\n" + cover + "\n" + body
    body = _promote_headings(body)
    heading = HEADING_LINE_RE.search(body)
    if isinstance(title, str) and title and not heading:
        body = f"= {title}\n\n" + body
    return front + "\n" + body
