"""Plan rows of unsized, standalone Markdown images before Typst conversion."""

from __future__ import annotations

import math
import urllib.parse
from dataclasses import dataclass, replace
from pathlib import Path

from md2typst.ast import Emphasis, HardBreak, Heading, Image, Paragraph, SoftBreak, Text

from .imageinfo import probe_image
from .layout import TEXT_WIDTH_PT, image_area
from .longimages import StripPlan, materialize, plan_strips

GAP = 12


@dataclass(frozen=True)
class Picture:
    node: Image
    width: float
    height: float
    caption: Paragraph | None = None
    strips: StripPlan | None = None

    @property
    def aspect(self):
        return self.width / self.height


def _pictures(node, base: Path, *, raster_only=False, split_area=None) -> list[Picture]:
    if not isinstance(node, Paragraph):
        return []
    result = []
    for child in node.children:
        if isinstance(child, (SoftBreak, HardBreak)) or (
            isinstance(child, Text) and not child.content.strip()
        ):
            continue
        # Mixed content, labels and author-specified dimensions take precedence.
        if not isinstance(child, Image) or child.width or child.height:
            return []
        path = base / urllib.parse.unquote(child.url)
        if not path.is_file():
            return []
        info = probe_image(path)
        if not info["width"] or not info["height"] or (raster_only and info["format"] == "svg"):
            return []
        w, h = info["width"] * .75, info["height"] * .75
        if split_area and len(node.children) == 1 and info["format"] in ("png", "jpeg", "webp"):
            strips = plan_strips(path, w, h, *split_area)
            if strips:
                return [Picture(child, strips.width, strips.height, strips=strips)]
        result.append(Picture(child, w, h))
    return result


def _extreme(p):
    return p.aspect >= 4 or p.aspect <= .25


def _rows(items, width, height, mode):
    i = 0
    while i < len(items):
        pair = items[i:i+2]
        if len(pair) == 2:
            limits = [min(1, width / p.width, height / p.height) for p in pair if not _icon(p)]
            if any(_extreme(p) for p in pair) or (limits and max(limits) > 2 * min(limits)):
                pair = pair[:1]
        if len(pair) == 2 and mode != "pairs":
            # Do not trade away most of a screenshot's readable width. Small
            # images and portrait pairs tolerate a shared row much better.
            shared = (width - GAP) / sum(p.width for p in pair)
            if any(min(p.width, width) > shared * p.width * 1.6 and p.aspect > 1
                   for p in pair):
                pair = pair[:1]
        yield pair
        i += len(pair)


def _icon(p):
    # Keep small UI icons (up to 64 x 64 px) at their intrinsic size.
    return max(p.width, p.height) <= 48


def _fit_rows(rows, width, height):
    """Share a scale without letting a panorama or 8K outlier shrink a section."""
    scales = []
    for row in rows:
        room = width - GAP * (len(row) - 1)
        room -= sum(p.width for p in row if _icon(p))
        scalable = [p for p in row if not _icon(p)]
        scales.append(min(1, room / sum(p.width for p in scalable),
                          height / max(p.height for p in scalable)) if scalable else 1)
    # Start with the tightest constraint. No ordinary row gives up more than
    # half of its independently fitted size just to match another screenshot.
    shared = 0
    for i in sorted(range(len(rows)), key=scales.__getitem__):
        if any(_extreme(p) for p in rows[i]):
            continue
        if scales[i] > 2 * shared:
            shared = scales[i]
        scales[i] = shared
    return [[p if _icon(p) else replace(p, width=p.width * scale, height=p.height * scale)
             for p in row] for row, scale in zip(rows, scales)]


def _single_sections(doc, base, width, height, slide, split_area):
    """Scale standalone raster images in place. Captions and prose stay put."""
    plans = {}
    sizes = {}
    section = []

    def flush():
        if section:
            # Reserve room for slide headings and gaps between stacked images.
            budget = height * .96
            if slide and len(section) > 1:
                budget = (height - 18) / 2
            fitted = _fit_rows([[p] for p in section], width, budget)
            plans[id(section[0].node)] = fitted
            for original, (p,) in zip(section, fitted):
                # Leave unconstrained images and full-width fits to the normal
                # renderer (including its responsive 100% width).
                if p.width + .005 < min(original.width, width, height * p.aspect):
                    sizes[id(p.node)] = replace(p.node, width=f"{p.width:.5f}pt")
        section.clear()

    in_columns = False
    for node in doc.children:
        if isinstance(node, Heading):
            flush()
        elif isinstance(node, Paragraph):
            first = node.children[0] if node.children else None
            if isinstance(first, Text) and first.content.strip().startswith(":::"):
                flush()
                in_columns = first.content.strip().startswith("::: columns")
            elif not in_columns:
                pictures = _pictures(node, base, raster_only=True, split_area=split_area)
                if pictures and pictures[0].strips:
                    flush()
                    plans[id(node)] = [pictures]
                else:
                    section.extend(pictures)
    flush()
    if not sizes:
        return doc, plans
    children = tuple(
        replace(node, children=tuple(sizes.get(id(c), c) for c in node.children))
        if isinstance(node, Paragraph) and id(node) not in plans else node for node in doc.children
    )
    return replace(doc, children=children), plans


