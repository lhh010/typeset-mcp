"""Markdown to Typst source conversion with built-in themes.

Themes: minimal (running text), report (cover + outline), beamer (16:9
slides, one section per slide). Frontmatter title/author/keywords flow into
the PDF document metadata via #set document.

md2typst is called in-process on a decoded string, which also
sidesteps its CLI bug of reading files with the Windows default codec.
Mermaid fences become #mermaid(...) rendered by the @preview/mmdr package
at compile time.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import replace
from pathlib import Path

import md2typst
from md2typst.ast import (
    BlockQuote, HardBreak, Image, MermaidBlock, Node, Paragraph, SoftBreak, Strong, Table, Text,
)
from md2typst.image_attrs import fold_image_attrs

from .columns import convert_columns
from .covers import build_cover, choose_layout, modern_cover
from .citations import (
    BIB_PLACEHOLDER,
    bibliography_block,
    convert_citations,
    has_citations,
    resolve_bibliography,
)
from .figures import bind_table_captions, convert_figure_refs, convert_figures
from .tablewidth import TABLE_BREAK_RULE, constrain_wide_tables
from .errors import TypesetError
from .xref import convert_references
from .imageinfo import probe_image
from .gallery import DEFAULT_LAYOUT, plan_document, render_gallery
from .layout import KNOWN_THEMES, PAPER_COLUMN_PT, PAPER_GUTTER_PT, STYLES, design, image_area
from .layout import PAGE_HEIGHT_PT, TABLE_KEEP_FRACTION, TABLE_ROW_LIMIT_PT, TABLE_TAIL_PT

IMAGE_CALL_RE = re.compile(r'#image\(\s*"([^"\n]+)"\s*(?:,\s*((?:[^(\)"\n]|"(?:\\.|[^"\\])*")*))?\)')
# Skip quoted alt text when scanning the converter's named arguments.
IMAGE_DIMENSION_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\b(width|height):\s*(\d+(?:\.\d+)?)(%|pt|mm|cm|in|em)(?![\w.])'
)
HEADING_LINE_RE = re.compile(r"(?m)^= (.+)$")
MAKE_TITLE_CALL_RE = re.compile(r"(?m)^#doc-make-title\(\)\s*\n?")
TABLE_SPACING_SLOT = "let ts-relax-tables = false"
# md2typst 0.3.7 hard-codes mitex 0.2.6, whose prebuilt symbol spec predates
# Typst 0.15's renames (partial, chevron.l/r). The package shipped here is 0.2.8,
# so point generated imports at the copy that is actually resolved offline.
SHIPPED_MITEX_VERSION = "0.2.8"
MITEX_IMPORT_RE = re.compile(r"@preview/mitex:[0-9.]+")

# Font families with real multi-weight support across platforms.
# Sans is the default: CJK sans + Latin sans keeps inline English, digits and
# identifiers visually consistent with the Chinese text around them.
_FONT_FAMILIES = {
    "sans": (
        "Noto Sans SC",
        "PingFang SC",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "Liberation Sans",
        "Arial",
    ),
    "serif": (
        "Noto Serif SC",
        "Source Han Serif SC",
        "Songti SC",
        "SimSun",
        "Times New Roman",
        "Liberation Serif",
    ),
}
_MONO_FONTS = (
    "Consolas",
    "Menlo",
    "Liberation Mono",
    "DejaVu Sans Mono",
    "Noto Sans CJK SC",
    "Microsoft YaHei",
)
# A slightly darker ink for the chapter colour: it must stay readable while
# still being clearly distinct from black section headings.
_CHAPTER_INK = "#1d3557"

_THEME_COLORS = {
    "teal": ("#096B70", "#E7F5F2"),
    "blue": ("#247bbf", "#e8f2fc"),
    "green": ("#2f6d49", "#e8f5ee"),
    "orange": ("#d9531e", "#fdf0e8"),
    "purple": ("#6f42c1", "#f3ecfb"),
    "gray": ("#495057", "#f1f3f5"),
    "dark": ("#212529", "#e9ecef"),
}


def _literal(node: Node) -> str:
    return node.content if isinstance(node, Text) else ""


class _DocumentGenerator(md2typst.TypstGenerator):
    galleries = None
    breaks = ()

    def visit_Paragraph(self, node: Paragraph) -> str:
        if id(node) in self.breaks:
            return "#pagebreak(weak: true)"
        if self.galleries and id(node) in self.galleries:
            return render_gallery(self.galleries[id(node)], self, self.theme)
        return super().visit_Paragraph(node)

    def _scan_nodes(self, nodes: object, needed: set[str]) -> None:
        # md2typst's package scan follows children and items. Table cells
        # live under header and rows, so table-only math otherwise lacks mi.
        super()._scan_nodes(nodes, needed)
        if isinstance(nodes, tuple):
            for node in nodes:
                if isinstance(node, Table):
                    self._scan_nodes(node.header, needed)
                    for row in node.rows:
                        self._scan_nodes(row, needed)

    def _visit_children_inline(self, children: tuple[Node, ...]) -> str:
        # Typst reads /* and */ as comments, including at a markup boundary.
        # Delegate ordinary spans to md2typst to preserve its word-boundary rules.
        parts = []
        start = 0
        for i, node in enumerate(children):
            if not isinstance(node, Strong) or not node.children:
                continue
            before = _literal(children[i - 1]) if i else ""
            after = _literal(children[i + 1]) if i + 1 < len(children) else ""
            if (
                before.endswith("/")
                or after.startswith("/")
                or _literal(node.children[0]).startswith("/")
                or _literal(node.children[-1]).endswith("/")
            ):
                parts.append(super()._visit_children_inline(children[start:i]))
                # End the expression before a suffix such as ".py" (field access).
                parts.append("#strong[" + self._visit_children_inline(node.children) + "];")
                start = i + 1
        parts.append(super()._visit_children_inline(children[start:]))
        return "".join(parts)


_ALERTS = {
    "NOTE": ("说明", "Note", "#245A93"),
    "TIP": ("提示", "Tip", "#096B59"),
    "IMPORTANT": ("重要", "Important", "#6943A2"),
    "WARNING": ("警告", "Warning", "#91480D"),
    "CAUTION": ("注意", "Caution", "#A82D43"),
}


class _ModernGenerator(_DocumentGenerator):
    """Style semantic nodes before rendering, leaving literal examples intact."""

    def __init__(self, lang: str):
        super().__init__()
        self.lang = lang

    def visit_Paragraph(self, node: Paragraph) -> str:
        content = super().visit_Paragraph(node)
        if (len(node.children) == 1 and isinstance(node.children[0], Image)
                and not (self.galleries and id(node) in self.galleries)):
            return f"#align(center)[{content}]"
        return content

    def visit_MermaidBlock(self, node: MermaidBlock) -> str:
        return f"#align(center)[{super().visit_MermaidBlock(node)}]"

    def visit_BlockQuote(self, node: BlockQuote) -> str:
        first = node.children[0] if node.children else None
        if not isinstance(first, Paragraph) or not first.children:
            return super().visit_BlockQuote(node)
        match = re.fullmatch(r"\[!([A-Z]+)\](?:[ \t]+(.*))?", _literal(first.children[0]))
        if not match or match[1] not in _ALERTS:
            return super().visit_BlockQuote(node)
        zh, en, ink = _ALERTS[match[1]]
        rest = first.children[1:]
        if match[2]:
            rest = (Text(content=match[2]), *rest)
        elif rest and isinstance(rest[0], (SoftBreak, HardBreak)):
            rest = rest[1:]
        blocks = node.children[1:]
        if rest:
            blocks = (replace(first, children=rest), *blocks)
        if not blocks:
            return super().visit_BlockQuote(node)
        content = "\n\n".join(self.visit(child) for child in blocks)
        return f'#ts-alert(rgb("{ink}"), [{zh if self.lang == "zh" else en}])[\n{content}\n]'


def page_breaks(document):
    """Only standalone top-level directives. Fenced and inline examples stay literal."""
    return {id(node) for node in document.children if isinstance(node, Paragraph)
            and len(node.children) == 1 and _literal(node.children[0]).strip() == "::: pagebreak"}


def convert_markdown_body(markdown: str, *, modern: bool = False, lang: str = "zh",
                          base_dir=None, theme="minimal", image_layout=DEFAULT_LAYOUT, long_images="fit") -> str:
    document = fold_image_attrs(md2typst.get_parser().parse(markdown))
    generator = _ModernGenerator(lang) if modern else _DocumentGenerator()
    if base_dir is not None and "![" in markdown:
        generator.theme = theme
        generator.lang = lang
        generator.base_dir = Path(base_dir)
        document, plans = plan_document(document, generator.base_dir, theme, image_layout, long_images)
        generator.galleries = {key: rows for key, rows in plans.items()
                               if image_layout in ("auto", "pairs") or rows[0][0].strips
                               or rows[0][0].panel is not None}
    generator.breaks = page_breaks(document)
    body = generator.generate(document)
    return MITEX_IMPORT_RE.sub("@preview/mitex:" + SHIPPED_MITEX_VERSION, body)

def _cjk_spacing_rule(settings: dict) -> str:
    """Turn off the gap Typst puts between CJK and Latin text when asked to.

    Typst inserts about a quarter of an em between Chinese and a Latin letter or
    digit, so a group label is set with spaces around its number. That is the
    usual convention for prose and the default here. In short table labels some
    want the text exactly as written, so cjkSpacing false turns the gap off. It
    is left out when true, so existing documents and custom stylesheets behave
    as before.
    """
    return "" if settings.get("cjkSpacing", True) else "#set text(cjk-latin-spacing: none)\n"


def _running_header_rule(settings: dict, theme: str) -> str:
    """Put the current top-level heading in the page margin, when asked.

    A long report or book otherwise gives no sign of which chapter a page
    belongs to. The heading is looked up at layout time, so no page counting is
    involved: the header shows the last level-1 heading that starts on or before
    its page, falling back to level 2 for documents that never use level 1.

    Only outlined headings count. The contents page is itself a level-1 heading
    with outlined false, so counting it put the word Contents in the margin on
    the contents page and, for a document with no headings at all, on every body
    page. The first page and the cover carry none either, and slides and the
    homework info block have their own furniture.
    """
    if not settings.get("runningHeader") or theme in ("beamer", "homework"):
        return ""
    # Adjacent string literals would join into one line, and Typst needs a break
    # between statements, so the rule is built line by line.
    return "\n".join([
        "#set page(header: context {",
        "  let p = here().page()",
        "  if p > 1 {",
        "    let h = query(heading.where(level: 1, outlined: true)).filter(x => x.location().page() <= p)",
        "    if h.len() == 0 {",
        "      h = query(heading.where(level: 2, outlined: true)).filter(x => x.location().page() <= p)",
        "    }",
        "    if h.len() > 0 {",
        "      set text(size: 8.5pt, fill: luma(130))",
        "      align(right)[#h.last().body]",
        "    }",
        "  }",
        "})",
        "",
    ])


def build_preamble(
    lang: str,
    numbering: bool,
    theme: str = "minimal",
    heading_numbering: bool = True,
    accent: str = "blue",
    footer: str = "",
    title: str = "",
    author: str = "",
    font_family: str = "sans",
    style: str = "classic",
) -> str:
    """Return the Typst preamble for a document.

    style="classic" keeps the original look so existing documents do not
    change; style="modern" layers the redesigned hierarchy on top.
    """
    enhanced = theme == "academic" or style in STYLES[1:]
    base = _build_theme_preamble(
        lang, numbering, theme, heading_numbering, accent,
        "" if enhanced else footer, title, author
    )
    if not enhanced:
        return base
    heading_rule = (
        '"1.1"' if heading_numbering and theme != "beamer" else "none"
    )
    label = footer or (title if theme in ("beamer", "report") else "")
    return (base + _modern_style_block(theme, accent, font_family, heading_rule)
            + "\n" + _variant(theme, style) + _modern_footer(label, numbering, theme == "beamer"))


def _variant(theme, style):
    rules = ""
    if style == "editorial":
        rules = """// Editorial: serif text, warm headings and rules.
