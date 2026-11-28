"""measure_document: write-time estimates before anything is compiled.

Numbers are rough by design (glyph-advance heuristics, not font metrics):
they predict layout risks -- tables wider than the text area, code lines
that overflow, oversized images, and an approximate page count -- so the
author can fix them before the compile loop starts.
"""

from __future__ import annotations

import math
from pathlib import Path

from .errors import TypesetError
from .imageinfo import probe_image
from .layout import (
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
    TABLE_ROW_RE,
    TABLE_SEP_RE,
    _cells,
    _split_frontmatter,
    validate_markdown,
)


def _text_width_pt(text: str, size: float) -> float:
    units = sum(CJK_EM if ord(char) >= 0x2E80 else LATIN_EM for char in text)
    return units * size


def _measure_tables(body: str, base: int, doc_dir: Path) -> list[dict]:
    tables: list[dict] = []
    lines = body.splitlines()
    in_table = False
    columns = 0
    start_line = 0
    col_widths: list[float] = []
    cell_pad = 12.0  # typst table cell padding, both sides combined
    for index, line in enumerate(lines, start=1):
        lineno = base + index
        if in_table:
            if "|" in line and line.strip():
                cells = _cells(line)
                for position, cell in enumerate(cells):
                    if position < len(col_widths):
                        col_widths[position] = max(
                            col_widths[position], _text_width_pt(cell.strip(), BODY_SIZE_PT)
                        )
            else:
                estimated = sum(col_widths) + cell_pad * len(col_widths)
                tables.append(
                    {
                        "line": start_line,
                        "columns": len(col_widths),
                        "estWidthPt": round(estimated, 1),
                        "fits": estimated <= TEXT_WIDTH_PT,
                    }
                )
                in_table = False
            continue
        separator = TABLE_SEP_RE.match(line) and "-" in line and "|" in line
        if separator and index >= 2 and "|" in lines[index - 2]:
            header = _cells(lines[index - 2])
            columns = len(header)
            col_widths = [_text_width_pt(cell.strip(), BODY_SIZE_PT) for cell in header]
            start_line = base + index - 1
            in_table = columns > 0
    if in_table:
        estimated = sum(col_widths) + cell_pad * len(col_widths)
        tables.append(
            {
                "line": start_line,
                "columns": len(col_widths),
                "estWidthPt": round(estimated, 1),
                "fits": estimated <= TEXT_WIDTH_PT,
            }
        )
    return tables


def _measure_code(body: str, base: int) -> list[dict]:
    blocks: list[dict] = []
    fence = ""
    fence_line = 0
    max_len = 0
    line_count = 0
    for index, line in enumerate(body.splitlines(), start=1):
        if fence:
            line_count += 1
            max_len = max(max_len, len(line))
            if line.startswith(fence[:3]):
                blocks.append(
                    {
                        "line": fence_line,
                        "lines": line_count - 1,
                        "maxLineLen": max_len,
                        "estWidthPt": round(max_len * LATIN_EM * CODE_SIZE_PT, 1),
                        "fits": max_len * LATIN_EM * CODE_SIZE_PT <= TEXT_WIDTH_PT,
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


def _measure_images(body: str, base: int, doc_dir: Path) -> list[dict]:
    images: list[dict] = []
    fence = ""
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
            entry = {"line": base + index, "path": target, "widthPx": None, "widthPt": None, "fits": None}
            candidate = doc_dir / target
            if candidate.is_file():
                info = probe_image(candidate)
                entry["widthPx"] = info["width"]
                if info["width"]:
                    entry["widthPt"] = round(info["width"] * 72.0 / 96.0, 1)
                    entry["fits"] = entry["widthPt"] <= TEXT_WIDTH_PT
            images.append(entry)
    return images


def _estimate_pages(body: str, tables: list[dict], code: list[dict], images: list[dict]) -> int:
    fence = ""
    content_height = 0.0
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
        est = _text_width_pt(stripped, BODY_SIZE_PT)
        lines_needed = max(1, math.ceil(est / TEXT_WIDTH_PT))
        content_height += lines_needed * BODY_SIZE_PT * LINE_HEIGHT_EM
    for block in code:
        content_height += block["lines"] * CODE_SIZE_PT * 1.6 + 16.0
    for _table in tables:
        content_height += 26.0  # one representative row; content already counted
    for image in images:
        if image["widthPt"]:
            scale = min(1.0, TEXT_WIDTH_PT / image["widthPt"])
            content_height += 180.0 * scale + 12.0
        else:
            content_height += 180.0
    usable = PAGE_HEIGHT_PT - 2 * MARGIN_Y_PT
    return max(1, math.ceil(content_height / usable))


def measure_document(path: Path) -> dict:
    """Estimate layout risks in a Markdown document before compiling."""
    report = validate_markdown(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist ({error})") from error
    frontmatter, body, base = _split_frontmatter(text, [])
    tables = _measure_tables(body, base, path.parent)
    code_blocks = _measure_code(body, base)
    images = _measure_images(body, base, path.parent)
    pages = _estimate_pages(body, tables, code_blocks, images)
    risks = [
        {"code": "TABLE_TOO_WIDE", "line": table["line"], "estWidthPt": table["estWidthPt"]}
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
        "textWidthPt": TEXT_WIDTH_PT,
        "estimatedPages": pages,
        "tables": tables,
        "codeBlocks": code_blocks,
        "images": images,
        "risks": risks,
    }
