"""audit_document: typography findings read from the built PDF itself.

Text positions and colors come from a content-stream walk (cm/Tm matrices,
rg/g/k/scn fill operators, filled background rectangles), so findings
describe what the renderer actually produced.

Calibration is deliberate: errors are objective defects (unembedded font,
missing text layer); advisories are geometry and contrast risks, aggregated
per code so one noisy rule cannot flood the agent loop.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from pypdf import PdfReader

from .errors import TypesetError
from .layout import CJK_EM, LATIN_EM, MARGIN_X_PT

MAX_PER_CODE = 6
ORPHAN_ZONE = 0.13  # bottom fraction of the page where a lone heading is risky
HEADING_FACTOR = 1.15
BACKGROUND_AREA_FRACTION = 0.55
CONTRAST_BODY = 4.5  # WCAG AA for normal text
CONTRAST_LARGE = 3.0  # WCAG AA for large text (>= 18pt)
LARGE_TEXT_PT = 18.0
MIN_RUN_CHARS = 4  # shorter runs are often decorations or labels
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


def _color(operands, operator: str) -> tuple[float, float, float] | None:
    try:
        values = [float(value) for value in operands]
    except (TypeError, ValueError):
        return None  # pattern or named color: unknown
    if operator in ("g", "sc", "scn") and len(values) == 1:
        gray = values[0]
        return (gray, gray, gray)
    if operator in ("rg", "sc", "scn") and len(values) == 3:
        return (values[0], values[1], values[2])
    if operator in ("k", "sc", "scn") and len(values) == 4:
        cyan, magenta, yellow, black = values[:4]
        return (
            (1 - cyan) * (1 - black),
            (1 - magenta) * (1 - black),
            (1 - yellow) * (1 - black),
        )
    return None


def _apply(matrix, x: float, y: float) -> tuple[float, float]:
    return (
        matrix[4] + matrix[0] * x + matrix[2] * y,
        matrix[5] + matrix[1] * x + matrix[3] * y,
    )


def _luminance(rgb) -> float:
    def channel(value: float) -> float:
        value = min(max(value, 0.0), 1.0)
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first, second) -> float:
    first_l, second_l = _luminance(first), _luminance(second)
    lighter, darker = max(first_l, second_l), min(first_l, second_l)
    return (lighter + 0.05) / (darker + 0.05)


def _estimated_width(text: str, size: float) -> float:
    units = sum(CJK_EM if ord(char) >= 0x2E80 else LATIN_EM for char in text)
    return size * units


def _page_walk(page) -> dict:
    """One pass over the content stream: text runs, colors, background."""
    width = float(page.mediabox.width)
    height = float(page.mediabox.height)
    items: list[dict] = []

    def visitor(text, cm, tm, font_dict, font_size):
        if text and text.strip():
            items.append(
                {
                    "text": text.strip(),
                    "cm": tuple(float(value) for value in cm),
                    "tm": tuple(float(value) for value in tm),
                    "size": float(font_size or 0.0),
                }
            )

    try:
        page.extract_text(visitor_text=visitor)
    except Exception:
        pass

    colors_by_key: dict = {}
    last_color_by_key: dict = {}
    background: tuple[float, float, float] | None = None
    background_area = 0.0
    fill: tuple[float, float, float] | None = None
    tm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    ctm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    size = 0.0
    stack: list = []
    points: list[tuple[float, float]] = []
    path_open = False
    page_area = width * height
    try:
        contents = page.get_contents()
        operations = list(contents.operations) if contents is not None else []
    except Exception:
        operations = []
    for operands, operator in operations:
        op = (
            operator.decode("latin-1")
            if isinstance(operator, (bytes, bytearray))
            else str(operator)
        )
        try:
            if op == "q":
                stack.append((fill, ctm))
            elif op == "Q":
                if stack:
                    fill, ctm = stack.pop()
            elif op == "cm":
                ctm = tuple(float(value) for value in operands[:6])
            elif op == "BT":
                tm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
            elif op == "Tm":
                tm = tuple(float(value) for value in operands[:6])
            elif op == "Tf":
                size = float(operands[1])
            elif op in ("rg", "g", "k", "sc", "scn"):
                fill = _color(operands, op)
            elif op in ("m", "l"):
                points.append(_apply(ctm, float(operands[0]), float(operands[1])))
                path_open = True
            elif op == "re":
                x, y, w, h = (float(value) for value in operands[:4])
                for dx, dy in ((0, 0), (w, 0), (w, h), (0, h)):
                    points.append(_apply(ctm, x + dx, y + dy))
                path_open = True
            elif op == "c" and len(operands) >= 6:
                points.append(_apply(ctm, float(operands[4]), float(operands[5])))
            elif op in ("f", "F", "f*"):
                if path_open and fill is not None and len(points) >= 3:
                    xs = [point[0] for point in points]
                    ys = [point[1] for point in points]
                    area = (max(xs) - min(xs)) * (max(ys) - min(ys))
                    if area > background_area and area >= BACKGROUND_AREA_FRACTION * page_area:
                        background = fill
                        background_area = area
                points = []
                path_open = False
            elif op in ("S", "s", "n", "W", "W*"):
                points = []
                path_open = False
            elif op in ("Tj", "TJ", "'", '"'):
                key = (ctm, tm, size)
                colors_by_key.setdefault(key, []).append(fill)
        except (ValueError, TypeError, IndexError):
            continue

    runs: list[dict] = []
    for item in items:
        key = (item["cm"], item["tm"], item["size"])
        queue = colors_by_key.get(key)
        color = None
        if queue:
            color = queue.pop(0)
            last_color_by_key[key] = color
        elif key in last_color_by_key:
            color = last_color_by_key[key]
        x = (
            item["cm"][4]
            + item["cm"][0] * item["tm"][4]
            + item["cm"][2] * item["tm"][5]
        )
        y_device = (
            item["cm"][5]
            + item["cm"][1] * item["tm"][4]
            + item["cm"][3] * item["tm"][5]
        )
        runs.append(
            {
                "text": item["text"],
                "x": x,
                "yTop": height - y_device,
                "size": item["size"],
                "color": color,
            }
        )
    return {
        "runs": runs,
        "background": background,
        "width": width,
        "height": height,
    }


def _detect_tables(runs: list[dict]) -> list[dict]:
    """Heuristic table geometry from text runs.

    Rows are runs sharing a baseline; columns are horizontal gaps wider
    than 8pt. Consecutive multi-segment rows form one table. The result
    feeds TABLE_BEYOND_TEXT_AREA and the tableGeometry metrics.
    """
    if not runs:
        return []
    ordered = sorted(runs, key=lambda run: (round(run["yTop"], 1), run["x"]))
    rows: list[list[dict]] = []
    current: list[dict] = []
    baseline = None
    for run in ordered:
        if baseline is None or abs(run["yTop"] - baseline) <= 2.5:
            if baseline is None:
                baseline = run["yTop"]
            current.append(run)
        else:
            rows.append(current)
            current = [run]
            baseline = run["yTop"]
    if current:
        rows.append(current)

    table_rows: list[dict] = []
    for row in rows:
        row = sorted(row, key=lambda run: run["x"])
        segments = 1
        for previous, run in zip(row, row[1:]):
            gap = run["x"] - (
                previous["x"] + _estimated_width(previous["text"], previous["size"])
            )
            if gap > 8.0:
                segments += 1
        right = max(
            run["x"] + _estimated_width(run["text"], run["size"]) for run in row
        )
        table_rows.append(
            {
                "yTop": row[0]["yTop"],
                "segments": segments,
                "left": row[0]["x"],
                "right": right,
            }
        )

    blocks: list[list[dict]] = []
    block: list[dict] = []
    for row in table_rows:
        if row["segments"] >= 2:
            if block and row["yTop"] - block[-1]["yTop"] > 80.0:
                blocks.append(block)
                block = []
            block.append(row)
        elif block:
            blocks.append(block)
            block = []
    if block:
        blocks.append(block)

    tables = []
    for rows_block in blocks:
        pitches = [
            later["yTop"] - earlier["yTop"]
            for earlier, later in zip(rows_block, rows_block[1:])
        ]
        median_pitch = sorted(pitches)[len(pitches) // 2] if pitches else 0.0
        tables.append(
            {
                "rows": len(rows_block),
                "columns": max(row["segments"] for row in rows_block),
                "leftPt": round(min(row["left"] for row in rows_block), 1),
                "rightPt": round(max(row["right"] for row in rows_block), 1),
                "rowPitchPt": round(median_pitch, 1),
            }
        )
    return tables


def audit_pdf(path: Path) -> dict:
    """Audit a built PDF and return findings plus metrics."""
    reader = _open(path)
    findings: list[PdfFinding] = []
    body_sizes: Counter[float] = Counter()
    page_walks: list[dict] = []
    fonts_by_name: dict[str, dict] = {}

    for page in reader.pages:
        walk = _page_walk(page)
        page_walks.append(walk)
        for run in walk["runs"]:
            if run["size"] > 0:
                body_sizes[round(run["size"], 1)] += 1
        fonts_by_name.update(_page_fonts(page))

    body_size = body_sizes.most_common(1)[0][0] if body_sizes else 0.0
    total_chars = sum(
        len(run["text"]) for walk in page_walks for run in walk["runs"]
    )
    table_geometry: list[dict] = []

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

    for number, walk in enumerate(page_walks, start=1):
        width, height = walk["width"], walk["height"]
        runs = walk["runs"]
        background = walk["background"] or (1.0, 1.0, 1.0)
        if not runs:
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
        page_tables = _detect_tables(runs)
        if page_tables and len(table_geometry) < 8:
            table_geometry.append({"page": number, "tables": page_tables[:6]})
        text_area_edge = width - MARGIN_X_PT
        for table in page_tables:
            if table["rightPt"] > text_area_edge + 6.0:
                findings.append(
                    PdfFinding(
                        "TABLE_BEYOND_TEXT_AREA",
                        "advisory",
                        number,
                        f"table runs to {table['rightPt']:.0f}pt, past the {text_area_edge:.0f}pt text-area edge ({table['rows']} rows x {table['columns']} columns)",
                        "Narrow the columns or shorten cell content; tables should not enter the margin.",
                    )
                )
        lowest_y_top = max(run["yTop"] for run in runs)
        for run in runs:
            edge = run["x"] + _estimated_width(run["text"], run["size"])
            if edge > width - 2 or run["x"] < -1:
                findings.append(
                    PdfFinding(
                        "TEXT_OVERFLOW_RISK",
                        "advisory",
                        number,
                        f"text may run past the page edge: '{run['text'][:28]}'",
                        "Shorten the line or wrap the block; the estimate uses glyph widths, not exact metrics.",
                    )
                )
            if (
                body_size
                and run["size"] >= body_size * HEADING_FACTOR
                and run["yTop"] == lowest_y_top
                and run["yTop"] > height * (1 - ORPHAN_ZONE)
            ):
                findings.append(
                    PdfFinding(
                        "ORPHAN_HEADING",
                        "advisory",
                        number,
                        f"heading sits alone at the page bottom: '{run['text'][:28]}'",
                        "Move content above it or add a page break before the section.",
                    )
                )
            if (
                run["color"] is not None
                and len(run["text"]) >= MIN_RUN_CHARS
            ):
                threshold = (
                    CONTRAST_LARGE if run["size"] >= LARGE_TEXT_PT else CONTRAST_BODY
                )
                ratio = _contrast(run["color"], background)
                if ratio < threshold:
                    findings.append(
                        PdfFinding(
                            "LOW_CONTRAST",
                            "advisory",
                            number,
                            f"text contrast {ratio:.1f}:1 is below {threshold}:1: '{run['text'][:24]}'",
                            "Darken the text or lighten the background; readers with low vision lose it first.",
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
            "tableGeometry": table_geometry,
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