#set text(fill: rgb("#342F2A"))
#show heading.where(level: 1): set text(fill: ts-accent)
#show heading.where(level: 2): set text(fill: rgb("#342F2A"))
#show heading.where(level: 3): set text(style: "italic")
#set table(fill: (x,y) => if y == 0 { rgb("#F5EEE4") })
"""
    elif style == "mono":
        rules = """// Low-ink tables and figures for print.
#set text(fill: black)
#show heading: set text(fill: black)
#set table(fill: none, stroke: (x,y) => if y == 0 { (top: 1pt, bottom: 0.6pt) })
#show raw.where(block: true): set block(fill: none, stroke: 0.45pt + luma(160), radius: 0pt)
#show raw: set text(fill: black)
#show figure.caption: set text(fill: luma(65))
"""
    if theme == "academic":
        rules += f"""#set page(columns: 2)
#set columns(gutter: {PAPER_GUTTER_PT}pt)
#set text(size: 10pt)
#set par(leading: 0.54em, spacing: 0.55em, justify: true)
#show heading.where(level: 1): set text(size: 13pt, fill: black)
#show heading.where(level: 2): set text(size: 11pt, fill: black)
#show heading.where(level: 3): set text(size: 10pt, fill: black)
#show heading: set block(above: 10pt, below: 5pt)
// A column is narrow, and a section title split inside a word ("Opti-" on
// one line and "mization" on the next) is hard to scan. Headings break at
// spaces only; a hyphen the word already contains may still break.
#show heading: set text(hyphenate: false)
#show table: set text(size: 8.5pt)
#set table(inset: (x: 3pt, y: 4pt))
#show raw.where(block: true): set text(size: 8pt)
#show figure.caption: set text(size: 8.5pt)
"""
    return rules


def _modern_footer(label: str, numbering: bool, slide: bool) -> str:
    if not numbering and not label:
        return ""
    folio = "#counter(page).display(\"1 / 1\", both: true)" if numbering else ""
    progress = """
      place(top + left, dy: -8pt, rect(width: 100%, height: 1.6pt, fill: ts-rule))
      place(top + left, dy: -8pt, rect(width: 100% * counter(page).get().first() / counter(page).final().first(),
                            height: 1.6pt, fill: ts-accent))
    """ if slide and numbering else ""
    # Keep very long titles on a single line without shrinking the page count.
    return f"""#set page(footer: context {{
  set text(size: {10 if slide else 8.5}pt, fill: ts-muted)
  let label = "{_escape(label)}"
  layout(s => {{
    {progress}
    let short = label
    if measure(short).width > s.width * 0.8 {{
      short = short.clusters().slice(0, calc.min(30, short.clusters().len())).join() + "…"
    }}
    grid(columns: (1fr, auto), short, text(weight: 700, fill: ts-accent)[{folio}])
  }})
}})
"""


def _build_theme_preamble(
    lang: str,
    numbering: bool,
    theme: str = "minimal",
    heading_numbering: bool = True,
    accent: str = "blue",
    footer: str = "",
    title: str = "",
    author: str = "",
) -> str:
    page_numbering = 'numbering: "1"' if numbering else "numbering: none"
    slide_numbering = 'numbering: "1 / 1"' if numbering else "numbering: none"
    language = f'lang: "{lang}"' + (', region: "cn"' if lang == "zh" else "")
    heading_rule = (
        'numbering: "1.1"' if heading_numbering and theme != "beamer" else "numbering: none"
    )
    primary, bg = _THEME_COLORS.get(accent, _THEME_COLORS["blue"])
    footer_block = ""
    if footer:
        footer_block = f"""
