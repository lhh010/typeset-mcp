"""Plan rows of unsized, standalone Markdown images before Typst conversion."""

from __future__ import annotations

import math
import re
import urllib.parse
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from md2typst.ast import Emphasis, HardBreak, Heading, Image, Paragraph, SoftBreak, Text

from .imageinfo import local_image_path, probe_image
from .imagecontent import MIN_INK_PT, inspect_image
from .figures import KEY
from .layout import PAGE_HEIGHT_PT, TEXT_WIDTH_PT, image_area
from .longimages import StripPlan, materialize, plan_strips

GAP = 12
# A trailing "![alt](a.png){#fig-x}" label, as it survives parsing: the same
# key rule the auto/pairs path uses, so both paths agree on what a label is.
_LABEL = re.compile(r"\s*\{#(" + KEY + r")\}\s*")
DEFAULT_LAYOUT = "adaptive"
MIN_FIT = .85


@dataclass(frozen=True)
class Picture:
    node: Image
    width: float
    height: float
    caption: Paragraph | None = None
    strips: StripPlan | None = None
    # None for ordinary screenshots, "" for an unlabelled panel.
    panel: str | None = None
    # Cross-reference label from "![alt](a.png){#fig-x}", set when the label
    # is peeled off a split figure so it can be emitted with the figure.
    label: str | None = None
    # Independently shrinking one of two matched screenshots changes its font size.
    min_fit: float = MIN_FIT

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
        path = local_image_path(base, child.url)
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


def _fit_rows(rows, width, height, *, extreme_height=None):
    """Share a scale without letting a panorama or 8K outlier shrink a section."""
    scales = []
    for row in rows:
        room = width - GAP * (len(row) - 1)
        room -= sum(p.width for p in row if _icon(p))
        scalable = [p for p in row if not _icon(p)]
        limit = extreme_height if extreme_height and any(_extreme(p) for p in row) else height
        scales.append(min(1, room / sum(p.width for p in scalable),
                          limit / max(p.height for p in scalable)) if scalable else 1)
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


def _height_budget(nodes, start, end, height):
    """Reserve 5% more space per adjoining paragraph, up to 10%."""
    neighbours = nodes[max(0, start - 1):start] + nodes[end:end + 1]
    def has_prose(n):
        if not isinstance(n, Paragraph):
            return False
        return any(not isinstance(c, (Image, SoftBreak, HardBreak)) and
                   not (isinstance(c, Text) and c.content.strip().startswith((":::", "{#")))
                   for c in n.children)

    prose = sum(map(has_prose, neighbours))
    return height * (.65 - .05 * prose)


def panel_height(rows):
    return sum(max(p.height for p in row) for row in rows) + GAP * (len(rows) - 1)


def _panel_rows(pictures, width, budget, label):
    """Fit a compact grid without reducing large diagrams to tiny thumbnails."""
    rows = list(_rows(pictures, width, budget, "pairs"))
    fitted = _fit_rows(rows, width, (budget - GAP * (len(rows) - 1)) / len(rows))
    if len(pictures) > 1 and any(
        p.width < min(120, original.width)
        for line, originals in zip(fitted, rows) for p, original in zip(line, originals)
    ):
        return None
    fitted[0][0] = replace(fitted[0][0], panel=label)
    return fitted


