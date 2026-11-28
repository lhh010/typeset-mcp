"""audit_document: typography findings read from the built PDF itself.

Calibration is deliberate: errors are objective defects (unembedded
font, missing text layer); advisories are geometry estimates (text near
page edges, orphan headings, blank pages). Estimates aggregate so one
noisy rule cannot flood the agent loop.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from pypdf import PdfReader

from .errors import TypesetError

MAX_PER_CODE = 6
FULLWIDTH_START = 0x2E80
ORPHAN_ZONE = 0.13
HEADING_FACTOR = 1.15
STANDARD_14 = {
    "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic",
    "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
    "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
    "Symbol", "ZapfDingbats",
}


@dataclass
class PdfFinding:
    code: str
    level: str
    page: int
    message: str
    hint: str


def _open(path: Path) -> PdfReader:
    if not path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist")
    try:
        return PdfReader(str(path))
    except Exception as error:
        raise TypesetError("NOT_A_PDF", f"{path} is not readable as PDF: {error}") from error


def _page_fonts(page) -> dict[str, dict]:
    fonts: dict[str, dict] = {}
    resources = page.get("/Resources")
    if resources is None:
        return fonts
    resources = resources.get_object()
    font_map = resources.get("/Font")
    if font_map is None:
        return fonts
    for _name, ref in font_map.get_object().items():
        font = ref.get_object()
        base = font.get("/BaseFont")
        descriptor = font.get("/FontDescriptor")
        if descriptor is None and "/DescendantFonts" in font:
            descendants = font["/DescendantFonts"].get_object()
            if descendants:
                descendant = descendants[0].get_object()
                base = descendant.get("/BaseFont", base)
                descriptor = descendant.get("/FontDescriptor")
        embedded = False
        if descriptor is not None:
            descriptor = descriptor.get_object()
            embedded = any(
                key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3")
            )
        name = str(base) if base is not None else str(_name)
        name = name.split("+")[-1].lstrip("/")
        fonts[name] = {
            "name": name,
            "embedded": bool(embedded),
            "subtype": str(font.get("/Subtype")),
        }
    return fonts


def _estimated_width(text: str, size: float) -> float:
    units = sum(1.0 if ord(char) >= FULLWIDTH_START else 0.55 for char in text)
    return size * units


def audit_pdf(path: Path) -> dict:
    """Audit a built PDF and return findings plus metrics."""
    reader = _open(path)
    findings: list[PdfFinding] = []

    body_sizes: Counter[float] = Counter()
    page_items: list[list[dict]] = []
    page_sizes: list[tuple[float, float]] = []
    fonts_by_name: dict[str, dict] = {}

    for page in reader.pages:
        items: list[dict] = []

        def visitor(text, cm, tm, font_dict, font_size):
            if not text or not text.strip():
                return
            items.append(
                {
                    "text": text.strip(),
                    "x": float(tm[4]),
                    "y": float(tm[5]),
                    "size": float(font_size or 0.0),
                }
            )

        try:
            page.extract_text(visitor_text=visitor)
        except Exception:
            pass
        for size in (item["size"] for item in items if item["size"] > 0):
            body_sizes[round(size, 1)] += 1
        page_items.append(items)
        page_sizes.append(
            (float(page.mediabox.width), float(page.mediabox.height))
        )
        fonts_by_name.update(_page_fonts(page))

    body_size = body_sizes.most_common(1)[0][0] if body_sizes else 0.0
    total_chars = sum(len(item["text"]) for items in page_items for item in items)

    for name, info in sorted(fonts_by_name.items()):
        if not info["embedded"] and name not in STANDARD_14:
            findings.append(
                PdfFinding(
                    "FONT_NOT_EMBEDDED",
                    "error",
                    0,
                    f"font '{name}' is not embedded",
                    "Embedded fonts keep the PDF portable; the theme or source must reference an available font.",
                )
            )

    if total_chars == 0:
        findings.append(
            PdfFinding(
                "NO_TEXT_LAYER",
                "error",
                0,
                "no extractable text in the PDF",
                "The document rendered as images only; rebuild with a text layer.",
            )
        )

    for number, items in enumerate(page_items, start=1):
        width, height = page_sizes[number - 1]
        if not items:
            findings.append(
                PdfFinding(
                    "BLANK_PAGE",
                    "advisory",
                    number,
                    "page has no text",
                    "Blank pages usually come from stray page breaks.",
                )
            )
            continue
        lowest = min(item["y"] for item in items)
        for item in items:
            edge = item["x"] + _estimated_width(item["text"], item["size"])
            if edge > width - 2 or item["x"] < -1:
                findings.append(
                    PdfFinding(
                        "TEXT_OVERFLOW_RISK",
                        "advisory",
                        number,
                        f"text may run past the page edge: '{item['text'][:28]}'",
                        "Shorten the line or wrap the block; the estimate uses glyph widths, not exact metrics.",
                    )
                )
            if (
                body_size
                and item["size"] >= body_size * HEADING_FACTOR
                and item["y"] == lowest
                and item["y"] < height * ORPHAN_ZONE
            ):
                findings.append(
                    PdfFinding(
                        "ORPHAN_HEADING",
                        "advisory",
                        number,
                        f"heading sits alone at the page bottom: '{item['text'][:28]}'",
                        "Move content above it or add a page break before the section.",
                    )
                )

    errors = [f for f in findings if f.level == "error"]
    counts: Counter[str] = Counter(f.code for f in findings)
    capped: list[PdfFinding] = []
    seen: Counter[str] = Counter()
    for finding in findings:
        seen[finding.code] += 1
        if seen[finding.code] <= MAX_PER_CODE:
            capped.append(finding)
    return {
        "ok": not errors,
        "errorCount": len(errors),
        "advisoryCount": len(findings) - len(errors),
        "counts": dict(counts),
        "findings": [asdict(f) for f in capped],
        "metrics": {
            "pages": len(reader.pages),
            "chars": total_chars,
            "bodySizePt": body_size,
            "fonts": sorted(fonts_by_name.values(), key=lambda f: f["name"]),
        },
    }


def inspect_pdf(path: Path) -> dict:
    """Bounded structural report of a built PDF."""
    reader = _open(path)
    fonts_by_name: dict[str, dict] = {}
    for page in reader.pages:
        fonts_by_name.update(_page_fonts(page))
    metadata = {
        str(key).lstrip("/"): str(value)
        for key, value in (dict(reader.metadata) if reader.metadata else {}).items()
    }
    page_chars = []
    sample = ""
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if number == 1:
            sample = text.strip().replace("\n", " ")[:160]
        if number <= 20:
            page_chars.append(len(text.strip()))
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "pages": len(reader.pages),
        "fonts": sorted(fonts_by_name.values(), key=lambda f: f["name"]),
        "metadata": metadata,
        "pageChars": page_chars,
        "sampleText": sample,
    }
