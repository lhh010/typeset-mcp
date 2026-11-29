"""measure_document: write-time estimates before anything is compiled.

Numbers are rough by design (glyph-advance heuristics, not font metrics):
they predict layout risks -- tables wider than the text area, code lines
that overflow, oversized images, and an approximate page count -- so the
author can fix them before the compile loop starts.

Theme-aware: beamer measures against 16:9 slide geometry and counts one
slide per '##' heading (plus the title slide); minimal and report use A4
portrait with a content-height page model.
"""

from __future__ import annotations

import math
from pathlib import Path

from .errors import TypesetError
from .imageinfo import probe_image
from .layout import (
    BEAMER_BODY_SIZE_PT,
    BEAMER_CODE_SIZE_PT,
    BEAMER_MARGIN_Y_PT,
    BEAMER_PAGE_HEIGHT_PT,
    BEAMER_TEXT_WIDTH_PT,
    BODY_SIZE_PT,
    CJK_EM,
    CODE_SIZE_PT,
    LATIN_EM,
    LINE_HEIGHT_EM,
    MARGIN_Y_PT,
    PAGE_HEIGHT_PT,
    TEXT_WIDTH_PT,
)
from .mdlint import (
    FENCE_RE,
    IMAGE_RE,
    KNOWN_THEMES,
    TABLE_SEP_RE,
    _cells,
    _split_frontmatter,
    validate_markdown,
)


def _geometry(theme: str) -> dict:
    if theme == "beamer":
        return {
            "theme": theme,
            "textWidthPt": BEAMER_TEXT_WIDTH_PT,
            "bodySizePt": BEAMER_BODY_SIZE_PT,
            "codeSizePt": BEAMER_CODE_SIZE_PT,
            "pageHeightPt": BEAMER_PAGE_HEIGHT_PT,
            "marginYPt": BEAMER_MARGIN_Y_PT,
        }
    return {
        "theme": theme,
        "textWidthPt": TEXT_WIDTH_PT,
        "bodySizePt": BODY_SIZE_PT,
        "codeSizePt": CODE_SIZE_PT,
        "pageHeightPt": PAGE_HEIGHT_PT,
        "marginYPt": MARGIN_Y_PT,
    }


def _text_width_pt(text: str, size: float) -> float:
    units = sum(CJK_EM if ord(char) >= 0x2E80 else LATIN_EM for char in text)
    return units * size


def _measure_tables(body: str, base: int, doc_dir: Path, geo: dict) -> list[dict]:
    tables: list[dict] = []
    lines = body.splitlines()
    in_table = False
    start_line = 0
    col_widths: list[float] = []
    cell_pad = 12.0  # typst table cell padding, both sides combined
    body_size = geo["bodySizePt"]
    text_width = geo["textWidthPt"]

    def close_table() -> None:
        estimated = sum(col_widths) + cell_pad * len(col_widths)
        tables.append(
            {
                "line": start_line,
                "columns": len(col_widths),
                "estWidthPt": round(estimated, 1),
                "fits": estimated <= text_width,
            }
        )

    for index, line in enumerate(lines, start=1):
        if in_table:
            if "|" in line and line.strip():
                cells = _cells(line)
                for position, cell in enumerate(cells):
                    if position < len(col_widths):
                        col_widths[position] = max(
                            col_widths[position],
                            _text_width_pt(cell.strip(), body_size),
                        )
            else:
                close_table()
                in_table = False
            continue
        separator = TABLE_SEP_RE.match(line) and "-" in line and "|" in line
        if separator and index >= 2 and "|" in lines[index - 2]:
            header = _cells(lines[index - 2])
            col_widths = [_text_width_pt(cell.strip(), body_size) for cell in header]
            start_line = base + index - 1
            in_table = bool(col_widths)
    if in_table:
        close_table()
    return tables


def _measure_code(body: str, base: int, geo: dict) -> list[dict]:
    blocks: list[dict] = []
    fence = ""
    fence_line = 0
    max_len = 0
    line_count = 0
    code_size = geo["codeSizePt"]
    text_width = geo["textWidthPt"]
    for index, line in enumerate(body.splitlines(), start=1):
        if fence:
            line_count += 1
            max_len = max(max_len, len(line))
            if line.startswith(fence[:3]):
                est = max_len * LATIN_EM * code_size
                blocks.append(
                    {
                        "line": fence_line,
                        "lines": line_count - 1,
                        "maxLineLen": max_len,
                        "estWidthPt": round(est, 1),
                        "fits": est <= text_width,
                    }
                )
                fence = ""
            continue
        match = FENCE_RE.match(line)
        if match:
            fence = match.group(1)[:3]
            fence_line = base + index
            max_len = 0
            line_count = 0
    return blocks


