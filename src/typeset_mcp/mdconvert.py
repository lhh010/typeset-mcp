"""Markdown to Typst source conversion with built-in themes (minimal, report).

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


def build_preamble(lang: str, numbering: bool, theme: str = "minimal") -> str:
    page_numbering = 'numbering: "1"' if numbering else "numbering: none"
    language = f'lang: "{lang}"' + (', region: "cn"' if lang == "zh" else "")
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


def _cover_block(title, subtitle, author, date) -> str:
    if isinstance(author, list):
        author = ", ".join(str(part) for part in author)
    lines = [
        "#align(center + horizon)[",
        f'  #text(size: 26pt, weight: 700)[{_escape(title)}]',
    ]
    if subtitle:
        lines.append("  #v(0.8em)")
        lines.append(f'  #text(size: 14pt, fill: luma(90))[{_escape(str(subtitle))}]')
    meta = " \u00b7 ".join(_escape(str(part)) for part in (author, date) if part)
    if meta:
        lines.append("  #v(1.6em)")
        lines.append(f"  #text(size: 12pt, fill: luma(100))[{meta}]")
    lines.append("]")
    lines.append("#pagebreak()")
    lines.append("#outline(title: [目录], depth: 2)")
    lines.append("#pagebreak()")
    return "\n".join(lines)


def _constrain_images(body: str, base_dir: Path) -> str:
    """Wider-than-text-area images gain width: 100% so they fit."""

    def replace(match) -> str:
        path, extra = match.group(1), (match.group(2) or "").strip()
        if (extra and "width" in extra) or re.match(r"^(https?://|data:)", path, re.IGNORECASE):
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


def markdown_to_typst(markdown: str, frontmatter: dict | None = None, base_dir: Path | None = None) -> str:
    """Convert Markdown text to compilable Typst source."""
    settings = frontmatter or {}
    lang = settings.get("lang") if isinstance(settings.get("lang"), str) else "zh"
    numbering = settings.get("numbering", True)
    if not isinstance(numbering, bool):
        numbering = True
    theme = settings.get("theme") if isinstance(settings.get("theme"), str) else None
    if theme not in ("minimal", "report"):
        theme = "minimal"
    try:
        body = md2typst.convert(markdown)
    except Exception as error:  # parser internals raise assorted types
        raise TypesetError("CONVERT_FAILED", f"markdown conversion failed: {error}") from error
    if base_dir is not None:
        body = _constrain_images(body, Path(base_dir))

    title = settings.get("title")
    heading = HEADING_LINE_RE.search(body)
    heading_text = heading.group(1).strip() if heading else None
    if theme == "report":
        resolved = title if isinstance(title, str) and title else heading_text
        cover = ""
        if resolved:
            body = _strip_leading_heading(body, resolved)
            subtitle = str(settings["subtitle"]) if settings.get("subtitle") else None
            author = settings.get("author") if settings.get("author") else ""
            date = str(settings["date"]) if settings.get("date") else ""
            cover = _cover_block(resolved, subtitle, author, date)
        return build_preamble(lang, numbering, theme) + "\n" + cover + "\n" + body
    if isinstance(title, str) and title and not heading:
        body = f"= {title}\n\n" + body
    return build_preamble(lang, numbering, theme) + "\n" + body
