"""Keep tables with unbreakable cells inside the text area.

Typst sizes `columns: N` columns to their content. A cell holding a long
identifier with no spaces has nowhere to break, so its column grows until the
table runs past the right margin and is clipped. Such a table is rewritten to
keep short columns at their natural width and share the remaining space
between columns with long text.

This runs on the Typst source text, because a show rule cannot rebuild a
table: Typst 0.15 exposes no `cells` field on the table element.
"""

from __future__ import annotations

import re

# A run this long with no break opportunity forces its column wide.
UNBREAKABLE_MIN = 28
# md2typst escapes some of these characters ("_" becomes "\\_"), so the
# pattern must accept a backslash before any of them.
_RUN = "[A-Za-z0-9_./=,:;+-]"
_UNBREAKABLE = re.compile(rf"(?:\\?{_RUN}){{{UNBREAKABLE_MIN},}}")
# Empty boxes provide line-break opportunities without inserting an invisible
# character into copied identifiers. Even shorter runs can overflow in a
# narrow column, especially two identifiers separated by CJK punctuation.
TABLE_BREAK_RULE = f"""show regex("{_RUN}{{14,}}"): token => {{
        token.text.clusters().chunks(8).map(part => part.join()).join(box())
      }}"""
_RAW = re.compile(r"(`+)(.*?)\1", re.DOTALL)
_TOKEN = re.compile(
    _RAW.pattern + r"|#(?:figure\(\s*)?table\(\s*columns:\s*(?P<count>\d+)\s*,",
    re.DOTALL,
)
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_HIDDEN = re.compile(r'#(?:link|image|ref)\((?:"(?:\\.|[^"\\])*"|[^()"])*\)')


def _scan_cells(text: str, start: int) -> tuple[int, list[str]]:
    """Read md2typst's [cells], including table.header, in row-major order.

    Inside a cell, parentheses are prose. Nested content blocks (link
    labels, for example) belong to the same cell. Escaped brackets and
    raw code do not affect nesting.
    """
    cells = []
    depth = 1
    brackets = 0
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "`" and (raw := _RAW.match(text, i)):
            i = raw.end()
            continue
        if ch == "#" and (hidden := _HIDDEN.match(text, i)):
            i = hidden.end()
            continue
        if ch == '"' and not brackets and (quoted := _STRING.match(text, i)):
            i = quoted.end()
            continue
        if ch == "[":
            if not brackets:
                cell_start = i + 1
            brackets += 1
        elif brackets:
            if ch == "]":
                brackets -= 1
                if not brackets:
                    cells.append(text[cell_start:i])
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1, cells
        i += 1
    return -1, []


def _shares(cells: list[str], count: int) -> str | None:
    if not count or not cells or len(cells) % count:
        return None
    visible = [_HIDDEN.sub("", cell) for cell in cells]
    if not any(_UNBREAKABLE.search(cell) for cell in visible):
        return None  # Preserve shrink-wrapping for ordinary tables.
    # A long prose column left on auto could consume the identifier's space.
    # Count visible characters, including escaped underscores, in half-ems.
    shares = ["auto"] * count
    for index, cell in enumerate(visible):
        plain = re.sub(r"\\(.)", r"\1", cell).strip()
        if sum(2 if ord(c) >= 0x2E80 else 1 for c in plain) >= UNBREAKABLE_MIN:
            shares[index % count] = "1fr"
    return "(" + ", ".join(shares) + ("," if count == 1 else "") + ")"


# A column narrower than this cannot hold a readable numeric cell: below it
# Typst has nowhere to break a number, so columns overprint each other.
MIN_COLUMN_PT = 30


def _spans_columns(count: int, column_width: float) -> bool:
    """True when `count` columns cannot share one column of a two-column page.

    Measured in the academic theme: 7 numeric columns fit a 227pt column and 8
    overprint, about 30pt per column either way.
    """
    return count >= 2 and count * MIN_COLUMN_PT > column_width


def constrain_wide_tables(body: str, column_width: float | None = None) -> str:
    """Constrain generated tables without touching explicit column specs.

    With a column width given, a table too wide for one column of a
    two-column page is floated across both of them. Typst only supports this
    for floating content, so the table moves to the top or bottom of the page,
    as a LaTeX table* does.
    """
    out = []
    pos = 0
    # Skip literal examples in inline or fenced raw blocks.
    for m in _TOKEN.finditer(body):
        if m.start() < pos or not m["count"]:
            continue
        end, cells = _scan_cells(body, m.end())
        if end < 0:
            break
        start = m.start()
        stop = end
        # "#figure(table(...) ...) <label>": the whole figure spans, so its
        # caption and its label travel with it.
        if body.startswith("#figure(", start):
            close = body.find(") <", end)
            if close >= 0 and body[close + 3:].find(">") >= 0:
                stop = body.find(">", close + 3) + 1
        if column_width and _spans_columns(int(m["count"]), column_width):
            out.append(body[pos:start])
            out.append('#place(top, scope: "parent", float: true, clearance: 12pt)[' + body[start:stop] + "]")
            pos = stop
            continue
        shares = _shares(cells, int(m["count"]))
        if not shares:
            continue
        out.append(body[pos:m.start("count")] + shares + body[m.end("count"):end])
        pos = end
    out.append(body[pos:])
    return "".join(out)
