"""render_pages: page-level PNG rendering for visual review (pypdfium2)."""

from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium

from .errors import TypesetError

MAX_PAGES = 24
DEFAULT_DPI = 110


def render_pages(
    path: Path,
    pages: list[int] | None = None,
    dpi: int = DEFAULT_DPI,
) -> dict:
    """Render selected pages of a PDF next to it as <stem>.pages/page-N.png."""
    if not path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist")
    if dpi < 24 or dpi > 400:
        raise TypesetError("INVALID_DPI", "dpi must be between 24 and 400")
    try:
        document = pdfium.PdfDocument(str(path))
    except Exception as error:
        raise TypesetError("NOT_A_PDF", f"{path} is not readable as PDF: {error}") from error
    total = len(document)
    if total == 0:
        document.close()
        raise TypesetError("NOT_A_PDF", f"{path} has no pages")
    if not pages:  # None or empty list: render every page
        requested = list(range(1, total + 1))
    else:
        requested = sorted(set(pages))
        invalid = [page for page in requested if not 1 <= page <= total]
        if invalid:
            document.close()
            raise TypesetError(
                "INVALID_PAGE",
                f"page numbers {invalid} are outside 1..{total}",
            )
    # Reserve the last slot for the final requested page, including for
    # sparse selections. The displaced page must be in the next batch.
    rendered = requested
    unrendered = []
    if len(requested) > MAX_PAGES:
        rendered = requested[:MAX_PAGES - 1] + requested[-1:]
        unrendered = requested[MAX_PAGES - 1:-1]
    output_dir = path.parent / (path.stem + ".pages")
    output_dir.mkdir(exist_ok=True)
    entries: list[dict] = []
    scale = dpi / 72.0
    for number in rendered:
        page = document[number - 1]
        try:
            image = page.render(scale=scale).to_pil()
        finally:
            page.close()
        target = output_dir / f"page-{number}.png"
        image.save(str(target))
        entries.append(
            {
                "page": number,
                "file": str(target),
                "width": image.width,
                "height": image.height,
                "bytes": target.stat().st_size,
            }
        )
    document.close()
    return {
        "pdf": str(path),
        "totalPages": total,
        "dpi": dpi,
        "pages": entries,
        "requested": len(requested),
        "omitted": len(unrendered),
        "unrenderedPages": unrendered,
    }
