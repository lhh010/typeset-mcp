"""Read-only, source-order pagination. No Typst compilation or asset writes."""

from __future__ import annotations

import math
import re
import urllib.parse
from collections import defaultdict, deque
from dataclasses import dataclass

from md2typst import ast

from .covers import choose_layout
from .gallery import DEFAULT_LAYOUT, panel_height
from .layout import TABLE_KEEP_FRACTION, TABLE_ROW_LIMIT_PT, TABLE_TAIL_PT, TEXT_WIDTH_PT, image_area
from .mdconvert import page_breaks


@dataclass
class _Flow:
    height: float
    columns: int
    slot: int = 0
    used: float = 0
    total: float = 0

    def advance(self, *, page=False):
        if self.used:
            self.slot += self.columns - self.slot % self.columns if page else 1
            self.used = 0

    def skip_pages(self, count):
        """Reserve whole pages, as a block that filled them would.

        `advance` does nothing when nothing has been placed yet, which is right
        for a page break in the text but wrong for a container that occupies
        pages of its own from the start.
        """
        if count:
            self.slot += count
            self.used = 0

    def put(self, height, *, gap=0, keep=0, repeat=0):
        """Keep a box intact. On continuation reserve space for a repeated header."""
        if self.used and self.used + gap + min(self.height, height + keep) > self.height:
            self.advance()
            self.used = repeat
        step = height + (gap if self.used and not repeat else 0)
        self.used += step
        # `used` restarts at every page break, so it cannot say how tall a run of
        # blocks was. `total` can, which is what a columns container needs: the
        # height of one column, whatever pages it spans.
        self.total += step
        if self.used > self.height:
            # A block taller than a column must flow. An exact fit stays put.
            extra = math.ceil(self.used / self.height) - 1
            self.slot += extra
            self.used -= self.height * extra

    def lines(self, count, step):
        """Ordinary text can fill the remaining lines of the current column."""
        while count:
            room = int((self.height - self.used) / step)
            if room < 1:
                self.advance()
                room = int(self.height / step)
            take = min(count, room)
            self.used += take * step
            self.total += take * step
            count -= take


def _inline(node):
    if isinstance(node, (ast.SoftBreak, ast.HardBreak)):
        return "\n"
    if isinstance(node, ast.Image):
        return ""
    if isinstance(node, ast.Code):
        return node.content
    return getattr(node, "content", "") or "".join(_inline(c) for c in getattr(node, "children", ()))


def _width(text, size, latin=1.0):
    # Approximate advances for proportional text. Monospaced listings are
    # measured separately. In particular, a space is much narrower than 'M'.
    units = wide = 0
    for c in text:
        if ord(c) >= 0x2E80:
            wide += 1
        elif c in " iltjrf.,:;!'|()[]":
            units += .28
        elif c in "MWmw@%":
            units += .78
        elif c.isupper():
            units += .65
        else:
            units += .49
    return (units * latin + wide) * size


def _lines(text, width, size, latin=1.0):
    return sum(max(1, math.ceil(_width(part, size, latin) / width)) for part in text.split("\n"))


@dataclass
class _Columns:
    """The blocks between `::: columns` and `:::`.

    The fences are plain paragraphs to the parser, so the estimator reads them
    as text and stacks both columns one under the other. The typesetter puts
    them side by side and the container is only as tall as the taller one.
    `left` and `right` hold the two sides; with a `column-break` the split is
    fixed and the height is the larger side, without one the text flows and it
    is half the total.
    """

    left: list
    right: list
    flowing: bool


def _is_fence(node, name) -> bool:
    text = _inline(node).strip()
    if not text.startswith(":::") or isinstance(node, (ast.Table, ast.CodeBlock)):
        return False
    return text.strip(":").strip() == name