def _measure_images(body: str, base: int, doc_dir: Path, geo: dict) -> list[dict]:
    images: list[dict] = []
    fence = ""
    text_width = geo["textWidthPt"]
    for index, line in enumerate(body.splitlines(), start=1):
        if fence:
            if line.startswith(fence[:3]):
                fence = ""
            continue
        match = FENCE_RE.match(line)
        if match:
            fence = match.group(1)[:3]
            continue
        for image_match in IMAGE_RE.finditer(line):
            target = image_match.group(1)
            entry = {
                "line": base + index,
                "path": target,
                "widthPx": None,
                "widthPt": None,
                "fits": None,
            }
            candidate = doc_dir / target
            if candidate.is_file():
                info = probe_image(candidate)
                entry["widthPx"] = info["width"]
                if info["width"]:
                    entry["widthPt"] = round(info["width"] * 72.0 / 96.0, 1)
                    entry["fits"] = entry["widthPt"] <= text_width
            images.append(entry)
    return images


def _count_h2(body: str) -> int:
    fence = ""
    count = 0
    for line in body.splitlines():
        if fence:
            if line.startswith(fence[:3]):
                fence = ""
            continue
        match = FENCE_RE.match(line)
        if match:
            fence = match.group(1)[:3]
            continue
        if line.startswith("## ") or line.startswith("##\t"):
            count += 1
    return count


def _estimate_pages(
    body: str, tables: list[dict], code: list[dict], images: list[dict], geo: dict
) -> int:
    fence = ""
    content_height = 0.0
    body_size = geo["bodySizePt"]
    code_size = geo["codeSizePt"]
    text_width = geo["textWidthPt"]
    for line in body.splitlines():
        if fence:
            if line.startswith(fence[:3]):
                fence = ""
            continue
        if FENCE_RE.match(line):
            fence = FENCE_RE.match(line).group(1)[:3]
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("|"):
            continue  # tables measured separately
        if stripped.startswith("#"):
            content_height += 34.0  # heading line box
            continue
        est = _text_width_pt(stripped, body_size)
        lines_needed = max(1, math.ceil(est / text_width))
        content_height += lines_needed * body_size * LINE_HEIGHT_EM
    for block in code:
        content_height += block["lines"] * code_size * 1.6 + 16.0
    for _table in tables:
        content_height += 26.0  # one representative row; content already counted
    for image in images:
        if image["widthPt"]:
            scale = min(1.0, text_width / image["widthPt"])
            content_height += 180.0 * scale + 12.0
        else:
            content_height += 180.0
    usable = geo["pageHeightPt"] - 2 * geo["marginYPt"]
    return max(1, math.ceil(content_height / usable))


def measure_document(path: Path) -> dict:
    """Estimate layout risks in a Markdown document before compiling."""
    report = validate_markdown(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist ({error})") from error
    frontmatter, body, base = _split_frontmatter(text, [])
    settings = {
        **report.get("config", {}),
        **{key: value for key, value in frontmatter.items() if value is not None},
    }
    theme = settings.get("theme") if isinstance(settings.get("theme"), str) else "minimal"
    if theme not in KNOWN_THEMES:
        theme = "minimal"
    geo = _geometry(theme)
    tables = _measure_tables(body, base, path.parent, geo)
    code_blocks = _measure_code(body, base, geo)
    images = _measure_images(body, base, path.parent, geo)
    if theme == "beamer":
        # One slide per '##' heading plus the title slide.
        pages = 1 + _count_h2(body)
    else:
        pages = _estimate_pages(body, tables, code_blocks, images, geo)
    risks = [
        {
            "code": "TABLE_TOO_WIDE",
            "line": table["line"],
            "estWidthPt": table["estWidthPt"],
            "hint": "Split the table or drop columns; cell text also wraps, so this is a planning signal, not a hard failure.",
        }
        for table in tables
        if not table["fits"]
    ]
    risks += [
        {"code": "CODE_LINE_TOO_LONG", "line": block["line"], "maxLineLen": block["maxLineLen"]}
        for block in code_blocks
        if not block["fits"]
    ]
    risks += [
        {"code": "IMAGE_TOO_WIDE", "line": image["line"], "path": image["path"]}
        for image in images
        if image["fits"] is False
    ]
    return {
        "document": str(path),
        "validationOk": report["ok"],
        "theme": theme,
        "textWidthPt": geo["textWidthPt"],
        "estimatedPages": pages,
        "tables": tables,
        "codeBlocks": code_blocks,
        "images": images,
        "risks": risks,
    }
