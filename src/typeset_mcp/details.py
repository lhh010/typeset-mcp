"""Optional, independently publishable enlargements of small raster labels."""

from math import ceil, isfinite, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from .engine import compile_pdf
from .errors import TypesetError
from .imagecontent import MAX_PIXELS, MIN_INK_PT
from .publish import _fingerprint
from .quality import RasterInspector

MAX_VIEWS = 24
MAX_EDGE_PT = 1500
TARGET_INK_PT = 8


def _sheet(view, lang):
    number = view["page"]
    origin = view["sourcePage"]
    label = f"图解  {number:02}" if lang == "zh" else f"DETAIL  {number:02}"
    source = f"原文第 {origin} 页" if lang == "zh" else f"Source page {origin}"
    width = view["widthPt"]
    # All interpolated values are numbers or controlled labels. No extracted
    # PDF text, filenames, or user-supplied Typst go into the generated file.
    return f"""
#set page(width: {max(330, width) + 80}pt, height: auto, margin: 40pt)
#text(size: 18pt, weight: "bold", fill: rgb("#106961"))[{label}]
#h(1fr) {source} #h(14pt) #text(fill: rgb("#106961"))[{view['scale']:.2f}×]
#v(4pt)
#line(length: 100%, stroke: 0.9pt + rgb("#91b9b4"))
#v(12pt)
#align(center)[#image("{number}.png", width: {width}pt)]
"""


def _crop(page, obj, ink, view, folder):
    left, low, right, high = obj.get_bounds()
    x0, y0, x1, y1 = page.get_bbox()
    width, height = right - left, high - low
    if (left < x0 or low < y0 or right > x1 or high > y1
            or not all(map(isfinite, (width, height))) or min(width, height) < 1):
        return "bounds"
    zoom = min(TARGET_INK_PT / max(.01, ink), MAX_EDGE_PT / max(width, height))
    if zoom <= 1:
        return "pageSize"
    # Render only the visible region with its overlays. Exporting the embedded
    # object directly could disclose cropped or covered content.
    w, h = obj.get_px_size()
    scale = min(w / width, h / height, sqrt(MAX_PIXELS / (width * height)),
                6400 / max(width, height))
    if min(width, height) * scale < 2 or scale * max(x1 - x0, y1 - y0) > 1_000_000:
        return "bounds"
    # PDFium rounds the full page and all four crop distances up separately.
    # Snap the origin once and preserve the requested pixel width and height.
    def margins(offset, extent, total):
        pixels = ceil(total * scale)
        start = round(offset * pixels / total)
        end = max(0, pixels - start - round(extent * scale))
        return max(0, start - .5) / scale, max(0, end - .5) / scale

    l, r = margins(left - x0, width, x1 - x0)
    b, t = margins(low - y0, height, y1 - y0)
    crop = (l, b, r, t)
    # Subpixel offsets otherwise blur even 1:1 screenshots. Keep filtering
    # when the long-edge limit requires downsampling.
    bitmap = page.render(scale=scale, crop=crop, draw_annots=True,
                         no_smoothimage=scale * width >= w - 1 and scale * height >= h - 1)
    try:
        bitmap.to_pil().save(folder / f"{view['page']}.png")
    finally:
        bitmap.close()
    view.update(widthPt=round(width * zoom, 2), scale=round(zoom, 3),
                sourceInkHeightPt=ink, estimatedInkHeightPt=round(ink * zoom, 2))
    return None


def _collect(doc, pages, folder, start_image):
    requested = sorted(set(pages)) if pages else range(1, len(doc) + 1)
    if any(n < 1 or n > len(doc) for n in requested):
        raise TypesetError("INVALID_PAGE", f"Page numbers must be within 1..{len(doc)}")
    inspector = RasterInspector()
    views = []
    def receipt(next_batch=None):
        return dict(views=views, pages=len(views), skipped=dict(inspector.skipped),
                    nextBatch=next_batch, output=None)

    for pos, number in enumerate(requested):
        page = doc[number - 1]
        try:
            for index, obj in enumerate(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]), 1):
                if pos == 0 and index < start_image:
                    continue
                if page.get_rotation() or obj.level:
                    inspector.skipped["transform"] += 1
                    continue
                if len(views) >= MAX_VIEWS:
                    return receipt(dict(pages=list(requested[pos:]), start_image=index))
                _, low, _, high = obj.get_bounds()
                ink = inspector.ink_height(obj, high - low)
                if inspector.skipped["budget"]:
                    return receipt(dict(pages=list(requested[pos:]), start_image=index))
                if ink is None or ink >= MIN_INK_PT:
                    continue
                view = dict(page=len(views) + 1, sourcePage=number, imageIndex=index)
                reason = _crop(page, obj, ink, view, folder)
                if reason:
                    inspector.skipped[reason] += 1
                else:
                    views.append(view)
        finally:
            page.close()
    return receipt()


def create_detail_views(path: Path, pages: list[int] | None = None, lang: str = "zh",
                        start_image: int = 1) -> dict:
    if not path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist")
    if lang not in ("zh", "en"):
        raise TypesetError("INVALID_LANGUAGE", "lang must be zh or en")
    if start_image < 1:
        raise TypesetError("INVALID_IMAGE", "start_image must be at least 1")
    with TemporaryDirectory(dir=path.parent) as name:
        folder = Path(name)
        try:
            with pdfium.PdfDocument(path) as doc:
                result = _collect(doc, pages, folder, start_image)
        except (pdfium.PdfiumError, ValueError, OSError) as exc:
            raise TypesetError("DETAIL_VIEW_FAILED", f"Cannot render PDF detail views: {exc}") from exc
        if not result["views"]:
            return result
        source = folder / "details.typ"
        source.write_text(
            '#set text(font: ("Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC", '
            '"DejaVu Sans"), size: 14pt, fill: rgb("#193a53"))\n'
            + "".join(_sheet(view, lang) for view in result["views"]), encoding="utf-8")
        draft = folder / "details.pdf"
        compile_pdf(source, draft)
        # A unique name keeps subsequent page batches independent and avoids
        # overwriting an existing sibling or publishing a stale empty result.
        output = path.with_name(f"{path.stem}.details-{folder.name}.build.pdf")
        draft.rename(output)
        result.update(output=str(output), fingerprint=_fingerprint(output), bytes=output.stat().st_size)
        return result
