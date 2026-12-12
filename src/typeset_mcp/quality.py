"""Explainable PDF checks shared with the pagination pass."""

from pathlib import Path

import pypdfium2 as pdfium


def page_geometry(path: Path) -> list[dict]:
    """Measure text and raster bounds, ignoring text in running margin bands."""
    pages = []
    with pdfium.PdfDocument(path) as doc:
        for number, page in enumerate(doc, 1):
            width, height = page.get_size()
            bottom = height
            rightmost = 0
            overflow = False
            images = 0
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
                                  contents=contents))
            finally:
                page.close()
    return pages


def sparse_pages(pages):
    # Covers, closing pages and slides can deliberately have little text.
    return [p["page"] for p in pages[1:-1] if not p["landscape"] and not p["contents"]
            and p["depth"] < .6]


def pagination_cost(pages):
    """Prefer intact output, then fewer sheets, then fewer short pages."""
    return (sum(p["overflow"] for p in pages), len(pages), len(sparse_pages(pages)),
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
    sparse = set(sparse_pages(pages)) - set(matches("BLANK_PAGE"))
    deduct("SHORT_INTERIOR_PAGE", sparse, 3, 12)
    return {
        "score": max(0, 100 - sum(p["points"] for p in penalties)),
        "outOf": 100,
        "deductions": penalties,
        "geometryChecked": bool(pages),
        "method": "layout-v1",
    }