#set page(background: {{
  place(bottom + center, dy: -0.5cm, text(size: 8pt, fill: luma(140))[{_escape(footer)}])
}})""" if theme != "beamer" else f"""
#set page(background: {{
  place(bottom + left, dx: 1.8cm, dy: -0.4cm, text(size: 10pt, fill: luma(140))[{_escape(footer)}])
}})"""
    if theme == "homework":
        # compact: no cover page, info header, straight into content
        header = ""
        if title:
            header = f"""#block(fill: rgb("{bg}"), inset: 10pt, radius: 4pt, width: 100%, breakable: true)[
  #text(size: 14pt, weight: 700, fill: rgb("{primary}"))[{_escape(str(title))}]
  #if "{_escape(str(author))}" != "" [
    #text(size: 10pt, fill: luma(80))[{_escape(str(author))}]
  ]
]
#v(0.8em)
"""
        return f"""// ---- typeset-mcp theme: homework (CJK-first, accent: {accent}) ----
#set page(paper: "a4", margin: (x: 2cm, y: 2cm), {page_numbering})
#set text({language}, size: 10.5pt, font: ("Times New Roman", "Liberation Serif", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei"))
#set par(justify: true, leading: 0.8em)
#set heading({heading_rule})
#show heading.where(level: 1): set text(size: 13pt, weight: 700, fill: rgb("{primary}"))
#show heading.where(level: 2): set text(size: 12pt, weight: 600, fill: luma(60))
#show raw.where(block: true): set block(fill: white, stroke: 0.6pt + rgb("{bg}").darken(35%), inset: 8pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei"), size: 9pt)
#show raw.where(block: false): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei")){footer_block}
{header}"""
    if theme == "beamer":
        return f"""// ---- typeset-mcp theme: beamer (CJK-first, accent: {accent}) ----
