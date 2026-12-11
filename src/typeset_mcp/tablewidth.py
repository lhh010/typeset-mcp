"""Keep tables with unbreakable cells inside the text area.

Typst sizes `columns: N` columns to their content. A cell holding a long
identifier with no spaces has nowhere to break, so its column grows until the
table runs past the right margin and is clipped. Such a table is rewritten to
give every column an equal share of the available width, which lets Typst
break inside the cell instead.

This runs on the Typst source text, because a show rule cannot rebuild a
table: Typst 0.15 exposes no `cells` field on the table element.
"""

from __future__ import annotations

import re

# A run this long with no break opportunity forces its column wide.
UNBREAKABLE_MIN = 28
# md2typst escapes some of these characters ("_" becomes "\\_"), so the
# pattern must accept a backslash before any of them.
_UNBREAKABLE = re.compile(
    r"(?:\\?[A-Za-z0-9_./=,:;+\-]){" + str(UNBREAKABLE_MIN) + r",}"
)
_COLUMNS_N = re.compile(r"columns:\s*(\d+)\s*,")


def _end_of_call(text: str, start: int) -> int:
    """Index just past the ")" closing the call that opens at `start`."""
    bs = chr(92)
    quote = chr(34)
    depth = 0
    in_str = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == bs:
                i += 2
                continue
            if ch == quote:
                in_str = False
        elif ch == quote:
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def _equalise_columns(table_src: str) -> str:
    """Replace `columns: N` with N equal fractional shares."""
    m = _COLUMNS_N.search(table_src)
    if not m:
        return table_src
    count = int(m.group(1))
    if count < 1:
        return table_src
    shares = ", ".join(["1fr"] * count)
    return table_src[: m.start()] + "columns: (" + shares + ")," + table_src[m.end() :]


def constrain_wide_tables(body: str) -> str:
    """Rewrite tables that contain an unbreakable run to equal column shares."""
    start_re = re.compile(r"#table\(")
    out = []
    pos = 0
    while True:
        m = start_re.search(body, pos)
        if not m:
            out.append(body[pos:])
            break
        out.append(body[pos : m.start()])
        end = _end_of_call(body, m.start())
        if end < 0:
            out.append(body[m.start() :])
            break
        table_src = body[m.start() : end]
        out.append(_equalise_columns(table_src) if _UNBREAKABLE.search(table_src) else table_src)
        pos = end
    return "".join(out)
