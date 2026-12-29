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

import re
from pathlib import Path

import md2typst
from md2typst.image_attrs import fold_image_attrs

from .errors import TypesetError
from .imageinfo import local_image_path, probe_image
from .imagecontent import MIN_INK_PT, inspect_image
from .gallery import DEFAULT_LAYOUT, describe, plan_document
from .pageestimate import estimate_pages
from .pageindex import index_capacity
from .layout import (
    BEAMER_BODY_SIZE_PT,
    BEAMER_CODE_SIZE_PT,
    BEAMER_MARGIN_Y_PT,
    BEAMER_PAGE_HEIGHT_PT,
    BEAMER_TEXT_WIDTH_PT,
    BODY_SIZE_PT,
    CODE_SIZE_PT,
    LATIN_EM,
    MARGIN_Y_PT,
    PAGE_HEIGHT_PT,
    image_area,
)
from .mdlint import (
    FENCE_RE,
    IMAGE_RE,
    KNOWN_THEMES,
    TABLE_SEP_RE,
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
        "textWidthPt": image_area(theme)[0],
        "bodySizePt": 10 if theme == "academic" else BODY_SIZE_PT,
        "codeSizePt": 8 if theme == "academic" else CODE_SIZE_PT,
        "pageHeightPt": PAGE_HEIGHT_PT,
        "marginYPt": MARGIN_Y_PT,
    }


def _table_lines(body: str, base: int):
    """The parsed tables supply the cells but have no source coordinates."""
    fence = ""
    previous = ""
    for index, raw in enumerate(body.splitlines(), start=base + 1):
        line = raw.lstrip(" >\t")
        if fence:
            if line.startswith(fence):
                fence = ""
            continue
        match = FENCE_RE.match(line)
        if match:
            fence = match.group(1)
            previous = ""
            continue
        if "|" in previous and "|" in line and TABLE_SEP_RE.match(line):
            yield index - 1
        previous = line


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
                "heightPx": None,
                "widthPt": None,
                "fits": None,
                "explicitSize": bool(re.match(r"\s*\{[^}]*\b(?:width|height)\s*=", line[image_match.end():])),
            }
            candidate = local_image_path(doc_dir, target)
            if candidate.is_file():
                info = probe_image(candidate)
                entry["widthPx"] = info["width"]
                entry["heightPx"] = info["height"]
                if info["width"] and info["height"]:
                    entry["widthPt"] = round(info["width"] * 72.0 / 96.0, 1)
                    entry["fits"] = entry["widthPt"] <= text_width
                    width, height = image_area(geo["theme"])
                    ratio = min(0.75, width / info["width"], height / info["height"])
                    entry["fitWidthPt"] = round(info["width"] * ratio, 2)
                    entry["fitHeightPt"] = round(info["height"] * ratio, 2)
            images.append(entry)
    return images


def _recommendations(settings, stats, theme, pages, images, tables):
    """Explain optional frontmatter choices; never replace explicit settings."""
    result = []

    def suggest(key, value, reason):
        if key not in settings:
            result.append(dict(key=key, value=value, reason=reason))

    if settings.get("title") or stats.get("h1"):
        if settings.get("abstract") or settings.get("affiliation") and settings.get("keywords"):
            suggest("theme", "academic", "Paper metadata is present. Check wide figures in two columns.")
        elif pages >= 4 and stats.get("headings", 0) >= 3:
            suggest("theme", "report", "A long sectioned document can use a cover and contents page.")
    if theme == "beamer":
        return result
    if pages >= 3 and (tables or images or stats.get("headings", 0) >= 3):
        suggest("pagination", "balanced", "Compare three spacings to reduce short pages around blocks.")
    if pages >= 8 and stats.get("headings", 0) >= 4 and theme in ("minimal", "report"):
        suggest("runningHeader", True, "Show the current section above long runs of body text.")
    if theme != "academic" and sum(not i["explicitSize"] for i in images) >= 2:
        suggest("imageLayout", "adaptive", "Keep related screenshots at a common scale and group anonymous panels.")
    return result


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
    code_blocks = _measure_code(body, base, geo)
    images = _measure_images(body, base, path.parent, geo)
    mode = settings.get("imageLayout", DEFAULT_LAYOUT)
    doc = fold_image_attrs(md2typst.get_parser().parse(body))
    plans = {}
    if images and mode in ("adaptive", "single", "auto", "pairs"):
        planned, plans = plan_document(doc, path.parent, theme, mode, settings.get("longImages", "fit"))
        if mode in ("auto", "pairs") or (mode == "adaptive" and theme not in ("beamer", "academic")):
            doc = planned
    # Adaptive layout fits grids first and section screenshots later. Present
    # both in reading order, regardless of when their sizes became known.
    rows = describe({id(node): plans[id(node)] for node in doc.children
                     if id(node) in plans and (mode in ("auto", "pairs")
                                               or plans[id(node)][0][0].panel is not None)})
    pages, manual, tables = estimate_pages(doc, settings, geo, plans, images, _table_lines(body, base))
    index_pages = 0
    if settings.get("pageIndex") is True:
        rows = index_capacity(settings)
        index_pages = (pages + rows - 1) // rows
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
    for image in images:
        if not image.get("widthPx") or not image.get("heightPx"):
            continue
        ratio = image.get("pointsPerPixel", image["fitWidthPt"] / image["widthPx"])
        if image["explicitSize"]:
            ratio = min(ratio, image["fitHeightPt"] / image["heightPx"])
        content = inspect_image(local_image_path(path.parent, image["path"]))
        image["contentKind"] = content.kind
        ink = content.ink_height(ratio * image.get("pageFitMinScale", 1))
        if ink is not None:
            image["estimatedInkHeightPt"] = ink
            if ink < MIN_INK_PT:
                risks.append({"code": "IMAGE_TEXT_SMALL", "line": image["line"], "path": image["path"],
                              "estimatedInkHeightPt": ink,
                              "hint": "Check labels at print size. Consider a larger view or a separate detail panel."})
        if image["explicitSize"]:
            continue
        image["pointsPerPixel"] = round(ratio, 5)
        if ink is None and (ratio < .25 or (min(image["fitWidthPt"], image["fitHeightPt"]) < 72 and ratio < .5)):
            risks.append({"code": "IMAGE_DETAIL_RISK", "line": image["line"], "path": image["path"],
                          "hint": "Check text at print size. Consider splitting a long screenshot or adding a detail view."})
    return {
        "document": str(path),
        "validationOk": report["ok"],
        "theme": theme,
        "textWidthPt": geo["textWidthPt"],
        "estimatedPages": pages + index_pages,
        **({"estimatedIndexPages": index_pages} if index_pages else {}),
        "manualBreaks": manual,
        "tables": tables,
        "codeBlocks": code_blocks,
        "images": images,
        "imageRows": rows,
        "risks": risks,
        "recommendations": _recommendations(settings, report.get("stats", {}), theme, pages, images, tables),
    }
