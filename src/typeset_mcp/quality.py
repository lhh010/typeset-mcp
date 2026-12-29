"""Explainable PDF checks shared with the pagination pass."""

from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium

from .imagecontent import MAX_PIXELS, analyse


class RasterInspector:
    """Use the same final PDF scale and decoding budget for audits and detail views."""

    def __init__(self):
        self.remaining = 120_000_000
        self.skipped = Counter()

    def ink_height(self, obj, height):
        try:
            width_px, height_px = obj.get_px_size()
            pixels = width_px * height_px
            if not pixels or pixels > MAX_PIXELS:
                self.skipped["size"] += 1
                return None
            if pixels > self.remaining:
                self.skipped["budget"] += 1
                return None
            matrix = obj.get_matrix()
            if abs(matrix.b) > .01 or abs(matrix.c) > .01:
                self.skipped["transform"] += 1
                return None
            self.remaining -= pixels
            # PIL can share the foreign PDFium buffer. Let its owner release it.
            bitmap = obj.get_bitmap()
            return analyse(bitmap.to_pil()).ink_height(height / height_px)
        except (pdfium.PdfiumError, OSError, ValueError, RuntimeError):
            self.skipped["decode"] += 1
            return None


def page_geometry(path: Path, *, check_images=False) -> list[dict]:
    """Measure text and raster bounds, ignoring text in running margin bands."""
    pages = []
    inspector = RasterInspector()
    with pdfium.PdfDocument(path) as doc:
        for number, page in enumerate(doc, 1):
            width, height = page.get_size()
            bottom = height
            rightmost = 0
            overflow = False
            images = 0
            image_bottom = height
            ink_heights = []
            if check_images:
                inspector.skipped.clear()
            try:
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_TEXT,
                                                    pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                    left, low, right, high = obj.get_bounds()
                    if right <= left or high <= low:
                        continue
                    if left < -2 or right > width + 2 or low < -2 or high > height + 2:
                        overflow = True
                    if obj.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
                        images += 1
                        image_bottom = min(image_bottom, low)
                        if check_images:
                            ink = inspector.ink_height(obj, high - low)
                            if ink is not None:
                                ink_heights.append(ink)
                    elif (low + high) / 2 < height * .07 or (low + high) / 2 > height * .93:
                        continue
                    else:
                        rightmost = max(rightmost, right)
                    bottom = min(low, bottom)
                depth = min(1, max(0, (height * .92 - bottom) / (height * .84)))
                contents = False
                if depth < .6:
                    text = page.get_textpage()
                    try:
                        lines = text.get_text_bounded().strip().splitlines()
                        contents = any(line.strip().lower() in ("目录", "contents", "table of contents")
                                       for line in lines[:2])
                    finally:
                        text.close()
                pages.append(dict(page=number, depth=round(depth, 3), overflow=overflow,
                                  images=images, landscape=width > height, rightmost=rightmost,
                                  contents=contents, inkHeightsPt=ink_heights,
                                  skippedImages=dict(inspector.skipped),
                                  imageAtFoot=images > 0 and image_bottom < height * .2
                                  and abs(image_bottom - bottom) < 3))
            finally:
                page.close()
    return pages


def sparse_pages(pages):
    # Covers, closing pages and slides can deliberately have little text.
    return [p["page"] for p in pages[1:-1] if not p["landscape"] and not p["contents"]
            and p["depth"] < .6]


def near_empty_pages(pages):
    """Body text ends in the first 15% of the usable height (about six lines)."""
    return [p["page"] for p in pages[1:] if not p["landscape"] and not p["contents"]
            and p["depth"] < .15]


def pagination_cost(pages):
    """Avoid trading one sheet for a nearly empty page between sections.

    A near-empty interior costs one sheet. At the same effective cost, keep
    the layout with fewer such interruptions. A short ending is normal, so
    it only breaks a tie and never forces an extra page.
    """
    near_empty = near_empty_pages(pages)
    tail = bool(pages and pages[-1]["page"] in near_empty)
    interior = len(near_empty) - int(tail)
    return (sum(p["overflow"] for p in pages), len(pages) + interior, interior,
            tail, len(sparse_pages(pages)),
            round(sum(max(0, .75 - p["depth"]) ** 2 for p in pages[1:-1] if not p["contents"]), 3))


def quality_score(pages, findings):
    """Deduct once per affected page per category, before findings are truncated."""
    penalties = []

    def deduct(reason, numbers, weight, limit):
        affected = sorted(set(numbers))
        if affected:
            penalties.append(dict(reason=reason, pages=affected[:12], count=len(affected),
                                  points=min(limit, len(affected) * weight)))

    def matches(code):
        return [f.page for f in findings if f.code == code]

    deduct("ERROR", (f.page for f in findings if f.level == "error"), 51, 60)
    deduct("PAGE_OVERFLOW", (p["page"] for p in pages if p["overflow"]), 12, 36)
    deduct("BLANK_PAGE", matches("BLANK_PAGE"), 10, 30)
    deduct("LOW_CONTRAST", matches("LOW_CONTRAST"), 4, 16)
    deduct("FOOTNOTE_TOO_SMALL", matches("FOOTNOTE_TOO_SMALL"), 4, 8)
    deduct("ORPHAN_HEADING", matches("ORPHAN_HEADING"), 5, 15)
    deduct("TABLE_BEYOND_TEXT_AREA", matches("TABLE_BEYOND_TEXT_AREA"), 4, 16)
    # An appended navigation sheet should not turn the original ending into
    # a short interior or incur a sparse-page deduction of its own.
    body = [p for p in pages if not p.get("indexSheet")]
    sparse = set(sparse_pages(body)) - set(matches("BLANK_PAGE"))
    deduct("SHORT_INTERIOR_PAGE", sparse, 3, 12)
    deduct("SHORT_TABLE_CONTINUATION", matches("SHORT_TABLE_CONTINUATION"), 4, 12)
    deduct("IMAGE_TEXT_SMALL", matches("IMAGE_TEXT_SMALL"), 2, 8)
    deduct("DETACHED_FIGURE_CAPTION", matches("DETACHED_FIGURE_CAPTION"), 4, 12)
    if len(body) >= 3 and body[-1]["page"] in near_empty_pages(body):
        last = body[-1]
        if not last.get("images") and last["page"] not in matches("BLANK_PAGE"):
            deduct("NEAR_EMPTY_ENDING", [last["page"]], 2, 2)
    return {
        "score": max(0, 100 - sum(p["points"] for p in penalties)),
        "outOf": 100,
        "deductions": penalties,
        "geometryChecked": bool(pages),
        "method": "layout-v2",
    }