def _group_columns(nodes, width, in_list):
    """Fold the nodes of each columns container into one _Columns."""
    out = []
    i = 0
    while i < len(nodes):
        node = nodes[i]
        if isinstance(node, ast.Paragraph) and _is_fence(node, "columns"):
            left, right = [], []
            current = left
            i += 1
            while i < len(nodes):
                inner = nodes[i]
                if isinstance(inner, ast.Paragraph) and _is_fence(inner, "column-break"):
                    current = right
                elif isinstance(inner, ast.Paragraph) and _is_fence(inner, ""):
                    i += 1
                    break
                else:
                    current.append(inner)
                i += 1
            out.append(_Columns(list(_blocks(left, width, in_list)),
                                list(_blocks(right, width, in_list)), not right))
            continue
        out.append(node)
        i += 1
    return out


def _blocks(children, width, in_list=False):
    """Keep tables, figures and fenced code inside list items and quotes."""
    for node in _group_columns(children, width, in_list):
        if isinstance(node, _Columns):
            yield node, width, in_list
        elif isinstance(node, ast.List):
            for item in node.items:
                yield from _blocks(item.children, max(36, width - 18), in_list)
        elif isinstance(node, ast.BlockQuote):
            yield from _blocks(node.children, max(36, width - 24), in_list)
        else:
            yield node, width, in_list


def _images(node):
    if isinstance(node, ast.Image):
        yield node
    elif isinstance(node, ast.Table):
        for row in (node.header, *node.rows):
            for cell in row:
                yield from _images(cell)
    else:
        for child in getattr(node, "children", getattr(node, "items", ())):
            yield from _images(child)


def _length(value, extent, em):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(%|pt|mm|cm|in|em)", value or "")
    if match:
        return float(match[1]) * {"%": extent / 100, "pt": 1, "mm": 72 / 25.4,
                                  "cm": 72 / 2.54, "in": 72, "em": em}[match[2]]


def _image_size(node, record, width, height, size):
    """Resolve author sizes and percentage widths against the enclosing cell."""
    if not record.get("widthPx") or not record.get("heightPx"):
        return width, min(height, 180)
    aspect = record["widthPx"] / record["heightPx"]
    w = _length(node.width, width, size)
    h = _length(node.height, height, size)
    if w and h:
        return min(w, width, height * aspect), min(h, height, width / aspect)
    fitted = w or (h * aspect if h else .75 * record["widthPx"])
    fitted = min(fitted, width, height * aspect)
    return fitted, fitted / aspect


def _tracks(natural, available):
    """Freeze short columns at their natural widths, share what remains."""
    result = natural.copy()
    for i, col in enumerate(sorted(range(len(natural)), key=natural.__getitem__)):
        result[col] = min(natural[col], available / (len(natural) - i))
        available -= result[col]
    return result


def _table(node, records, width, height, styled, theme, info):
    if theme == "academic":
        size, pad_x, pad_y = 8, 8, 6
    elif theme == "beamer":
        size, pad_x, pad_y = 18, 18, 14
    else:
        size, pad_x, pad_y = (10, 18, 13) if styled else (10.5, 10, 9)
    rows = (node.header, *node.rows)
    natural = [0.] * len(node.header)
    for row in rows:
        for i, cell in enumerate(row[:len(natural)]):
            natural[i] = max(natural[i], _width(_inline(cell), size))
            for img in _images(cell):
                w, _ = _image_size(img, records.get(id(img), {}), width, height, size)
                natural[i] = max(natural[i], w)
    widths = _tracks(natural, max(len(natural), width - len(natural) * pad_x))
    heights = []
    for row in rows:
        tallest = .72 * size
        for cell, col in zip(row, widths):
            text = _inline(cell).strip()
            lines = _lines(text, max(1, col), size)
            box = (lines - .42) * 1.3 * size if text else 0
            for img in _images(cell):
                record = records.get(id(img), {})
                w, h = _image_size(img, record, max(1, col), height, size)
                record.update(fitWidthPt=round(w, 2), fitHeightPt=round(h, 2))
                box += h
            tallest = max(tallest, box)
        heights.append(tallest + pad_y)
    estimated = sum(natural) + len(natural) * pad_x
    info.update(columns=len(natural), rows=len(rows), estHeightPt=round(sum(heights), 1),
                estWidthPt=round(estimated, 1), fits=estimated <= width)
    return heights