def _adaptive_panels(doc, base, width, height, split_area):
    """Recognise a shared label only at the end of anonymous illustrations."""
    nodes = doc.children
    children, plans, pending = [], {}, []
    singles = {}

    def flush(end, label=""):
        if not pending:
            return
        pictures = [p for _, group in pending for p in group]
        budget = _height_budget(nodes, end - len(pending), end, height)
        # Only a standalone diagram may borrow more vertical room. Never
        # enlarge beyond natural size, or rescale terminal crops independently.
        if len(pictures) == 1:
            pic = pictures[0]
            content = inspect_image(local_image_path(base, pic.node.url))
            if content.kind == "diagram" and content.ink_px:
                fit = min(1, width / pic.width, budget / pic.height)
                target = MIN_INK_PT / (content.ink_px * .75)
                if fit < target:
                    budget = max(budget, min(height * .78, pic.height * target))
                    rows = _panel_rows(pictures, width, budget, label)
                    rows[0][0] = replace(rows[0][0], min_fit=1)
                    block = Paragraph(children=(pic.node,))
                    children.append(block)
                    plans[id(block)] = rows
                    pending.clear()
                    return
        # A label supplies a caption, not a new scale. Defer a single
        # landscape crop to section fitting when the height cap cannot bind.
        if label and len(pictures) == 1:
            pic = pictures[0]
            if pic.aspect > 1 and min(pic.height, width / pic.aspect) <= budget:
                block = pending[0][0]
                children.append(block)
                singles[id(block)] = replace(pic, panel=label)
                pending.clear()
                return
        rows = None
        stacked = sum(min(p.height, width / p.aspect) for p in pictures)
        if len(pictures) <= 4 and (label or stacked > budget):
            rows = _panel_rows(pictures, width, budget, label)
        if not rows and label and len(pending) > 1:
            # A long run or a failed legibility check must not exempt its
            # final labelled figure from the single-figure height bound.
            last = pending.pop()
            flush(end - 1)
            pending.append(last)
            flush(end, label)
            return
        if rows:
            block = Paragraph(children=tuple(p.node for p in pictures))
            children.append(block)
            plans[id(block)] = rows
        else:
            children.extend(n for n, _ in pending)
        pending.clear()

    columns = False
    for i, node in enumerate(nodes):
        parts = node.children if isinstance(node, Paragraph) else ()
        if parts and isinstance(parts[0], Text):
            marker = parts[0].content.strip()
            if marker.startswith("::: columns"):
                columns = True
            elif marker == ":::":
                columns = False
        label = None
        if parts and isinstance(parts[-1], Text):
            label = re.fullmatch(r"\s*\{#(" + KEY + r")\}\s*", parts[-1].content)
        imgs = [c for c in parts if isinstance(c, Image)]
        group = []
        if imgs and not columns:
            content = replace(node, children=parts[:-1]) if label else node
            group = _pictures(content, base, raster_only=True)
        separate = any(c.alt for c in (imgs[:-1] if label else imgs))
        if (not group or any(_extreme(p) or _icon(p) for p in group)
                or (split_area and not label and any(p.aspect <= .5 for p in group))):
            flush(i)
            children.append(node)
        elif separate:
            # Descriptive alt text often belongs to a sequence of terminal
            # crops. Never reinterpret it as a common figure caption.
            flush(i)
            if len(group) == 1 and min(group[0].height, width / group[0].aspect) > height * .55:
                pending.append((node, group))
                flush(i + 1)
            else:
                children.append(node)
        else:
            pending.append((node, group))
            if label:
                flush(i + 1, label[1])
    flush(len(nodes))
    return replace(doc, children=tuple(children)), plans, singles