#set page(paper: "presentation-16-9", margin: (x: 1.8cm, y: 1.5cm), {slide_numbering})
#set text({language}, size: 18pt, font: ("Times New Roman", "Liberation Serif", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei"))
#set par(justify: false, leading: 1.0em)
#set heading(numbering: none)
#show heading.where(level: 1): set text(size: 30pt, weight: 700, fill: rgb("{primary}"))
#show heading.where(level: 2): set text(size: 26pt, weight: 700, fill: rgb("{primary}"))
#show heading.where(level: 1): it => {{ pagebreak(weak: true); it }}
#show heading.where(level: 2): it => {{ pagebreak(weak: true); it }}
#show raw.where(block: true): set block(fill: white, stroke: 0.6pt + rgb("{bg}").darken(35%), inset: 10pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei"), size: 13pt)
#show raw.where(block: false): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei")){footer_block}
"""
    return f"""// ---- typeset-mcp theme: {theme} (CJK-first, accent: {accent}) ----
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.5cm), {page_numbering})
#set text({language}, size: 10.5pt, font: ("Times New Roman", "Liberation Serif", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei"))
#set par(justify: true, leading: 0.8em)
#set heading({heading_rule})
#show heading.where(level: 1): set text(fill: rgb("{primary}"))
#show raw.where(block: true): set block(fill: white, stroke: 0.6pt + rgb("{bg}").darken(35%), inset: 8pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei"), size: 9pt)
#show raw.where(block: false): set text(font: ("Consolas", "Menlo", "Liberation Mono", "DejaVu Sans Mono", "Noto Sans CJK SC", "Microsoft YaHei")){footer_block}
"""




def _typst_font_tuple(names) -> str:
    return "(" + ", ".join('"%s"' % name for name in names) + ")"


def _modern_style_block(theme: str, accent: str, font_family: str, heading_rule: str) -> str:
    """Typst rules for the modern visual style.

    Design intent: a clear four-step hierarchy that is told apart by size,
    weight and colour at once (not colour alone), generous three-line tables,
    and paragraph spacing instead of first-line indents. Chapter headings carry
    no rule underneath by request.
    """
    body_font = _typst_font_tuple(_FONT_FAMILIES.get(font_family, _FONT_FAMILIES["sans"]))
    mono_font = _typst_font_tuple(_MONO_FONTS)
    primary, bg = _THEME_COLORS.get(accent, _THEME_COLORS["blue"])
    # Slides have far more room, so every step is scaled up.
    slide = theme == "beamer"
    table_anchor = ""
    table_spacing = ""
    table_break = "natural.height > 180pt"
    if theme not in ("beamer", "academic"):
        # Capture the cursor outside layout(). Inside it, here() follows the
        # table to the next page, oscillating between breaking and keeping.
        table_anchor = "let origin = here().position().y\n    block(height: 0pt, below: 0pt)[]"
        margin = (PAGE_HEIGHT_PT - image_area(theme)[1]) / 2
        table_spacing = f"""{TABLE_SPACING_SLOT}
      let body-height = if page.height == auto {{ 0pt }} else {{ page.height - {2 * margin:.2f}pt }}
      let room = if page.height == auto {{ 0pt }} else {{ body-height + {margin:.2f}pt - origin }}
      let tail = natural.height - room
      // Only the extra balanced trial relaxes wrapped lines in a long table.
      // Measure before changing leading so the condition cannot oscillate.
      let short-tail = body-height > 0pt and natural.height > body-height and tail > 0pt and tail < body-height * 0.6
      set par(leading: 0.96em) if ts-relax-tables and short-tail and par.leading == 0.58em"""
        table_break = f"""{{
        // md2typst emits one table.header followed by row-major body cells.
        // A short distance does not predict a row count for tall wrapped cells.
        let rows = 1 + (it.children.len() - 1) / calc.max(1, it.columns.len())
        let regular = natural.height <= rows * {TABLE_ROW_LIMIT_PT}pt
        let fits-next = body-height > 0pt and natural.height <= body-height * {TABLE_KEEP_FRACTION}
        natural.height > 180pt and not (regular and fits-next and tail > 0pt and tail <= {TABLE_TAIL_PT}pt)
      }}"""
    chapter = 30 if slide else (16 if theme == "homework" else 22)
    section = 29 if slide else (13 if theme == "homework" else 15)
    sub = 19 if slide else 11.5
    code = 15 if slide else 9
    list_gap = "1.05em" if slide else "0.4em"
    # Keep the slide break rules from the base style intact.
    heading_gap = (
        """#set text(size: 20pt)