def _diagram(code, height):
    # A vertical flowchart occupies one rank per labelled step, not one
    # line of source per style directive. Cycles need no extra ranks.
    nodes = re.findall(r"\w+\s*\[([^\]\n]+)\]", code)
    if nodes and re.search(r"(?:graph|flowchart)\s+(?:TB|TD|BT)\b", code):
        return min(height, 65 * len(nodes) + 15 * code.count("<br") - 25)
    return min(height, 180)


# Line pitch and block gap, as multiples of the body size, taken from what the
# preamble asks Typst for and then checked against sixteen real documents.
#
# The font supplies about 0.756em of line and the classic style adds 0.8em of
# leading, so a line is 1.556em; measured through the real pipeline it is 16.34pt
# at 10.5pt. Between two blocks the built PDF shows 27pt, which leaves a gap of
# 10.7pt, about one em.
#
# The old 1.62 and 1.2 charged 29.6pt for a one-line block against a real 27, and
# the difference accumulated: on a real command index of 819 single-line blocks
# the estimate was 113 pages against 107 built. On sixteen real documents these
# values bring the total error from sixteen pages long to two, with no document
# more than two pages out.
LINE_PITCH = {"paper": 1.22, "styled": 1.48, "classic": 1.556}
PAR_GAP = {"paper": .5, "styled": .68, "classic": 1.0}
# Line pitch inside a code block, as a multiple of the code size. Measured like
# the others: at 1.55 a document of thirty twelve-line blocks came out two pages
# long, and at 1.30 and 1.40 the long blocks matched the built page count. 1.40
# is the top of that range, which keeps a document of few long blocks from
# swinging a page the other way. Short blocks are governed by their padding, not
# this pitch, and are left as they are.
CODE_LINE_PITCH = 1.40