def _single_sections(doc, base, width, height, slide, split_area, adaptive=False):
    """Scale standalone raster images in place. Captions and prose stay put."""
    plans, singles = {}, {}
    if adaptive:
        doc, plans, singles = _adaptive_panels(doc, base, width, height, split_area)
    panel_keys = {id(pic.node): key for key, pic in singles.items()}
    sizes = {}
    section = []

    def flush():
        if section:
            # Reserve room for slide headings and gaps between stacked images.
            budget = height * (.65 if adaptive else .96)
            if slide and len(section) > 1:
                budget = (height - 18) / 2
            fitted = _fit_rows([[p] for p in section], width, budget,
                               extreme_height=height * .96 if adaptive else None)
            scales = [round(p.width / original.width, 8) for original, (p,) in zip(section, fitted)]
            counts = Counter(scale for original, scale in zip(section, scales)
                             if not _icon(original) and not _extreme(original))
            ordinary = []
            for original, (p,), scale in zip(section, fitted, scales):
                if p.panel is not None:
                    if counts[scale] > 1:
                        p = replace(p, min_fit=1)
                    plans[panel_keys[id(p.node)]] = [[p]]
                    continue
                ordinary.append([p])
                # Leave unconstrained images and full-width fits to the normal
                # renderer (including its responsive 100% width).
                if p.width + .005 < min(original.width, width, height * p.aspect):
                    sizes[id(p.node)] = replace(p.node, width=f"{p.width:.5f}pt")
            if ordinary:
                plans[id(ordinary[0][0].node)] = ordinary
        section.clear()

    in_columns = False
    for node in doc.children:
        if isinstance(node, Heading) or id(node) in plans:
            flush()
        elif id(node) in singles:
            section.append(singles[id(node)])
        elif isinstance(node, Paragraph):
            first = node.children[0] if node.children else None
            if isinstance(first, Text) and first.content.strip().startswith(":::"):
                flush()
                in_columns = first.content.strip().startswith("::: columns")
            elif not in_columns:
                # "![alt](a.png){#fig-x}" keeps its label as a trailing Text node:
                # md2typst folds only pure dimensions, and the label is claimed
                # later on the Typst text. Without this a labelled figure looks
                # like mixed content and loses adaptive sizing and splitting.
                # The auto/pairs path below already peels the label the same way.
                parts = node.children
                label = None
                labelled = False
                if len(parts) > 1 and isinstance(parts[-2], Image) and isinstance(parts[-1], Text):
                    found = _LABEL.fullmatch(parts[-1].content)
                    if found:
                        labelled, label = True, found.group(1)
                pictures = _pictures(replace(node, children=parts[:-1]) if labelled else node, base, raster_only=True, split_area=split_area)
                if labelled:
                    pictures = [replace(p, label=label) for p in pictures]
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
    if mode in ("single", "adaptive"):
        return _single_sections(doc, base, width, height, theme == "beamer", split_area,
                                mode == "adaptive" and theme not in ("beamer", "academic"))
    children = []
    plans = {}
    pending = []
    in_columns = False

    def flush(caption=None, label=None):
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
        if label is not None:
            # The label belongs to the whole run, so it rides on its first
            # image. Set it on the fitted rows: _rows and _fit_rows return new
            # pictures, so a label on `pending` would be dropped here.
            fitted[0][0] = replace(fitted[0][0], label=label)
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
        # "![common caption](last.png){#fig-x}" closes a run of anonymous images:
        # the label survives parsing as a trailing Text node, which would
        # otherwise make this paragraph look like mixed content and cut the
        # run short, leaving the caption on the last image alone.
        parts = node.children if isinstance(node, Paragraph) else ()
        closing = None
        if (not in_columns and len(parts) > 1 and isinstance(parts[-2], Image)
                and isinstance(parts[-1], Text)):
            found = _LABEL.fullmatch(parts[-1].content)
            if found:
                closing = found.group(1)
                node = replace(node, children=parts[:-1])
        pictures = [] if in_columns else _pictures(node, base, split_area=split_area)
        if pictures and pictures[0].strips:
            flush()
            children.append(node)
            plans[id(node)] = [pictures]
        elif pictures and closing is not None:
            # The labelled image closes a run and names the whole figure,
            # whether other images precede it or it stands alone. Without
            # this the label would be dropped and {{@label}} would dangle.
            pending.extend(pictures)
            flush(label=closing)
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