#show heading: set block(below: 27pt)
#set list(spacing: 1.35em)
#set enum(spacing: 1.35em)"""
        if slide
        else """#show heading: set block(sticky: true, above: 13pt, below: 6pt)
#show heading.where(level: 1): set block(above: 22pt, below: 11pt)
#show heading.where(level: 2): set block(above: 17pt, below: 8pt)"""
    )
    return f"""// ---- typeset-mcp style: modern ({font_family}, accent: {accent}) ----
#let ts-ink = rgb("#162C43")
#let ts-muted = rgb("#506478")
#let ts-rule = rgb("#C9D6DF")
#let ts-accent = rgb("{primary}").darken({15 if accent in ("blue", "orange") else 0}%)
#let ts-tint = rgb("{bg}")
#set text(font: {body_font}, fill: rgb("#203144"))
#set par(justify: {"false" if slide else "true"}, leading: 0.78em, spacing: 0.68em)
#set heading(numbering: {heading_rule})
{heading_gap}
#show heading.where(level: 1): set text(size: {chapter}pt, weight: 700, fill: rgb("{_CHAPTER_INK}"))
#show heading.where(level: 2): set text(size: {section}pt, weight: 700, fill: {"ts-ink" if slide else "ts-accent"})
#show heading.where(level: 3): set text(size: {sub}pt, weight: 700, fill: {"ts-accent" if slide else "ts-ink"})
#show heading.where(level: 4): set text(size: {16 if slide else 10.5}pt, weight: 700, fill: ts-muted)
#show outline.entry: it => {{
  v(if it.level == 1 {{ 17pt }} else {{ 9pt }}, weak: true)
  it
}}
#show outline.entry.where(level: 1): set text(size: 12pt, weight: 700, fill: ts-ink)
#show outline.entry.where(level: 2): set text(fill: ts-muted)
#set outline.entry(fill: repeat[ #box(width: 3pt, height: 0.45pt, fill: ts-rule) #h(2pt)])
#let ts-alert(ink, label, body) = block(
  width: 100%, fill: ink.lighten(94%), stroke: (left: 2pt + ink),
  inset: (x: 1em, y: 0.85em), above: 0.9em, below: 0.9em,
)[
  #block(sticky: true, below: 0.5em)[#text(weight: 700, fill: ink, label)]
  #body
]
#show quote.where(block: true): it => block(
  width: 100%, inset: (x: 1em, y: 0.65em), stroke: (left: 2pt + ts-accent),
  fill: ts-tint.lighten(42%), it.body)
// Three-line table with a tinted header row. Styling must be given to table()
// as position functions: "show table.header: set table.cell(...)" has no effect
// in Typst 0.15 because the header is a wrapper, not the cells themselves.
#set table(
  inset: (x: 9pt, y: 6.5pt),
  fill: (x, y) => if y == 0 {{ ts-tint }} else if calc.even(y) {{ rgb("#F6F8FA") }},
  stroke: (x, y) => if y == 0 {{ (top: 1pt + ts-accent, bottom: 0.55pt + ts-rule) }},
)
#show table: set text(size: {17 if slide else 10}pt)
#show table: set par(justify: false, leading: 0.58em)
#show table.header: set text(weight: 700, fill: ts-ink)
// Gap after a table is governed by par spacing, so add it explicitly.
// Without a finite width, measure() gives fractional columns zero space.
// Use a breakable block so long tables can continue on the next page.
#show table: it => {{
  v(0.9em)
  context {{
    {table_anchor}
    // `layout` hands the available width to a callback as a dictionary.
    layout(avail => {{
      {TABLE_BREAK_RULE}
      let natural = measure(it, width: avail.width)
      {table_spacing}
      let width = calc.min(natural.width + 0.1pt, avail.width)
      {"set align(center)" if slide else ""}
      // Move a short table as a unit, including its closing rule.
      block(width: width, breakable: {table_break}, {{
        {"align(left, it)" if slide else "it"}
        v(-0.55em)
        line(length: 100%, stroke: 0.7pt + ts-accent)
      }})
    }})
  }}
  v(1.1em)
}}
#show figure.caption: set text(size: {13 if slide else 9}pt, fill: ts-muted)
#show figure.caption: set align(left)
#show figure: set block(above: 1em, below: 1.2em)
#show raw.where(block: true): set block(fill: white, stroke: 0.6pt + ts-rule, inset: 10pt, radius: 3pt, width: 100%)
#show raw.where(block: true): set text(font: {mono_font}, size: {code}pt)
// Move short listings together. Long listings still flow across pages.
#show raw.where(block: true): it => {{
  if it.text.split("\\n").len() <= 12 {{ block(breakable: false, it) }} else {{ it }}
}}
#show raw.where(block: false): set text(font: {mono_font}, fill: ts-accent)
#show link: set text(fill: ts-accent)
#set list(indent: 0.35em, body-indent: 0.6em, marker: text(fill: ts-accent)[•])
#set enum(indent: 1.4em, body-indent: 0.5em)
#show list: set block(above: {list_gap}, below: {list_gap})
#show enum: set block(above: {list_gap}, below: {list_gap})"""


def _escape(value: str) -> str:
    # "#" starts code in Typst, so a title such as "C# 笔记" would break.
    return (
        value.replace("\\", "\\\\")
        .replace("#", "\\#")
        .replace('"', '\\"')
        .replace("@", "\\@")
    )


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


def _author_markup(settings: dict, inline_notes: list[str] | None = None) -> str:
    """Author names joined with commas, each carrying its cover footnote."""
    author = settings.get("author")
    notes = settings.get("authorNotes")
    notes = notes if isinstance(notes, dict) else {}
    if isinstance(author, list):
        names = [str(part).strip() for part in author]
    elif isinstance(author, str):
        names = [part.strip() for part in author.split(",")]
    else:
        names = []
    rendered = []
    for name in names:
        clean = name.strip()
        if clean and clean in notes:
            note = str(notes[clean]).strip()
            if inline_notes is None:
                rendered.append(f"{_escape(clean)}#footnote[{_escape(note)}]")
            else:
                if note not in inline_notes:
                    inline_notes.append(note)
                rendered.append(f"{_escape(clean)}#super[{inline_notes.index(note) + 1}]")
        elif clean:
            rendered.append(_escape(clean))
    return ", ".join(rendered)


def _cover_block(title, subtitle, author, date, sizes=(26, 14, 12), author_notes=None) -> str:
    notes = author_notes if isinstance(author_notes, dict) else {}
    author = _author_markup({"author": author, "authorNotes": notes})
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
    date_text = _escape(str(date)) if date else ""
    meta = " \u00b7 ".join(part for part in (author, date_text) if part)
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


def _decode_image_paths(body: str, base_dir: Path | None) -> str:
    """Undo the markdown parser's percent-encoding of non-ASCII image paths.

    The CommonMark layer encodes CJK filenames; Typst then cannot find the
    file. Decoding is only applied when the decoded file exists (or no
    base_dir is known), so files genuinely named with % survive.
    """

    def replace(match) -> str:
        path = match.group(1)
        if "%" not in path:
            return match.group(0)
        decoded = urllib.parse.unquote(path)
        if decoded == path:
            return match.group(0)
        # absolute paths (decoded from %3A%5C... etc.) check existence directly
        if re.match(r"^(?:[A-Za-z]:[\\/]|/)", decoded):
            if Path(decoded.replace("\\", "/")).is_file():
                return f'#image("{decoded}"'
            return match.group(0)
        if base_dir is not None and not (base_dir / decoded).is_file():
            return match.group(0)
        return f'#image("{decoded}"'

    return re.sub(r'#image\("([^"]+)"', replace, body)


BIG_DELIMS_RE = re.compile(r"\\Big[lr]?[\\\[\]()|\\lceil\\lfloor\\langle\\lvert\\lVert]")


