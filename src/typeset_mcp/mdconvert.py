"""Markdown to Typst source conversion with the built-in minimal theme.

md2typst.convert() is called in-process on a decoded string, which also
sidesteps its CLI bug of reading files with the Windows default codec.
"""

from __future__ import annotations

import re

import md2typst

from .errors import TypesetError


def build_preamble(lang: str, numbering: bool) -> str:
    page_numbering = 'numbering: "1"' if numbering else "numbering: none"
    language = f'lang: "{lang}"' + (', region: "cn"' if lang == "zh" else "")
    return f"""// ---- typeset-mcp theme: minimal (CJK-first) ----
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.5cm), {page_numbering})
#set text({language}, size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))
#set par(justify: true, leading: 0.8em)
#set heading(numbering: "1.1")
#show raw.where(block: true): set block(fill: luma(245), inset: 8pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Microsoft YaHei"), size: 9pt)
#show raw.where(block: false): set text(font: ("Consolas", "Microsoft YaHei"))
"""


def markdown_to_typst(markdown: str, frontmatter: dict | None = None) -> str:
    """Convert Markdown text to compilable Typst source."""
    settings = frontmatter or {}
    lang = settings.get("lang") if isinstance(settings.get("lang"), str) else "zh"
    numbering = settings.get("numbering", True)
    if not isinstance(numbering, bool):
        numbering = True
    try:
        body = md2typst.convert(markdown)
    except Exception as error:  # parser internals raise assorted types
        raise TypesetError(
            "CONVERT_FAILED", f"markdown conversion failed: {error}"
        ) from error
    title = settings.get("title")
    if isinstance(title, str) and title and not re.search(r"(?m)^= ", body):
        body = f"= {title}\n\n" + body
    return build_preamble(lang, numbering) + "\n" + body