def plan_document(doc, base: Path, theme: str, mode: str, long_images="fit"):
    """Merge only adjacent top-level image paragraphs. Return the AST and row plans."""
    width, height = image_area(theme)
    split_area = (width, height) if long_images == "split" and theme != "beamer" else None
    if mode == "single":
        return _single_sections(doc, base, width, height, theme == "beamer", split_area)
    children = []
    plans = {}
    pending = []
    in_columns = False

    def flush(caption=None):
        if not pending:
            return
        rows = list(_rows(pending, width, height, mode))
        slide = theme == "beamer"
        grouped = len(pending) > 1
        # Leave space for the heading, gaps, and up to two caption lines.
        per_page = min(len(rows), 2) if slide else 1
        budget = (height - (per_page - 1) * GAP) / per_page
        if grouped:
            budget -= 46 if slide else 34
        elif not slide:
            budget *= 0.80
        if caption is not None:
            pending[0] = replace(pending[0], caption=caption)
            fitted = _fit_rows([pending], TEXT_WIDTH_PT, budget * .65)
        else:
            fitted = _fit_rows(rows, width, budget)
        # Keep caption children in the tree for md2typst's math/import scan.
        children_in_row = tuple(p.node for p in pending)
        if caption is not None:
            children_in_row += caption.children
        node = Paragraph(children=children_in_row)
        children.append(node)
        plans[id(node)] = fitted
        pending.clear()

    for node in doc.children:
        if isinstance(node, Paragraph) and node.children and isinstance(node.children[0], Text):
            marker = node.children[0].content.strip()
            if marker.startswith("::: columns"):
                in_columns = True
            elif marker == ":::":
                in_columns = False
        pictures = [] if in_columns else _pictures(node, base, split_area=split_area)
        if pictures and pictures[0].strips:
            flush()
            children.append(node)
            plans[id(node)] = [pictures]
        elif pictures:
            pending.extend(pictures)
        elif (theme == "academic" and len(pending) == 1 and pending[0].aspect >= 1.8
              and pending[0].width > width and _is_caption(node, pending[0].node.alt)):
            flush(node)
        else:
            flush()
            children.append(node)
    flush()
    return replace(doc, children=tuple(children)), plans


def _is_caption(node, alt):
    """Never float a wide diagram away from its manually written caption."""
    if not isinstance(node, Paragraph) or not node.children or not alt:
        return False
    first = node.children[0]
    if isinstance(first, Emphasis) and first.children:
        first = first.children[0]
    return isinstance(first, Text) and first.content.startswith((alt + ":", alt + "："))


def describe(plans):
    return [
        [{"path": urllib.parse.unquote(p.node.url), "widthPt": round(p.width, 2), "heightPt": round(p.height, 2),
          "spansColumns": p.caption is not None, **({"parts": p.strips.count} if p.strips else {})}
         for p in row]
        for rows in plans.values() for row in rows
    ]


def render_gallery(rows, generator, theme):
    first = rows[0][0]
    if first.strips:
        paths = materialize(first.strips, generator.base_dir)
        caption = generator.visit_Text(Text(content=first.node.alt))
        blocks = []
        for i, path in enumerate(paths, 1):
            part = replace(first.node, url=path, width=f"{first.width:.4f}pt")
            blocks.append("#block(breakable: false, width: 100%)[#align(center)["
                          + generator.visit_Image(part)
                          + f"\n#v(4pt)\n#text(size: 9pt)[{caption} ({i}/{len(paths)})]]]")
        return "\n\n".join(blocks)
    if first.caption is not None:
        image = generator.visit_Image(replace(first.node, width="100%"))
        caption = generator.visit(first.caption)
        return (f'#place(top + center, scope: "parent", float: true, clearance: 12pt)['
                f'#block(width: {first.width:.2f}pt)[{image}\n\n'
                f'#set align(left)\n#text(size: 8.5pt)[{caption}]]]')
    grouped = sum(map(len, rows)) > 1
    size = 12 if theme == "beamer" else (8 if theme == "academic" else 9)
    blocks = []
    index = 0
    for row in rows:
        cells = []
        tracks = []
        for p in row:
            index += 1
            width = f"{math.floor(p.width * 100000) / 100000:.5f}pt"
            tracks.append(width)
            image = generator.visit_Image(replace(p.node, width=width))
            if grouped and p.node.alt:
                caption = generator.visit_Text(Text(content=p.node.alt))
                image += f"\n#v(4pt)\n#text(size: {size}pt)[({index}) {caption}]"
            cells.append(f"[{image}]")
        grid = (f"#grid(columns: ({', '.join(tracks)},), column-gutter: {GAP}pt, "
                f"align: center, {', '.join(cells)})")
        blocks.append("#block(breakable: false, width: 100%)[#align(center)[" + grid + "]]")
    return "\n\n".join(blocks)