def _fix_big_delimiters(body: str) -> str:
    """Replace unsupported \\Big+delim combos with \\left/\\right pairs.

    mitex cannot compile \\Big\\lceil or \\Big\\lfloor; LaTeX papers use them
    freely. This pass converts the known-bad patterns to the equivalent
    \\left/\\right form that mitex handles correctly.
    """
    replacements = {
        r"\Big\lceil": r"\left\lceil",
        r"\Big\rfloor": r"\right\rfloor",
        r"\Big\lfloor": r"\left\lfloor",
        r"\Big\rceil": r"\right\rceil",
        r"\Big\langle": r"\left\langle",
        r"\Big\rangle": r"\right\rangle",
        r"\Big\lvert": r"\left\lvert",
        r"\Big\rvert": r"\right\rvert",
        r"\Big\lVert": r"\left\lVert",
        r"\Big\rVert": r"\right\rVert",
        r"\Bigl\lceil": r"\left\lceil",
        r"\Bigr\rceil": r"\right\rceil",
        r"\Bigl\lfloor": r"\left\lfloor",
        r"\Bigr\rfloor": r"\right\rfloor",
        r"\big\lceil": r"\left\lceil",
        r"\big\rfloor": r"\right\rfloor",
        r"\big\lfloor": r"\left\lfloor",
        r"\big\rceil": r"\right\rceil",
    }
    for old, new in replacements.items():
        body = body.replace(old, new)
    return body


def _escape_tildes(body: str) -> str:
    """Escape bare ~ so Typst renders a literal tilde, not a nbsp.

    Fenced raw blocks, typst directive lines (starting with #), and inline
    code (between backticks) are left untouched.
    """
    out: list[str] = []
    fence = ""
    for line in body.splitlines():
        if fence:
            out.append(line)
            if line.startswith(fence[:3]):
                fence = ""
            continue
        stripped = line.lstrip()
        if stripped.startswith("\u0060\u0060\u0060"):
            fence = "\u0060\u0060\u0060"
            out.append(line)
            continue
        if stripped.startswith("#"):
            out.append(line)
            continue
        parts = line.split("\u0060")
        for index in range(0, len(parts), 2):  # even indexes are text
            if "~" in parts[index]:
                parts[index] = parts[index].replace("~", "\\~")
        out.append("\u0060".join(parts))
    return "\n".join(out)


def relocate_image_paths(source: str, prefix: str) -> str:
    """Rewrite image paths for a .typ file moved into a build directory.

    Inside a code argument the call loses its "#", as in a figure call, so
    both forms are matched. Raw text quoting the syntax is left alone.
    """
    if not prefix:
        return source

    # A call starts after "#", an opening bracket or whitespace, so an
    # "image(" inside an identifier such as "someimage(" is left alone.
    call = re.compile(r'(?<![\w.])(#?image\(\s*")([^"]+)(")')
    remote = re.compile(r"^(https?://|data:|/)", re.IGNORECASE)

    def relocate(segment: str) -> str:
        return call.sub(
            lambda m: m.group(0)
            if remote.match(m.group(2))
            else m.group(1) + prefix + "/" + m.group(2) + m.group(3),
            segment,
        )

    # Odd segments are raw text between backticks; leave them untouched.
    parts = source.split("`")
    return "`".join(part if i % 2 else relocate(part) for i, part in enumerate(parts))


# Typst decodes by the file extension, so a JPEG stored as "x.png" fails with
# "Invalid PNG signature". Such a file is served under its real extension.
_REAL_EXTENSION = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}


def _correct_extension(source: Path, base_dir: Path) -> str | None:
    """Path to `source` relative to `base_dir`, with its real format's extension.

    Returns None when the name already matches the content or nothing can be
    said about it, in which case the original path should be used.
    """
    real_format = probe_image(source).get("format")
    extension = _REAL_EXTENSION.get(real_format)
    if not extension or source.suffix.lower() == extension:
        return None
    import hashlib, shutil
    assets = base_dir / ".typeset-assets"
    assets.mkdir(exist_ok=True)
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()[:16]
    target = assets / (digest + extension)
    if not target.exists():
        shutil.copy2(source, target)
    return f".typeset-assets/{target.name}"


