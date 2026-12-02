"""Two-column layout support for beamer and report themes.

Markdown container syntax:

    ::: columns
    Left content...
    ::: column-break
    Right content...
    :::

The container converts to Typst #grid(columns: 2) for beamer with a
column-break, or #columns(count: 2) for flowing text without one.
"""

from __future__ import annotations

import re

COLUMNS_OPEN_RE = re.compile(r"^:::+\s*columns\s*(?:::+)?\s*$", re.MULTILINE)
COLUMN_BREAK_RE = re.compile(r"^:::+\s*column-break\s*(?:::+)?\s*$", re.MULTILINE)
CONTAINER_CLOSE_RE = re.compile(r"^:::+\s*$", re.MULTILINE)


def convert_columns(body: str, theme: str = "minimal") -> str:
    """Convert ::: columns containers to Typst column blocks."""
    if theme not in ("beamer", "report", "homework", "minimal"):
        return body

    # pre-process: ensure ::: fences are on their own lines
    # (md2typst may merge them into adjacent paragraphs)
    body = re.sub(r"([\S])\n(:::+\s*columns)", r"\1\n\n\2", body)
    body = re.sub(r"(:::+\s*column-break[^\n]*)\n([\S])", r"\1\n\n\2", body)
    body = re.sub(r"([\S])\n(:::+\s*$)", r"\1\n\n\2", body, flags=re.MULTILINE)

    lines = body.split("\n")
    result: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not COLUMNS_OPEN_RE.match(line):
            result.append(line)
            i += 1
            continue

        # collect left, right, and whether we saw a break
        left: list[str] = []
        right: list[str] = []
        current = left
        i += 1
        while i < len(lines):
            inner = lines[i]
            if COLUMN_BREAK_RE.match(inner):
                current = right
                i += 1
                continue
            if CONTAINER_CLOSE_RE.match(inner):
                i += 1  # consume the closing :::
                break
            current.append(inner)
            i += 1

        left_text = "\n".join(left).strip().rstrip(chr(92)).strip()
        right_text = "\n".join(right).strip().rstrip(chr(92)).strip()

        if not left_text and not right_text:
            continue

        if right_text:  # has a column-break → fixed grid
            result.append("#grid(")
            result.append("  columns: 2,")
            result.append("  column-gutter: 1.5em,")
            result.append(f"  [{left_text}],")
            result.append(f"  [{right_text}],")
            result.append(")")
        elif left_text:  # flowing two-column (positional count for Typst 0.15)
            result.append("#columns(2, gutter: 1.5em)[")
            result.append(left_text)
            result.append("]")
    return "\n".join(result)
