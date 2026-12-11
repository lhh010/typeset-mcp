"""Numbered figures and tables with captions.

Markdown syntax:

    ![架构图](arch.png){#fig-arch}       figure with a label; alt text = caption

    | a | b |
    |---|---|
    | 1 | 2 |

    : 实验结果 {#tbl-r}                   table caption below the table

Refer to them like headings: {{@fig-arch}}, {{@tbl-r}}.

Bare "@name" is deliberately NOT a reference: e-mail addresses and
handles look identical.
"""

from __future__ import annotations

import re

BS = chr(92)
ESC = re.escape(BS)
Q = chr(34)
KEY = r"[A-Za-z][A-Za-z0-9_-]*"
# In these patterns BS means one literal backslash in the TARGET text, so the
# regex needs two (BS + BS). Every pattern is assembled by a small helper so
# the grouping stays readable and countable.
def _lit(ch: str) -> str:
    """Regex source matching one literal `ch`."""
    return re.escape(ch)

BSL = _lit(BS)          # matches one backslash in the text
QUOTE = _lit(Q)          # matches one double quote
LP = _lit("(")
RP = _lit(")")
LB = _lit("{")
RB = _lit("}")

# Inside a character class a literal backslash must still be escaped.
NOT_Q_BS = r"[^" + Q + BSL + r"]"
STR = QUOTE + r"(?:" + BSL + r".|" + NOT_Q_BS + r")*" + QUOTE
ATOM = r"[^()" + Q + BSL + r"]|" + STR
GROUP = LP + r"(?:" + ATOM + r")*" + RP
WS = r"\s*"             # optional whitespace
OPT_BSL = BSL + r"?"     # an optional backslash (the md2typst escape)
# class names as written by Pandoc: " .wide", a dot with NO backslash
CLS = r"(?:" + WS + r"\.[A-Za-z0-9_-]+)*"
LABEL_TAIL = WS + LB + WS + OPT_BSL + r"#(" + KEY + r")(" + CLS + r")" + WS + RB

# "#image(...)  {BS#label}" or "{BS#label .class}" left after the image.
IMG_ATTRS_RE = re.compile(
    r"(?P<call>#image" + LP + r"(?:" + ATOM + r"|" + GROUP + r")+" + RP + ")" + LABEL_TAIL
)
# ": caption {BS#label}" on its own line: the table-caption form.
TBL_CAPTION_RE = re.compile(r"(?m)^:" + r"\s+" + r"(.+?)" + LABEL_TAIL + r"\s*$")
TBL_START_RE = re.compile(r"(?m)^#table" + LP)
REF_RE = re.compile(LB + LB + WS + OPT_BSL + r"@(" + KEY + r")" + WS + RB + RB)

FIG_CAPTION = {"zh": ("图", "表"), "en": ("Figure", "Table")}


def _nouns(lang):
    return FIG_CAPTION.get(lang, FIG_CAPTION["en"])


def _alt_of(call):
    # alt text is a Typst string; capture its inner text (without the quotes)
    m = re.search(r"alt:" + r"\s*" + QUOTE + r"((?:" + BSL + r".|[^" + Q + BSL + r"])*)" + QUOTE, call)
    if not m:
        return ""
    return m.group(1).replace(BS + Q, Q)


def _end_of_call(text, start):
    """Index just past the ")" closing the call that opens at `start`.

    Quote-aware, so a ")" inside a string or a nested call does not end it.
    """
    depth = 0
    in_str = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == BS:
                i += 2
                continue
            if ch == Q:
                in_str = False
        elif ch == Q:
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def convert_figures(body, lang="zh"):
    """Wrap labelled images into numbered Typst figures (after md2typst)."""
    fig_noun = _nouns(lang)[0]

    def _image(m):
        call = m.group("call")
        key, classes = m.group(2), m.group(3) or ""
        cls = classes.strip().lstrip(".")
        cls_arg = f", kind: {Q}{cls}{Q}" if cls else ""
        caption = _alt_of(call)
        cap_arg = f", caption: [{caption}]" if caption else ""
        # Inside figure(...) we are in code mode: the call loses its leading "#".
        inner = call[1:] if call.startswith("#") else call
        return f"#figure({inner}{cls_arg}{cap_arg}, supplement: [{fig_noun}]) <{key}>"

    return IMG_ATTRS_RE.sub(_image, body)


def bind_table_captions(body, lang="zh"):
    """Attach each ": caption {#label}" line to the table right above it.

    md2typst emits the table first and the caption after it; Typst needs the
    table inside the figure. Tables are found by scanning forward with a
    quote-aware bracket count, which survives table.header([a], [b]).
    """
    tbl_noun = _nouns(lang)[1]
    out = []
    pos = 0
    while True:
        m = TBL_START_RE.search(body, pos)
        if not m:
            out.append(body[pos:])
            break
        out.append(body[pos : m.start()])
        end = _end_of_call(body, m.start())
        if end < 0:
            out.append(body[m.start() :])
            break
        table_src = body[m.start() : end]
        rest = end
        while rest < len(body) and body[rest] in " \t\n":
            rest += 1
        cap = None
        if rest < len(body) and body[rest] == ":":
            # match on the single caption line: the pattern carries (?m)^,
            # which would demand a newline before `rest`.
            line_end = body.find("\n", rest)
            line = body[rest : (line_end if line_end >= 0 else len(body))]
            cap = TBL_CAPTION_RE.match(line)
        if cap:
            # Inside figure(...) we are in code mode: drop the leading "#".
            inner_table = table_src[1:] if table_src.startswith("#") else table_src
            out.append(
                f"#figure({inner_table}, caption: [{cap.group(1)}], "
                f"supplement: [{tbl_noun}]) <{cap.group(2)}>"
            )
            pos = rest + cap.end()
        else:
            out.append(table_src)
            pos = end
    return "".join(out)


def convert_figure_refs(body):
    """{{@label}} -> a reference that renders as "图 1" / "表 2"."""
    return REF_RE.sub(lambda m: "#ref(<" + m.group(1) + ">)", body)