def _constrain_images(body: str, base_dir: Path, theme: str = "minimal") -> str:
    """Preserve requested sizes within the page and fit unsized images at 96 dpi."""
    body_width, body_height = image_area(theme)

    def replace(match) -> str:
        raw_path, extra = match.group(1), (match.group(2) or "").strip()
        if re.match(r"^(https?://|data:)", raw_path, re.IGNORECASE):
            return match.group(0)
        # Absolute path: resolve and rewrite to a Typst-accessible form
        is_absolute = bool(re.match(r"^(?:[A-Za-z]:[\\/]|/)", raw_path))
        # ../ paths that escape the base_dir are also "absolute" for our purposes:
        # resolve them and copy into .typeset-assets so Typst can access them
        resolved: Path | None = None
        if not is_absolute and raw_path.startswith("../"):
            # ../ paths that escape base_dir cannot be read by Typst (root escape).
            candidate = (base_dir / raw_path).resolve()
            try:
                candidate.relative_to(base_dir.resolve())
            except ValueError:
                is_absolute = True
                resolved = candidate
        if is_absolute:
            # Resolve relative to base_dir, never the process CWD: an absolute
            # or ../ path resolved from CWD points somewhere unrelated.
            if resolved is None:
                resolved = Path(raw_path.replace("\\", "/"))
                if not resolved.is_absolute():
                    resolved = (base_dir / resolved).resolve()
                else:
                    resolved = resolved.resolve()
            if not resolved.is_file():
                return match.group(0)
            # inside base_dir: rewrite as relative
            try:
                path = str(resolved.relative_to(base_dir.resolve())).replace("\\", "/")
            except ValueError:
                # outside base_dir: copy to .typeset-assets like remote images
                import hashlib, shutil
                assets = base_dir / ".typeset-assets"
                assets.mkdir(exist_ok=True)
                digest = hashlib.sha256(str(resolved).encode()).hexdigest()[:16]
                # Use the REAL format's extension: a JPEG stored as .png makes
                # Typst fail with "Invalid PNG signature".
                real_fmt = probe_image(resolved).get("format") or resolved.suffix.lstrip(".")
                ext = {"jpeg": ".jpg"}.get(real_fmt, resolved.suffix)
                target = assets / (digest + ext)
                if not target.exists():
                    shutil.copy2(resolved, target)
                path = f".typeset-assets/{target.name}"
        else:
            # Inside base_dir the file is reachable as it is, unless its name
            # claims a format it does not have.
            inside = base_dir / raw_path.replace("\\", "/")
            path = _correct_extension(inside, base_dir) if inside.is_file() else None
            path = path or raw_path
        candidate = base_dir / path
        if not candidate.is_file():
            return match.group(0)
        info = probe_image(candidate)
        if not info["width"] or not info["height"]:
            # Unknown dimensions: cannot constrain, but if the path was already
            # rewritten (escaped ../ or absolute), still emit the accessible path
            # instead of falling back to the original Typst-inaccessible one.
            if is_absolute:
                args = extra if extra else ""
                return f'#image("{path}"' + (f", {args}" if args else "") + ")"
            return match.group(0)
        aspect = info["width"] / info["height"]
        max_width = min(body_width, body_height * aspect)
        max_height = min(body_height, body_width / aspect)
        axes = {m[1] for m in IMAGE_DIMENSION_RE.finditer(extra) if m[1]}
        if axes:
            def cap(m):
                axis, value, unit = m.groups()
                if axis is None:
                    return m[0]
                extent = body_width if axis == "width" else body_height
                limit = max_width if axis == "width" else max_height
                if unit == "%":
                    ratio = min(float(value), limit * 100 / extent)
                    return f"{axis}: {ratio:g}%"
                if unit == "em":
                    return f"{axis}: calc.min(({value}em).to-absolute(), {limit:.2f}pt)"
                points = float(value) * {"pt": 1, "mm": 72/25.4, "cm": 72/2.54, "in": 72}[unit]
                return m[0] if points <= limit else f"{axis}: {limit:.2f}pt"

            args = IMAGE_DIMENSION_RE.sub(cap, extra)
            if len(axes) == 2:
                args += ', fit: "contain"'
        else:
            width = min(info["width"] * 0.75, max_width)
            size = "100%" if width == body_width else f"{width:.2f}pt"
            args = f"width: {size}" + (f", {extra}" if extra else "")
        call = f'#image("{path}", {args})'
        return f"#context [{call}]" if ".to-absolute()" in args else call

    def fit_line(line: str) -> str:
        # A Markdown paragraph containing a row of figures should wrap as
        # individual, indivisible inline boxes. Typst images alone are blocks.
        if line.count("#image(") >= 2 and not IMAGE_CALL_RE.sub("", line).strip():
            return IMAGE_CALL_RE.sub(lambda m: f"#box[{replace(m)}]", line)
        return IMAGE_CALL_RE.sub(replace, line)

    return "\n".join(fit_line(line) if "#image(" in line else line for line in body.split("\n"))


def _strip_leading_heading(body: str, title: str) -> str:
    match = HEADING_LINE_RE.search(body)
    if match and match.group(1).strip() == title.strip():
        return body[: match.start()] + body[match.end() :].lstrip("\n")
    return body


HEADING_ANY_RE = re.compile(r"(?m)^(={2,6}) (.+)$")


MANUAL_NUMBER_RE = re.compile(r"^\d+(\.\d+)*[.、\s]")


def _headings_carry_manual_numbers(body: str) -> bool:
    """True when most headings already start with their own number.

    Documents migrated from LaTeX or exported from editors often keep
    "2.1 方法" in the heading text. Layering automatic numbering on top
    prints "2.1 2.1 方法". Treated as the user's intent only when the
    majority of headings are numbered, so one stray numbered heading does
    not switch numbering off for the whole document.
    """
    # Accept both Markdown ("## ") and Typst ("== ") headings: the check
    # runs before conversion in some paths and after it in others.
    headings = re.findall(r"(?m)^(?:={1,6}|#{1,6}) +(.+)$", body)
    if len(headings) < 2:
        return False
    numbered = sum(1 for h in headings if MANUAL_NUMBER_RE.match(h.strip()))
    return numbered * 2 > len(headings)

def _promote_headings(body: str) -> str:
    """Shift headings up one level when the top level is '=='.

    A document whose sections start at '##' would otherwise number them
    0.1, 0.2, ... in the outline. Applies to minimal and report; beamer
    keeps '==' as the slide boundary by design.
    """
    if re.search(r"(?m)^= ", body):
        return body  # already has level 1

    # find the shallowest heading level
    levels = [len(m.group(1)) for m in re.finditer(r"(?m)^(=+) ", body)]
    if not levels:
        return body  # no headings at all
    deficit = min(levels) - 1
    if deficit <= 0:
        return body

    def shift(match) -> str:
        new_len = max(1, len(match.group(1)) - deficit)
        return "=" * new_len + " " + match.group(2)

    return HEADING_ANY_RE.sub(shift, body)