def _render_panel(rows, grids, generator, theme):
    """Keep the grid and its single caption together, even at a page boundary."""
    label = rows[0][0].panel
    caption = generator.visit_Text(Text(content=rows[-1][-1].node.alt)) if label else ""
    stack = f"#stack(dir: ttb, spacing: {GAP}pt, " + ", ".join(
        f"[#align(center)[{grid}]]" for grid in grids) + ")"
    fixed = rows[0][0].min_fit == 1
    content = stack if fixed else f"#scale(x: ratio, y: ratio, reflow: true)[{stack}]"
    if label:
        noun = "图" if generator.lang == "zh" else "Figure"
        cap = f", caption: [{caption}]" if caption else ""
        block = f"#figure([{content}], kind: image, supplement: [{noun}]{cap}) <{label}>"
    else:
        block = f"#align(center)[#block(breakable: false)[{content}]]"
    if fixed:
        return block
    # Pin here() to a zero-height block. Otherwise it follows a figure that
    # just moved to the next page and incorrectly sees a whole page of space.
    margin = (PAGE_HEIGHT_PT - image_area(theme)[1]) / 2
    reserve = 36 if caption else 16
    return (f"#context {{\n"
            f"  let fit = if page.height == auto {{ 1 }} else {{\n"
            f"    (page.height - here().position().y - {margin + reserve:.2f}pt) / {panel_height(rows):.3f}pt\n"
            f"  }}\n"
            f"  let ratio = if {rows[0][0].min_fit} <= fit and fit < 1 {{ fit * 100% }} else {{ 100% }}\n"
            f"  [#block(height: 0pt, below: 0pt)[]{block}]\n}}")


def render_gallery(rows, generator, theme):
    first = rows[0][0]
    if first.strips:
        paths = materialize(first.strips, generator.base_dir)
        caption = generator.visit_Text(Text(content=first.node.alt))
        # A split capture is one figure: the first piece carries the number
        # and the label, later pieces are marked as continuations. Otherwise
        # "{{@label}}" in the text would point at nothing.
        lang = getattr(generator, "lang", "zh") or "zh"
        noun = "Figure" if lang == "en" else "图"
        continuation = "cont." if lang == "en" else "续"
        label = f" <{first.label}>" if first.label else ""
        blocks = []
        for i, path in enumerate(paths, 1):
            part = replace(first.node, url=path, width=f"{first.width:.4f}pt")
            head = ("#figure(" + generator.visit_Image(part).lstrip("#")
                    + f", caption: [{caption} ({i}/{len(paths)})], supplement: [{noun}])" + label) if i == 1 else (
                    "#block(breakable: false, width: 100%)[#align(center)[" + generator.visit_Image(part)
                    + f"\n#v(4pt)\n#text(size: 9pt)[{continuation} ({i}/{len(paths)})]]]")
            blocks.append(head)
        return "\n\n".join(blocks)
    if first.caption is not None:
        image = generator.visit_Image(replace(first.node, width="100%"))
        caption = generator.visit(first.caption)
        return (f'#place(top + center, scope: "parent", float: true, clearance: 12pt)['
                f'#block(width: {first.width:.2f}pt)[{image}\n\n'
                f'#set align(left)\n#text(size: 8.5pt)[{caption}]]]')
    panel = first.panel is not None
    grouped = not panel and sum(map(len, rows)) > 1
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
            # Under a shared label the closing alt text is the figure caption.
            if grouped and p.node.alt and first.label is None:
                caption = generator.visit_Text(Text(content=p.node.alt))
                image += f"\n#v(4pt)\n#text(size: {size}pt)[({index}) {caption}]"
            cells.append(f"[{image}]")
        grid = (f"#grid(columns: ({', '.join(tracks)},), column-gutter: {GAP}pt, "
                f"align: center, {', '.join(cells)})")
        blocks.append(grid if panel else "#block(breakable: false, width: 100%)[#align(center)[" + grid + "]]")
    if panel:
        return _render_panel(rows, blocks, generator, theme)
    # A run closed by "![common caption](last.png){#fig-x}" is one figure. The
    # grids go inside its content block, where calls keep their "#", so the
    # last image's alt text is the shared caption and not a note on that image.
    if first.label is not None:
        last = [p for row in rows for p in row][-1]
        lang = getattr(generator, "lang", "zh") or "zh"
        noun = "Figure" if lang == "en" else "图"
        content = "\n\n".join(blocks)
        return (f"#figure([{content}], caption: [{generator.visit_Text(Text(content=last.node.alt))}], "
                f"supplement: [{noun}]) <{first.label}>")
    return "\n\n".join(blocks)
