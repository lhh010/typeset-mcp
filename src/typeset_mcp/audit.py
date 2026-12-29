"""audit_document: typography findings read from the built PDF itself.

Text positions and colors come from a content-stream walk (cm/Tm matrices,
rg/g/k/scn fill operators, filled background rectangles), so findings
describe what the renderer actually produced.

Calibration is deliberate: errors are objective defects (unembedded font,
missing text layer); advisories are geometry and contrast risks, aggregated
per code so one noisy rule cannot flood the agent loop.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from pypdf import PdfReader

from .errors import TypesetError
from .imagecontent import MIN_INK_PT
from .quality import page_geometry, quality_score
from .layout import CJK_EM, LATIN_EM, MARGIN_X_PT

MAX_PER_CODE = 6
ORPHAN_ZONE = 0.13  # bottom fraction of the page where a lone heading is risky
HEADING_FACTOR = 1.15
BACKGROUND_AREA_FRACTION = 0.55
CONTRAST_BODY = 4.5  # WCAG AA for normal text
CONTRAST_LARGE = 3.0  # WCAG AA for large text (>= 18pt)
LARGE_TEXT_PT = 18.0
OVERFLOW_SLACK_PT = 24.0  # justified lines end at the margin; real overflows are gross
FOOTNOTE_ZONE = 0.85  # bottom page fraction where small text is footnote-like
FOOTNOTE_MIN_PT = 6.5
SPLIT_BOTTOM = 0.88  # table ending below this fraction risks a page split
SPLIT_TOP = 0.15  # table starting above this fraction on the next page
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
        # Type3 fonts with /CharProcs are self-contained glyph programs
        if not embedded and str(font.get("/Subtype")) == "/Type3" and "/CharProcs" in font:
            embedded = True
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
            base = ""
            if isinstance(font_dict, dict):
                name = font_dict.get("/BaseFont")
                if name is not None:
                    base = str(name)
            items.append(
                {
                    "text": text.strip(),
                    "cm": tuple(float(value) for value in cm),
                    "tm": tuple(float(value) for value in tm),
                    "size": float(font_size or 0.0),
                    "font": base,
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
    # Straight lines drawn on the page, as device-space endpoints. A table
    # draws its cell rules and a code block draws only its own border, which is
    # what tells a table of code cells apart from a code block.
    rules: list[tuple[tuple[float, float], tuple[float, float]]] = []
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
            elif op in ("S", "s"):
                # A path is stroked as it was built, subpath by subpath; a
                # rectangle arrives as one closed loop, so consecutive points
                # are its four sides.
                for start, end in zip(points, points[1:]):
                    if start != end:
                        rules.append((start, end))
                if op == "s" and len(points) >= 2 and points[0] != points[-1]:
                    rules.append((points[-1], points[0]))
                points = []
                path_open = False
            elif op in ("n", "W", "W*"):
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
                "y": y_device,
                "size": item["size"],
                "font": item.get("font", ""),
                "color": color,
            }
        )
    return {
        "runs": runs,
        "rules": rules,
        "background": background,
        "width": width,
        "height": height,
    }


COLUMN_MIN_SEP = 28.0  # x distance that separates table cells within a row
CLUSTER_TOLERANCE = 4.0  # x positions within this distance share a column
MIN_COLUMN_HITS = 3  # start positions recurring in this many rows form a column
# Code is set in a monospaced font and a table's cells are not. Aligned code such
# as "int value_1 = 1;" repeats token positions line after line, which looks
# exactly like columns; a real contest-notes file of 25 pages was reported as one
# long two-column table that continued across pages. Monospaced runs are therefore
# left out of the geometry, unless they lie in a row of a ruled table: a table
# whose every cell is code is monospaced throughout, and is told from a code
# block by the rules drawn under its rows (see _in_a_cell). Telling the two apart
# by line was tried and failed: comments in code are set in the page's text font,
# so a line of code is not all one font, and the gaps between code tokens are
# wider than those between table cells.
MONOSPACE_MARKERS = ("mono", "consol", "courier", "menlo", "cmtt", "nimbusmono")


def _in_a_cell(run: dict, rules: list) -> bool:
    """Whether a run lies in a row of a ruled table.

    A table draws one horizontal rule under each of its rows, so the rules that
    cross a cell are a stack of three or more at an even pitch. A one-line code
    block is boxed too, but with two rules only, top and bottom of the same box,
    and those are the wider of the two: a code block spans the whole text width
    while a table is only as wide as its columns. Length therefore separates
    nothing; the count does. The run is placed by its baseline, in device space.
    """
    if len(rules) < 3:
        return False
    x, y, size = run["x"], run["y"], run["size"]
    crossing = []
    for (x0, y0), (x1, y1) in rules:
        if abs(y1 - y0) > 0.5:
            continue  # not horizontal
        lo, hi = min(x0, x1), max(x0, x1)
        if lo - 1.0 <= x <= hi + 1.0:
            crossing.append((y0, round(lo, 1), round(hi, 1)))
    if len(crossing) < 3:
        return False
    crossing.sort()
    ys = [c[0] for c in crossing]
    above = max((v for v in ys if v <= y), default=None)
    below = min((v for v in ys if v >= y), default=None)
    if above is None or below is None or below - above > 3.0 * size:
        return False
    # The two that bracket the run must belong to one stack: same span, and
    # a third rule continuing at the same pitch above or below.
    span_a = next((c[1:] for c in crossing if c[0] == above), None)
    span_b = next((c[1:] for c in crossing if c[0] == below), None)
    if span_a is None or span_b is None or span_a != span_b:
        return False
    pitch = below - above
    for v in ys:
        if v == above or v == below:
            continue
        c = next(c for c in crossing if c[0] == v)
        if c[1:] == span_a and (abs(abs(above - v) - pitch) < 1.5 or abs(abs(below - v) - pitch) < 1.5):
            return True
    return False


def _detect_tables(runs: list[dict], rules: list | None = None) -> list[dict]:
    """Heuristic table geometry from text runs.

    Rows are runs sharing a baseline. Cell starts inside a row split at
    COLUMN_MIN_SEP gaps; start positions recurring across MIN_COLUMN_HITS
    rows form columns. Consecutive rows hitting two or more columns form
    one table. Headings (number and title sit close), styled paragraphs,
    and code lines (token starts vary) stay outside by construction.
    A block also needs at least two rows whose column hits are identical:
    real table rows share structure, list and paragraph lines do not.
    Tables with fewer than MIN_COLUMN_HITS rows are not measured.
    """
    rules = rules or []
    # Code is monospaced and its lines repeat token positions, which is the
    # shape below that looks for columns: aligned code was measured as a table
    # that ran on for pages. A table's cells are not monospaced, so monospaced
    # runs are left out, with one exception. A table whose every cell is code is
    # monospaced throughout, and it is told from a code block by what was drawn:
    # the table has rules between its rows, the code block has only a border.
    def keep(run: dict) -> bool:
        if not any(marker in run.get("font", "").lower() for marker in MONOSPACE_MARKERS):
            return True
        return _in_a_cell(run, rules)

    runs = [run for run in runs if keep(run)]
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

    candidate_starts: list[list[float]] = []
    candidate_rows: list[list[dict]] = []
    for row in rows:
        if len(row) < 2:
            continue
        row = sorted(row, key=lambda run: run["x"])
        starts = [row[0]["x"]]
        for run in row[1:]:
            if run["x"] - starts[-1] >= COLUMN_MIN_SEP:
                starts.append(run["x"])
        if len(starts) >= 2:
            candidate_starts.append(starts)
            candidate_rows.append(row)
    if not candidate_starts:
        return []

    positions = sorted({round(x, 1) for starts in candidate_starts for x in starts})
    clusters: list[list] = []  # [center, rows hitting this column]
    for x in positions:
        if clusters and x - clusters[-1][0] <= CLUSTER_TOLERANCE:
            clusters[-1][0] = (clusters[-1][0] + x) / 2.0
        else:
            clusters.append([x, 0])

    def cluster_of(x: float) -> int | None:
        for index, cluster in enumerate(clusters):
            if abs(x - cluster[0]) <= CLUSTER_TOLERANCE + 1.0:
                return index
        return None

    for starts in candidate_starts:
        for index in {cluster_of(x) for x in starts} - {None}:
            clusters[index][1] += 1
    column_indexes = {
        index for index, cluster in enumerate(clusters) if cluster[1] >= MIN_COLUMN_HITS
    }

    table_rows: list[dict] = []
    for starts, row in zip(candidate_starts, candidate_rows):
        hits = frozenset({cluster_of(x) for x in starts} & column_indexes)
        if len(hits) >= 2:
            table_rows.append(
                {"row": row, "columns": len(hits), "yTop": row[0]["yTop"], "hits": hits}
            )
    if not table_rows:
        return []

    blocks: list[list[dict]] = []
    block: list[dict] = []
    for entry in table_rows:
        if block and (
            entry["yTop"] - block[-1]["yTop"] > 80.0
            or entry["hits"] != block[-1]["hits"]
        ):
            blocks.append(block)
            block = []
        block.append(entry)
    if block:
        blocks.append(block)
    # Three rows, not two: a pair of lines that happen to start at the same two
    # positions is a coincidence, and two-line blocks were the remaining source of
    # code and list text being read as tables. A table that spans pages has rows to
    # spare, and one with a header and a single row cannot split.
    blocks = [entries for entries in blocks if len(entries) >= 3]

    tables: list[dict] = []
    for entries in blocks:
        flat = [run for entry in entries for run in entry["row"]]
        pitches = [
            later["yTop"] - earlier["yTop"]
            for earlier, later in zip(entries, entries[1:])
        ]
        median_pitch = sorted(pitches)[len(pitches) // 2] if pitches else 0.0
        # Two flowing columns share baselines, but most of their rows are
        # two long lines of prose at the document's normal line spacing.
        if (entries[0]["columns"] == 2 and median_pitch < 17
                and sum(sum(len(r["text"]) >= 24 for r in e["row"]) >= 2
                        for e in entries) > len(entries) / 2):
            continue
        tables.append(
            {
                "rows": len(entries),
                "columns": max(entry["columns"] for entry in entries),
                "leftPt": round(min(run["x"] for run in flat), 1),
                "rightPt": round(
                    max(
                        run["x"] + _estimated_width(run["text"], run["size"])
                        for run in flat
                    ),
                    1,
                ),
                "rowPitchPt": round(median_pitch, 1),
                "firstYTop": round(entries[0]["yTop"], 1),
                "lastYTop": round(entries[-1]["yTop"], 1),
            }
        )
    return tables


def _link_stats(reader: PdfReader, page) -> tuple[int, int, list[str]]:
    """Count link annotations; name internal destinations that do not resolve."""
    internal = 0
    external = 0
    broken: list[str] = []
    annots = page.get("/Annots")
    if annots is None:
        return internal, external, broken
    try:
        items = annots.get_object()
    except Exception:
        return internal, external, broken
    named: set[str] | None = None
    for ref in items:
        try:
            annotation = ref.get_object()
        except Exception:
            continue
        if str(annotation.get("/Subtype")) != "/Link":
            continue
        action = annotation.get("/A")
        destination = annotation.get("/Dest")
        if action is not None:
            try:
                action = action.get_object()
            except Exception:
                action = None
            if action is not None:
                kind = str(action.get("/S"))
                if kind == "/URI":
                    external += 1
                    continue
                if kind == "/GoTo":
                    destination = action.get("/D")
        if destination is None:
            continue
        if destination is not None and hasattr(destination, "get_object"):
            try:
                destination = destination.get_object()
            except Exception:
                pass
        if not isinstance(destination, str):
            internal += 1  # explicit destination array or resolved Destination
            continue
        if named is None:
            try:
                named = set(reader.named_destinations.keys())
            except Exception:
                named = set()
        name = str(destination)
        if name in named:
            internal += 1
        else:
            broken.append(name)
    return internal, external, broken


def _short_continuation(table, previous, following):
    """Confirm a repeated header and 1–3 aligned data rows at the next page top.

    A header plus one row is too small to detect as a standalone table.
    Match column positions and text against the previous page instead.
    """
    if table["lastYTop"] < previous["height"] * .85 or table["rows"] < 4:
        return 0
    header = sorted((r["x"], r["text"].strip()) for r in previous["runs"]
                    if abs(r["yTop"] - table["firstYTop"]) < 2 and r["text"].strip())
    if len(header) != table["columns"]:
        return 0
    lines = []
    for run in sorted(following["runs"], key=lambda r: r["yTop"]):
        y = run["yTop"]
        if y < following["height"] * .07 or not run["text"].strip():
            continue
        if not lines or y - lines[-1][0] > 2:
            lines.append((y, []))
        lines[-1][1].append((run["x"], run["text"].strip()))
    if not lines or lines[0][0] > following["height"] * SPLIT_TOP:
        return 0
    count = 0
    for index, (y, row) in enumerate(lines):
        row.sort()
        if len(row) != len(header) or any(abs(a[0]-b[0]) > 3 for a, b in zip(row, header)):
            break
        if index == 0:
            if any(a[1] != b[1] for a, b in zip(row, header)):
                return 0
        else:
            if y - lines[index - 1][0] > table["rowPitchPt"] * 1.6:
                break
            count += 1
            if count > 3:
                return 0
    return count


def audit_pdf(path: Path) -> dict:
    """Audit a built PDF and return findings plus metrics."""
    reader = _open(path)
    findings: list[PdfFinding] = []
    try:
        geometry = page_geometry(path, check_images=True)
    except (OSError, RuntimeError, ValueError):
        geometry = []
    for page in geometry:
        small = [h for h in page["inkHeightsPt"] if h < MIN_INK_PT]
        if small:
            findings.append(PdfFinding(
                "IMAGE_TEXT_SMALL", "advisory", page["page"],
                f"{len(small)} raster image(s) with possible small labels, estimated ink height as low as {min(small):.1f}pt",
                "Inspect at print size. Enlarge the image or use create_detail_views for a separate PDF. Ink height is a pixel estimate.",
            ))
    body_sizes: Counter[float] = Counter()
    page_walks: list[dict] = []
    fonts_by_name: dict[str, dict] = {}

    for page in reader.pages:
        walk = _page_walk(page)
        page_walks.append(walk)
        for run in walk["runs"]:
            if run["size"] > 0:
                # Highlighters can emit a run for every token. Count text,
                # so changing syntax colours cannot redefine the body size.
                body_sizes[round(run["size"], 1)] += len(run["text"].strip())
        fonts_by_name.update(_page_fonts(page))

    body_size = body_sizes.most_common(1)[0][0] if body_sizes else 0.0
    total_chars = sum(
        len(run["text"]) for walk in page_walks for run in walk["runs"]
    )
    table_geometry: list[dict] = []
    all_page_tables: list[list[dict]] = []
    links_internal = 0
    links_external = 0
    bottom_small_chars = 0
    smallest_bottom: tuple[int, float] | None = None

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
        if (number > 1 and geometry and geometry[number - 2]["imageAtFoot"]
                and not geometry[number - 1]["landscape"]):
            top = [r for r in runs if .07 * height <= r["yTop"] <= .16 * height]
            if top:
                first_y = min(r["yTop"] for r in top)
                line = "".join(r["text"] for r in sorted(top, key=lambda r: r["x"])
                               if r["yTop"] - first_y < 2)
                if re.match(r"^\s*(?:图|Fig\.?|Figure)\s*\d+(?:[.-]\d+)*\s*[:：]", line, re.I):
                    findings.append(PdfFinding(
                        "DETACHED_FIGURE_CAPTION", "advisory", number,
                        "possible figure caption at page top after a bottom-of-page image",
                        "Keep the caption and image in one labelled figure.",
                    ))
        background = walk["background"] or (1.0, 1.0, 1.0)
        internal, external, broken_names = _link_stats(reader, reader.pages[number - 1])
        links_internal += internal
        links_external += external
        for name in broken_names:
            findings.append(
                PdfFinding(
                    "BROKEN_LINK",
                    "error",
                    number,
                    f"internal link target '{name[:40]}' does not resolve",
                    "Renumber or fix the reference so the link lands somewhere.",
                )
            )
        for run in runs:
            if (
                0 < run["size"] < body_size * 0.75
                and run["yTop"] > height * FOOTNOTE_ZONE
                and len(run["text"]) >= 3  # skip footnote superscript markers
            ):
                bottom_small_chars += len(run["text"])
                if smallest_bottom is None or run["size"] < smallest_bottom[1]:
                    smallest_bottom = (number, run["size"])
        if not runs:
            all_page_tables.append([])
            if geometry and geometry[number - 1]["images"]:
                continue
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
        page_tables = _detect_tables(runs, walk.get("rules", []))
        all_page_tables.append(page_tables)
        if page_tables and len(table_geometry) < 8:
            table_geometry.append({"page": number, "tables": page_tables[:6]})
        text_area_edge = width - MARGIN_X_PT
        for table in page_tables:
            # Two-column paragraphs can look like tables to the run grouping
            # heuristic. Check actual text bounds before trusting its estimate.
            if geometry and 0 < geometry[number - 1]["rightmost"] <= text_area_edge + 6:
                continue
            if table["rows"] >= 3 and table["rightPt"] > text_area_edge + 6.0:
                findings.append(
                    PdfFinding(
                        "TABLE_BEYOND_TEXT_AREA",
                        "advisory",
                        number,
                        f"table runs to {table['rightPt']:.0f}pt, past the {text_area_edge:.0f}pt text-area edge ({table['rows']} rows x {table['columns']} columns)",
                        "Narrow the columns or shorten cell content; tables should not enter the margin.",
                    )
                )
        # detect cross-reference syntax leakage in rendered text
        full_text = " ".join(run["text"] for run in runs)
        if (geometry and internal and re.match(r"^(逐页索引|Page index)\s*\d+\s*–\s*\d+", full_text)
                and re.search(r"(逐页索引|Page index)\s*\d+\s*/\s*\d+\s*$", full_text)):
            geometry[number - 1]["indexSheet"] = True
        if re.search(r"{{@[a-zA-Z0-9_-]+}}", full_text):
            findings.append(
                PdfFinding(
                    "XREF_SYNTAX_LEAKED",
                    "error",
                    number,
                    "cross-reference syntax {{@...}} appears as literal text",
                    "The reference was not converted; check the xref pipeline.",
                )
            )
        if re.search(r"{#[a-zA-Z0-9_-]+}", full_text):
            findings.append(
                PdfFinding(
                    "XREF_LABEL_LEAKED",
                    "error",
                    number,
                    "label syntax {#...} appears as literal text",
                    "The label was not converted; check the xref pipeline.",
                )
            )

        # yTop is the distance from the top of the page, so the bottom-most line
        # is the largest one. (The name says "lowest" for its position on the
        # page, which is the largest value.)
        lowest_y_top = max(run["yTop"] for run in runs)
        overflow_samples: list[str] = []
        for run in runs:
            edge = run["x"] + _estimated_width(run["text"], run["size"])
            if edge > width + OVERFLOW_SLACK_PT or run["x"] < -1:
                overflow_samples.append(run["text"][:28])
        if overflow_samples and (not geometry or geometry[number - 1]["overflow"]):
            findings.append(
                PdfFinding(
                    "TEXT_OVERFLOW_RISK",
                    "advisory",
                    number,
                    f"{len(overflow_samples)} text runs may run past the page edge (first: '{overflow_samples[0]}')",
                    "Shorten the line or wrap the block; the estimate uses glyph widths, not exact metrics.",
                )
            )
        for run in runs:
            if (
                body_size
                and run["size"] >= body_size * HEADING_FACTOR
                and run["yTop"] == lowest_y_top
                and run["yTop"] > height * (1 - ORPHAN_ZONE)
                # The page number sits on that same bottom line and is set in the
                # body size. In a code-heavy document the body size is the size of
                # the code, so ordinary text and the folio both clear the heading
                # threshold: a real contest-notes file had every page flagged.
                # A heading is words, not a bare number.
                and not re.fullmatch(r"[\s\d\W]+", run["text"])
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

    for index in range(len(all_page_tables) - 1):
        current_tables = all_page_tables[index]
        following_tables = all_page_tables[index + 1]
        if not current_tables:
            continue
        last = current_tables[-1]
        tail = _short_continuation(last, page_walks[index], page_walks[index + 1])
        if tail:
            findings.append(PdfFinding(
                "SHORT_TABLE_CONTINUATION", "advisory", index + 2,
                f"repeated header with only {tail} aligned data row(s) after a page break",
                "Consider moving the table together or rebalancing the preceding text.",
            ))
        if not following_tables:
            continue
        first = following_tables[0]
        height_current = page_walks[index]["height"]
        height_next = page_walks[index + 1]["height"]
        if (
            last["columns"] == first["columns"]
            and last["lastYTop"] > height_current * SPLIT_BOTTOM
            and first["firstYTop"] < height_next * SPLIT_TOP
        ):
            findings.append(
                PdfFinding(
                    "TABLE_SPLIT_ACROSS_PAGES",
                    "advisory",
                    index + 1,
                    f"table of {last['columns']} columns continues on page {index + 2}",
                    "Insert a page break before the table or shorten it so it fits one page.",
                )
            )
    if smallest_bottom is not None and smallest_bottom[1] < FOOTNOTE_MIN_PT:
        findings.append(
            PdfFinding(
                "FOOTNOTE_TOO_SMALL",
                "advisory",
                smallest_bottom[0],
                f"bottom-of-page text is {smallest_bottom[1]:.1f}pt, below {FOOTNOTE_MIN_PT}pt",
                "Raise the footnote size; readers lose sub-6.5pt text in print.",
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
        "findingsTruncated": sum(counts.values()) - len(capped),
        "findings": [asdict(f) for f in capped],
        "quality": quality_score(geometry, findings),
        "metrics": {
            "pages": len(reader.pages),
            "chars": total_chars,
            "bodySizePt": body_size,
            "fonts": sorted(fonts_by_name.values(), key=lambda f: f["name"]),
            "tableGeometry": table_geometry,
            "imageInkHeightsPt": [{"page": p["page"], "heights": p["inkHeightsPt"]}
                                  for p in geometry if p["inkHeightsPt"]][:32],
            "imageChecksSkipped": [{"page": p["page"], "reasons": p["skippedImages"]}
                                   for p in geometry if p["skippedImages"]][:32],
            "linksInternal": links_internal,
            "linksExternal": links_external,
            "bottomSmallChars": bottom_small_chars,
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