def markdown_to_typst(markdown: str, frontmatter: dict | None = None, base_dir: Path | None = None) -> str:
    """Convert Markdown text to compilable Typst source."""
    settings = frontmatter or {}
    lang = settings.get("lang") if isinstance(settings.get("lang"), str) else "zh"
    numbering = settings.get("numbering", True)
    if not isinstance(numbering, bool):
        numbering = True
    heading_numbering = settings.get("headingNumbering", True)
    if not isinstance(heading_numbering, bool):
        heading_numbering = True
    style, font_family, accent = design(settings)
    if not isinstance(accent, str) or accent not in _THEME_COLORS:
        accent = "blue"
    footer = settings.get("footer") if isinstance(settings.get("footer"), str) else ""
    theme = settings.get("theme") if isinstance(settings.get("theme"), str) else None
    if theme not in KNOWN_THEMES:
        theme = "minimal"
    # The user's explicit choice always wins; otherwise avoid doubled numbers
    # ("2.1 2.1 方法") when the headings already carry their own.
    numbering_auto = False
    if "headingNumbering" not in settings and heading_numbering and theme != "beamer":
        if _headings_carry_manual_numbers(markdown):
            heading_numbering = False
            numbering_auto = True
    # Citations: swap the ::: bibliography block for a placeholder before
    # conversion (so md2typst does not mangle the directive), then restore
    # it as a Typst bibliography call and turn [@key] into #cite(<key>).
    bib_placeholder = BIB_PLACEHOLDER
    bib_path = None
    if has_citations(markdown):
        markdown, bib_path = resolve_bibliography(markdown, Path(base_dir) if base_dir else Path("."))
    try:
        enhanced = style != "classic" or theme == "academic"
        body = convert_markdown_body(
            markdown, modern=enhanced, lang=lang, base_dir=base_dir,
            theme=theme, image_layout=settings.get("imageLayout", DEFAULT_LAYOUT),
            long_images=settings.get("longImages", "fit"),
        )
    except TypesetError:
        raise
    except Exception as error:  # parser internals raise assorted types
        raise TypesetError("CONVERT_FAILED", f"markdown conversion failed: {error}") from error
    # md2typst renders its own title block from frontmatter title keys; the
    # themes here own title rendering, so drop the call (the #let variables
    # stay, inert and reusable by custom stylesheets).
    body = MAKE_TITLE_CALL_RE.sub("", body)
    body = _decode_image_paths(body, Path(base_dir) if base_dir else None)
    body = _fix_big_delimiters(body)
    body = _escape_tildes(body)
    if base_dir is not None:
        body = _constrain_images(body, Path(base_dir), theme)
    body = convert_columns(body, theme)
    body = convert_references(body)
    # Numbered figures and tables: wrap first, then bind table captions,
    # then turn {{@label}} references into Typst refs. Order matters: the
    # reference pass must see the labels the first two passes create.
    body = convert_figures(body, lang)
    body = bind_table_captions(body, lang)
    body = convert_figure_refs(body)
    if enhanced:
       body = constrain_wide_tables(
            body, PAPER_COLUMN_PT if theme == "academic" else None)
    # Citations come last: they turn escaped "[@key]" into #cite(<key>).
    if bib_path is not None or bib_placeholder in body:
        body = convert_citations(body)
        bib_call = bibliography_block(
            bib_path,
            lang,
            settings.get("bibStyle"),
            settings.get("bibTitle"),
        )
        body = body.replace(bib_placeholder, bib_call)

    title = settings.get("title")
    heading = HEADING_LINE_RE.search(body)
    heading_text = heading.group(1).strip() if heading else None
    resolved = title if isinstance(title, str) and title else heading_text
    front = build_preamble(
        lang,
        numbering,
        theme,
        heading_numbering,
        accent,
        footer,
        str(resolved or ""),
        str(settings.get("author") or ""),
        font_family,
        style,
    )
    if resolved:
        front += _document_block(settings, resolved)
    front += _cjk_spacing_rule(settings)
    front += _running_header_rule(settings, theme)
    if settings.get("pagination") == "balanced" and theme != "beamer":
        front += "// typeset-mcp pagination slot\n"
    if base_dir is not None:
        front += _inline_stylesheets(settings, Path(base_dir))

    if theme == "homework":
        # no cover page, no outline; title is rendered as a header block in preamble
        body = _promote_headings(body)
        heading = HEADING_LINE_RE.search(body)
        if isinstance(title, str) and title and not heading:
            body = f"= {title}\n\n" + body
        return front + "\n" + body

    if theme in ("report", "beamer", "academic"):
        if resolved:
            body = _strip_leading_heading(body, resolved)
            if theme in ("report", "academic"):
                body = _promote_headings(body)
        cover = front_pages(settings, theme, resolved)
        return front + "\n" + cover + "\n" + body
    body = _promote_headings(body)
    heading = HEADING_LINE_RE.search(body)
    if isinstance(title, str) and title and not heading:
        body = f"= {title}\n\n" + body
    return front + "\n" + body


def front_pages(settings: dict, theme: str, title: str | None) -> str:
    """Shared cover and optional report contents for documents and books."""
    if not title:
        return ""
    if theme == "academic":
        return _paper_header(settings, title)
    if theme == "report":
        cover = build_cover(settings, title)
        if choose_layout(settings) != "minimal" and settings.get("outline", True):
            label = "目录" if settings.get("lang", "zh") == "zh" else "Contents"
            cover += f"\n#outline(title: [{label}], depth: 2)\n#pagebreak()\n"
        return cover
    if theme == "beamer":
        if settings.get("style") in ("modern", "editorial"):
            return modern_cover(settings, title, slide=True)
        return _cover_block(title, settings.get("subtitle"), settings.get("author"),
                            settings.get("date"), sizes=(32, 18, 14),
                            author_notes=settings.get("authorNotes"))
    return ""


def _paper_header(settings: dict, title: str) -> str:
    """Full-width title and metadata above two flowing columns on page one."""
    zh = settings.get("lang", "zh") == "zh"
    parts = [
        '#place(top + center, scope: "parent", float: true, clearance: 14pt)[',
        '#set par(justify: false, leading: 0.56em)',
        '#align(center)[',
        f'#text(size: 18pt, weight: 700)[{_escape(title)}]',
    ]
    # A floating title cannot emit footnotes on the parent page. Keep the
    # corresponding author and equal-contribution notes with the byline.
    notes = []
    authors = _author_markup(settings, notes)
    for key, size in (("subtitle", 12), ("author", 11), ("affiliation", 10), ("date", 9)):
        if settings.get(key):
            value = authors if key == "author" else _escape(str(settings[key]))
            parts.append(f'#v(5pt)\n#text(size: {size}pt)[{value}]')
    if notes:
        values = "   ".join(f"#super[{i}] {_escape(note)}" for i, note in enumerate(notes, 1))
        parts.append(f'#v(4pt)\n#text(size: 8pt)[{values}]')
    parts.append("]\n#set align(left)")
    for label, value in [
        ("摘要" if zh else "Abstract", settings.get("abstract")),
        ("关键词" if zh else "Keywords", " · ".join(map(str, settings.get("keywords") or []))),
    ]:
        if value:
            parts.append(f'#v(6pt)\n#block(width: 100%)[#strong[{label}] #h(5pt) #text("{_escape(str(value))}")]')
    parts.append("]")
    return "\n".join(parts) + "\n"