def estimate_pages(doc, settings, geo, plans, images, table_lines):
    """Walk the same gallery groups as the renderer and place blocks in order."""
    theme = geo["theme"]
    paper = theme == "academic"
    styled = paper or settings.get("style", "classic") != "classic"
    size = geo["bodySizePt"]
    width, height = image_area(theme)
    flow = _Flow(height, 2 if paper else 1)
    gap = size * PAR_GAP["paper" if paper else "styled" if styled else "classic"]
    leading = size * LINE_PITCH["paper" if paper else "styled" if styled else "classic"]
    by_path = defaultdict(deque)
    for record in images:
        by_path[urllib.parse.unquote(record["path"])].append(record)
    records = {}
    for img in _images(doc):
        queue = by_path[urllib.parse.unquote(img.url)]
        if queue:
            records[id(img)] = queue.popleft()
    single = settings.get("imageLayout", DEFAULT_LAYOUT) in ("single", "adaptive")
    pictures = {id(p.node): p for group in plans.values() for row in group for p in row}
    for key, p in pictures.items():
        record = records.get(key, {})
        record.update(fitWidthPt=round(p.width, 2), fitHeightPt=round(p.height, 2))
        if record.get("widthPx"):
            # Do not derive a shared scale from already rounded display widths.
            record["pointsPerPixel"] = p.width / record["widthPx"]
        if p.strips:
            record["parts"] = p.strips.count

    children = list(doc.children)
    title = settings.get("title") if isinstance(settings.get("title"), str) else ""
    if children and isinstance(children[0], ast.Heading) and children[0].level == 1:
        title = title or _inline(children[0])
        if theme in ("report", "academic", "beamer") and title == _inline(children[0]):
            children.pop(0)
    levels = [n.level for n in children if isinstance(n, ast.Heading)]
    promote = min(levels, default=1) - 1
    front = 0
    if theme == "report" and title:
        if choose_layout(settings) == "minimal":
            flow.put(42)
        else:
            front = 1
            if settings.get("outline", True):
                toc = sum((26 if level == promote + 1 else 18) if styled else leading
                          for level in levels if level <= promote + 2)
                front += math.ceil((40 + toc) / height)
    elif paper and title:
        header = 24 + _lines(title, TEXT_WIDTH_PT, 18) * 22
        for key in ("author", "subtitle", "affiliation", "date", "authorNotes", "abstract", "keywords"):
            if settings.get(key):
                header += 5 + _lines(str(settings[key]), TEXT_WIDTH_PT, 10) * 12
        flow.put(2 * header)
    elif theme == "homework" and title:
        flow.put(48)
    elif title and not levels and theme == "minimal":
        flow.put(30)

    # Average Latin advances are about .40em in the classic Times stack
    # and .48em in the styled CJK families, against .416em in _width.
    latin = 1.15 if styled else .96

    def prose(text, room, flow, block_gap):
        if text.strip():
            # Narrow columns lose space at line ends when a word moves
            # intact to the next line. Allow approximately one em.
            if paper and re.search(r"[a-zA-Z] [a-zA-Z]", text):
                room -= min(size, room * .04)
            lines = _lines(text.strip(), room, size, latin)
            flow.put(.72 * size, gap=block_gap, keep=leading if lines > 1 else 0)
            flow.lines(lines - 1, leading)

    breaks = page_breaks(doc)
    pending = False
    manual = 0
    slides = 0
    tables = []
    def place(node, room, flow, *, counted=True):
        """Put one block into the given flow and return its height there.

        Only outer blocks advance slides and manual page breaks. Each table
        consumes one source line, including those inside a columns container.
        """
        nonlocal pending, slides, manual
        if id(node) in breaks:
            pending = bool(flow.used or slides) if counted else False
            return 0.0
        if counted and pending:
            manual += 1
            flow.advance(page=True)
        if isinstance(node, ast.Table):
            info = {"line": next(table_lines, None)}
            rows = _table(node, records, room, height, styled, theme, info)
            tables.append(info)
        if theme == "beamer":
            if counted and (not slides or pending or (isinstance(node, ast.Heading) and node.level <= 2)):
                slides += 1
            pending = False
            if isinstance(node, _Columns):
                for inner, _, _ in node.left + node.right:
                    place(inner, max(36, (room - 1.5 * size) / 2), flow, counted=False)
            elif not isinstance(node, ast.Table):
                # Slide pagination uses headings, but label readability still
                # depends on author-specified image sizes and column widths.
                for img in _images(node):
                    if id(img) not in pictures and id(img) in records:
                        record = records[id(img)]
                        w, h = _image_size(img, record, room, height, size)
                        record.update(fitWidthPt=round(w, 2), fitHeightPt=round(h, 2))
            return 0.0
        pending = False
        before = flow.total
        if isinstance(node, _Columns):
            # Both kinds are measured the same way: the blocks of each side are
            # placed into a flow of their own, at half the width. A side is
            # narrower than the page, so its text wraps more; that is real and
            # is not divided back out.
            side_room = max(36, (room - 1.5 * size) / 2)

            def side(blocks, capacity):
                probe = _Flow(capacity, 1)
                for inner, _r, _in_list in blocks:
                    place(inner, side_room, probe, counted=False)
                return probe.slot, probe.used

            if not node.flowing:
                # With a column-break the split is fixed and the two sides are
                # side by side: the container is as tall as the taller side.
                left, right = side(node.left, flow.height), side(node.right, flow.height)
                pages, used = max(left, right)
            else:
                # Without one the text flows from the left column into the
                # right and on to the next page. The probe is given a double
                # capacity so that its page count is the container's, and what
                # is left on the last page fills its left column first, then
                # the right, so it covers half as much of the page as it is tall.
                pages, used = side(node.left, 2 * flow.height)
                used /= 2
            flow.skip_pages(pages)
            flow.put(used, gap=gap if not pages else 0)
            return flow.total - before
        group = plans.get(id(node))
        if group and group[0][0].panel is not None:
            min_fit = group[0][0].min_fit
            for row in group:
                for pic in row:
                    if id(pic.node) in records:
                        records[id(pic.node)]["pageFitMinScale"] = min_fit
            caption = group[-1][-1].node.alt if group[0][0].panel else ""
            label = _lines(caption, room, 9) * 12 + 6 if caption else 0
            h = panel_height(group)
            remaining = height - flow.used - (36 if caption else 16)
            if min_fit * h <= remaining < h:
                h = remaining
            flow.put(h + label, gap=gap)
            return flow.total - before
        if group:
            captions = sum(map(len, group)) > 1
            for row in group:
                p = row[0]
                if p.strips:
                    for _ in range(p.strips.count):
                        flow.put(p.height / p.strips.count + 17, gap=gap)
                elif p.caption:
                    caption = _lines(_inline(p.caption), p.width, 8.5) * 11
                    flow.put(2 * (p.height + caption + 12))
                else:
                    # A grid caption includes its index, a 4pt spacer and
                    # paragraph spacing below the image baseline.
                    label = max((_lines("(1) " + pic.node.alt, pic.width, 9) * 12 + 10
                                 for pic in row if captions and pic.node.alt), default=0)
                    flow.put(max(pic.height for pic in row) + label, gap=gap)
        elif isinstance(node, ast.Heading):
            level = max(1, min(3, node.level - promote)) - 1
            font = ((13, 11, 10.5) if paper else (22, 15, 11.5) if styled else (15, 13, 11))[level]
            above = (10 if paper else (22, 17, 13)[level] if styled else 14)
            flow.put(font * _lines(_inline(node), room, font), gap=above, keep=2 * leading)
        elif isinstance(node, ast.Table):
            total = sum(rows)
            tail = total + flow.used + (gap if flow.used else 0) - flow.height
            protect_tail = (styled and not paper and total <= height * TABLE_KEEP_FRACTION
                            and total <= len(rows) * TABLE_ROW_LIMIT_PT
                            and 0 < tail <= TABLE_TAIL_PT)
            info["keepTogether"] = styled and (total <= 180 or protect_tail)
            if info["keepTogether"]:
                flow.put(total, gap=gap)
            else:
                flow.put(rows[0], gap=gap, keep=rows[1] if len(rows) > 1 else 0)
                for row in rows[1:]:
                    flow.put(row, repeat=rows[0])
        elif isinstance(node, ast.MermaidBlock):
            flow.put(_diagram(node.code, height), gap=gap)
        elif isinstance(node, ast.CodeBlock):
            count = len(node.code.splitlines())
            step = geo["codeSizePt"] * CODE_LINE_PITCH
            if count > 12:
                flow.put(12, gap=gap)
                flow.lines(count, step)
            else:
                flow.put(count * step + 12, gap=gap)
        elif isinstance(node, ast.MathBlock):
            flow.put(28, gap=gap)
        else:
            prose(_inline(node), room, flow, gap)
            for img in _images(node):
                record = records.get(id(img), {})
                if single and id(img) in pictures:
                    h = pictures[id(img)].height
                else:
                    w, h = _image_size(img, record, room, height, size)
                    record.update(fitWidthPt=round(w, 2), fitHeightPt=round(h, 2))
                flow.put(h, gap=gap)
        return flow.total - before

    for node, room, _in_list in _blocks(children, width):
        place(node, room, flow)
    if theme == "beamer":
        return max(1, int(bool(title)) + slides), manual, tables
    return front + flow.slot // flow.columns + 1, manual, tables
