"""validate_document: YAML frontmatter schema and Markdown structure lint.

Level policy (deliberate):
- "error": typesetting fails or output clearly misleads (broken fence,
  ragged table, missing image, unreadable file).
- "advisory": typography risk the author may accept after reading it.

Findings are capped per code; `counts` carries true totals so a noisy
rule cannot flood the loop (audit-calibration lesson).
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from .errors import TypesetError
from .covers import COVER_ALIASES, COVER_LAYOUTS, choose_layout
from .citations import BIB_STYLES
from .imageinfo import SUPPORTED_FORMATS, local_image_path, probe_image
from .layout import TEXT_WIDTH_PT
from .projectconfig import load_project_config
from .pageindex import index_settings_error
from .layout import KNOWN_THEMES

KNOWN_FRONTMATTER: dict[str, str] = {
    "title": "str",
    "subtitle": "str",
    "author": "str|list",
    "date": "str|date",
    "lang": "str",
    "theme": "str",
    "numbering": "bool",
    "headingNumbering": "bool",
    "authorNotes": "map",
    "accent": "str",
    "footer": "str",
    "style": "str",
    "fontFamily": "str",
    "bibStyle": "str",
    "bibTitle": "str",
    "cover": "str",
    "coverImage": "str",
    "environment": "str",
    "outline": "bool",
    "pageIndex": "bool",
    "indexSummaries": "bool",
    "indexBacklinks": "bool",
    "pageSummaries": "map",
    "cjkSpacing": "bool",
    "runningHeader": "bool",
    "abstract": "str",
    "affiliation": "str",
    "pagination": "str",
    "imageLayout": "str",
    "longImages": "str",
    "course": "str",
    "institution": "str",
    "department": "str",
    "studentId": "str",
    "instructor": "str",
    "reportNo": "str",
    "keywords": "list",
    "stylesheet": "str|list",
    "buildDir": "str",
}

FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FENCE_RE = re.compile(r"^(```+|~~~+)[ \t]*(\S*)")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(\s*([^)\s]+)(?:\s[^)]*)?\)")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(\s*([^)\s]+)(?:\s[^)]*)?\)")
TABLE_ROW_RE = re.compile(r"^\s*\|(.*)\|\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]*-+[\s:|-]*\|?\s*$")
# Inline math: $...$ with no other $ inside, and not the $$ of display math.
INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\$)((?:\\.|[^$\\\n])+?)\$(?!\$)")

MAX_PER_CODE = 8
LONG_CODE_LINE = 92


@dataclass
class Finding:
    code: str
    level: str
    line: int
    message: str
    hint: str


def _check_path_settings(settings: dict, doc_dir: Path, findings: list[Finding]) -> None:
    """Validate settings that name paths (stylesheet, buildDir)."""
    stylesheet = settings.get("stylesheet")
    entries: list[str] = []
    if isinstance(stylesheet, str):
        entries = [stylesheet]
    elif isinstance(stylesheet, list):
        entries = [entry for entry in stylesheet if isinstance(entry, str)]
    for entry in entries:
        target = doc_dir / entry
        if not target.is_file():
            findings.append(
                Finding(
                    "STYLESHEET_NOT_FOUND",
                    "error",
                    1,
                    f"stylesheet '{entry}' does not exist next to the document",
                    "Point stylesheet at a .typ file relative to the Markdown document.",
                )
            )
        elif target.suffix.lower() != ".typ":
            findings.append(
                Finding(
                    "STYLESHEET_NOT_TYP",
                    "error",
                    1,
                    f"stylesheet '{entry}' must be a .typ file",
                    "",
                )
            )
    build_dir = settings.get("buildDir")
    if isinstance(build_dir, str) and build_dir:
        parts = Path(build_dir).parts
        if Path(build_dir).is_absolute() or ".." in parts:
            findings.append(
                Finding(
                    "BUILD_DIR_INVALID",
                    "error",
                    1,
                    f"buildDir '{build_dir}' must be relative and stay under the document directory",
                    "",
                )
            )


def validate_markdown(path: Path) -> dict:
    """Lint one Markdown document; returns ok, findings, frontmatter, stats."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist") from error
    except UnicodeDecodeError as error:
        raise TypesetError(
            "ENCODING_NOT_UTF8", f"{path} is not valid UTF-8 ({error})"
        ) from error

    findings: list[Finding] = []
    frontmatter, body, base = _split_frontmatter(text, findings)
    _check_frontmatter(frontmatter, findings)
    config, config_path = load_project_config(path.parent)
    _check_path_settings(frontmatter, path.parent, findings)
    if config:
        _check_path_settings(config, path.parent, findings)
    # detect ::: fence syntax that will be merged into paragraphs by md2typst
    # (fences must be surrounded by blank lines to be recognized)
    for i, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(":::") and stripped != ":::" and not stripped.endswith(":::"):
            # fence with content on same line - will leak
            prev_line = body.splitlines()[i - 2].strip() if i > 1 else ""
            if prev_line and not prev_line.startswith(":::"):
                findings.append(
                    Finding(
                        "COLUMNS_FENCE_ADJACENT",
                        "advisory",
                        base + i - 1,
                        f"columns fence '{stripped[:30]}' is adjacent to content; add a blank line",
                        "Fences must have blank lines before/after to be parsed correctly.",
                    )
                )

    # cross-reference validation: every {{@ref}} needs a matching {#label}
    xref_labels = set(re.findall(r"\{#([a-zA-Z0-9_-]+)\}", body))
    xref_refs = set(re.findall(r"\{\{@([a-zA-Z0-9_-]+)\}\}", body))
    for ref in sorted(xref_refs):
        if ref not in xref_labels:
            findings.append(
                Finding(
                    "XREF_MISSING_LABEL",
                    "error",
                    1,
                    f"cross-reference target '{ref}' has no matching label",
                    f"Add '{{#{ref}}}' to a heading, or fix the reference name.",
                )
            )

    settings = {**config, **frontmatter}
    if error := index_settings_error(settings):
        if not any(f.code == "FRONTMATTER_TYPE" for f in findings):
            findings.append(Finding("INVALID_PAGE_INDEX", "error", 1, error,
                                    "Use true or false for switches and a page-to-text map for pageSummaries."))
    if settings.get("theme") == "report":
        cover = str(settings.get("cover", "formal")).strip()
        if cover.upper() not in COVER_ALIASES and cover.lower() not in COVER_LAYOUTS:
            findings.append(Finding("LAYOUT_OPTION", "error", 1, f"Invalid cover '{cover}'.",
                                    "Choose A, B, C, or " + ", ".join(COVER_LAYOUTS) + "."))
        image = settings.get("coverImage")
        if choose_layout(settings) == "technical" and isinstance(image, str) and image != "track":
            file = path.parent / image
            if not file.is_file() or file.suffix.lower().lstrip(".") not in SUPPORTED_FORMATS:
                findings.append(Finding("MISSING_IMAGE", "error", 1, f"Cannot load cover image '{image}'.",
                                        "Use a local image path or coverImage: track."))
    stats = _check_structure(body, base, path.parent, findings)
    if (
        (frontmatter.get("theme") or config.get("theme")) in ("report", "beamer", "homework", "academic")
        and not stats.get("h1")
        and not frontmatter.get("title")
        and not config.get("title")
    ):
        findings.append(
            Finding(
                "REPORT_NEEDS_TITLE",
                "error",
                1,
                "This theme needs a title in frontmatter, typeset.yaml or a level-1 heading.",
                "",
            )
        )
    if (
        stats.get("manualHeadings")
        and frontmatter.get("headingNumbering") is not False
        and (frontmatter.get("theme") or config.get("theme")) != "beamer"
    ):
        findings.append(
            Finding(
                "MANUAL_HEADING_NUMBERS",
                "advisory",
                1,
                f"{stats['manualHeadings']} headings carry manual numbers; automatic numbering would double them",
                "Set headingNumbering: false when section titles already include numbers.",
            )
        )
    # setext heading trap: a bare = or - line after text creates an H1/H2
    prev_line = ""
    for index, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        if stripped == "=" and prev_line.strip():
            findings.append(
                Finding(
                    "SETEXT_H1_TRAP",
                    "error",
                    base + index - 1,
                    f"a bare '=' line after '{prev_line.strip()[:40]}' creates a level-1 heading",
                    "Remove the '=' line or indent it; use ATX '#' headings instead.",
                )
            )
        elif stripped == "-" and prev_line.strip() and not prev_line.strip().startswith("#"):
            findings.append(
                Finding(
                    "SETEXT_H2_TRAP",
                    "advisory",
                    base + index - 1,
                    f"a bare '-' line after '{prev_line.strip()[:40]}' creates a level-2 heading",
                    "Use '---' (3+) for a thematic break, or indent the '-' line.",
                )
            )
        prev_line = line if line.strip() else ""

    if not stats.get("h1") and not frontmatter.get("title") and body.strip():
        findings.append(
            Finding(
                "H1_MISSING",
                "advisory",
                1,
                "neither frontmatter 'title' nor a level-1 heading; the filename becomes the title",
                "Set frontmatter 'title' or start the document with a single '# title' line.",
            )
        )

    errors = [f for f in findings if f.level == "error"]
    counts: Counter[str] = Counter(f.code for f in findings)
    capped: list[Finding] = []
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
        "findingsTruncated": sum(counts.values()) - sum(
            1 for f in capped
        ) if len(capped) < sum(counts.values()) else 0,
        "findings": [asdict(f) for f in capped],
        "frontmatter": frontmatter,
        "config": config,
        "projectConfig": str(config_path) if config_path else None,
        "stats": stats,
    }


def _split_frontmatter(text: str, findings: list[Finding]) -> tuple[dict, str, int]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text, 0
    raw, body = match.group(1), text[match.end() :]
    # The body's first line follows the closing ---, so the offset is the two
    # marker lines plus the lines of YAML between them. raw holds no trailing
    # newline, so "a: 1\nb: 2" is two lines and counts one: add one for it.
    base = raw.count("\n") + 3
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as error:
        findings.append(
            Finding(
                "FRONTMATTER_PARSE",
                "error",
                1,
                f"frontmatter is not valid YAML: {getattr(error, 'problem', error)}",
                "Fix the YAML between the --- markers.",
            )
        )
        return {}, body, base
    if data is None:
        return {}, body, base
    if not isinstance(data, dict):
        findings.append(
            Finding(
                "FRONTMATTER_NOT_MAPPING",
                "error",
                1,
                "frontmatter must be a YAML mapping of keys",
                "Use 'key: value' lines.",
            )
        )
        return {}, body, base
    return data, body, base


def _check_frontmatter(frontmatter: dict, findings: list[Finding]) -> None:
    # A name Typst does not know is not passed through: it would fail the whole
    # document with "unknown style". bib_style falls back to the default instead,
    # so without this check a typo would silently change every citation.
    for key, options in (("pagination", ("normal", "balanced")),
                         ("longImages", ("fit", "split")),
                         ("imageLayout", ("adaptive", "single", "auto", "pairs")),
                         ("bibStyle", BIB_STYLES)):
        if isinstance(frontmatter.get(key), str) and frontmatter[key] not in options:
            if key == "bibStyle":
                findings.append(Finding("LAYOUT_OPTION", "error", 1,
                                        f"Invalid {key} value.",
                                        "Choose one of: " + ", ".join(BIB_STYLES)
                                        + ". Omit the key for the default style."))
                continue
            findings.append(Finding("LAYOUT_OPTION", "error", 1,
                                    f"Invalid {key} value.", "Choose " + ", ".join(options) + "."))
    for key, value in frontmatter.items():
        spec = KNOWN_FRONTMATTER.get(key)
        if spec is None:
            findings.append(
                Finding(
                    "UNKNOWN_FRONTMATTER_KEY",
                    "advisory",
                    1,
                    f"unknown frontmatter key '{key}'",
                    "Known keys: " + ", ".join(sorted(KNOWN_FRONTMATTER)) + ".",
                )
            )
            continue
        checks = {
            "str": lambda v: isinstance(v, str) and v != "",
            "str|list": lambda v: isinstance(v, (str, list)),
            "str|date": lambda v: isinstance(v, (str, datetime.date, datetime.datetime)),
            "bool": lambda v: isinstance(v, bool),
            "map": lambda v: isinstance(v, dict),
            "list": lambda v: isinstance(v, list),
        }
        if not checks[spec](value):
            findings.append(
                Finding(
                    "FRONTMATTER_TYPE",
                    "error",
                    1,
                    f"frontmatter key '{key}' must be {spec}",
                    "",
                )
            )
    notes = frontmatter.get("authorNotes")
    if isinstance(notes, dict) and frontmatter.get("author"):
        raw_authors = frontmatter["author"]
        if isinstance(raw_authors, str):
            known_names = {part.strip() for part in raw_authors.split(",")}
        elif isinstance(raw_authors, list):
            known_names = {str(part).strip() for part in raw_authors}
        else:
            known_names = set()
        for key in notes:
            if str(key).strip() not in known_names:
                findings.append(
                    Finding(
                        "AUTHOR_NOTE_UNMATCHED",
                        "advisory",
                        1,
                        f"authorNotes key '{key}' matches no author in the author list",
                        "",
                    )
                )
    theme = frontmatter.get("theme")
    if isinstance(theme, str) and theme not in KNOWN_THEMES:
        findings.append(
            Finding(
                "UNKNOWN_THEME",
                "advisory",
                1,
                f"theme '{theme}' is not built in",
                f"Built-in themes: {', '.join(KNOWN_THEMES)}; 'minimal' is used instead.",
            )
        )


def _math_pipes(line: str) -> list[str]:
    """Inline formulas on this line that contain an unescaped pipe.

    Markdown knows nothing about math, so a pipe inside $...$ splits the cell
    there. In a header that leaves it with more cells than its column row, and
    the table silently stops being a table. Only a pipe inside one formula
    counts: the pipe between "| $a$ | $b$ |" separates two cells and sits
    between two different formulas, which is where a looser pattern went wrong.
    """
    found = []
    for match in INLINE_MATH_RE.finditer(line):
        formula = match.group(1)
        if re.search(r"(?<!\\)\|", formula):
            found.append(match.group(0))
    return found


def _cells(line: str) -> list[str]:
    row = TABLE_ROW_RE.match(line)
    inner = row.group(1) if row else line.strip().strip("|")
    # GFM: \| inside a cell is an escaped pipe, not a column separator
    # use a placeholder to protect it before splitting
    inner = inner.replace("\\|", "\x00PIPE\x00")
    cells = inner.split("|")
    return [cell.replace("\x00PIPE\x00", "|") for cell in cells]


def _is_remote(target: str) -> bool:
    return bool(
        re.match(r"^(https?://|mailto:|data:|#)", target, re.IGNORECASE)
    )


def _check_structure(
    body: str, base: int, doc_dir: Path, findings: list[Finding]
) -> dict:
    lines = body.splitlines()
    fence = ""
    fence_line = 0
    fence_info = ""
    mermaid_blocks = 0
    manual_headings = 0
    prev_level = 0
    h1_count = 0
    heading_lines: dict[str, int] = {}
    code_blocks = 0
    code_lines = 0
    images = 0
    tables = 0
    words_latin = 0
    chars_cjk = 0
    table_header_cells = 0
    in_table = False

    for index, line in enumerate(lines, start=1):
        lineno = base + index
        if fence:
            code_lines += 1
            if len(line) > LONG_CODE_LINE:
                findings.append(
                    Finding(
                        "LONG_CODE_LINE",
                        "advisory",
                        lineno,
                        f"code line is {len(line)} characters",
                        f"Wrap or shorten it; over ~{LONG_CODE_LINE} characters the code block overflows.",
                    )
                )
            if line.startswith(fence[:3]):
                fence = ""
                code_blocks += 1
            continue

        fence_match = FENCE_RE.match(line)
        if fence_match:
            fence = fence_match.group(1)[:3]
            fence_info = (fence_match.group(2) or "").lower()
            fence_line = lineno
            if fence_info == "mermaid":
                mermaid_blocks += 1
            in_table = False
            continue

        if in_table:
            if "|" in line and line.strip():
                cells = _cells(line)
                if table_header_cells and len(cells) != table_header_cells:
                    findings.append(
                        Finding(
                            "TABLE_COLUMN_MISMATCH",
                            "error",
                            lineno,
                            f"table row has {len(cells)} cells; the header has {table_header_cells}",
                            "Every body row must match the header's column count.",
                        )
                    )
            else:
                in_table = False

        separator = TABLE_SEP_RE.match(line) and "-" in line and "|" in line
        if separator and index >= 2 and "|" in lines[index - 2]:
            header_line = lines[index - 2]
            header_cells = _cells(header_line)
            table_header_cells = len(header_cells)
            stray = _math_pipes(header_line)
            if stray:
                findings.append(
                    Finding(
                        "TABLE_MATH_PIPE",
                        "error",
                        base + index - 1,  # the header sits one line above its column row
                        "table header has a | inside math: " + stray[0],
                        "Markdown splits the cell at that |, so the header no "
                        "longer matches its column row and the table is dropped. "
                        "Write a conditional bar as \\mid, or escape it as \\|.",
                    )
                )
            tables += 1
            in_table = True
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            level, heading_text = len(heading_match.group(1)), heading_match.group(2)
            if level == 1:
                h1_count += 1
            if prev_level and level > prev_level + 1:
                findings.append(
                    Finding(
                        "HEADING_SKIP",
                        "advisory",
                        lineno,
                        f"heading level jumps from {prev_level} to {level}",
                        "Increase one level at a time so the outline stays readable.",
                    )
                )
            prev_level = level
            if re.match(r"^\d+(\.\d+)*[.、\s]", heading_text.strip()):
                manual_headings += 1
            key = re.sub(r"\s+", " ", heading_text.strip().lower())
            if key in heading_lines:
                findings.append(
                    Finding(
                        "DUPLICATE_HEADING",
                        "advisory",
                        lineno,
                        f"heading '{heading_text.strip()[:40]}' repeats line {heading_lines[key]}",
                        "Give sections distinct titles.",
                    )
                )
            else:
                heading_lines[key] = lineno
            continue

        for image_match in IMAGE_RE.finditer(line):
            images += 1
            target = image_match.group(1)
            # absolute paths (Windows/Unix) are checked directly
            if re.match(r"^(?:[A-Za-z]:[\\/]|/)", target):
                if not local_image_path(doc_dir, target.replace("\\", "/")).is_file():
                    findings.append(
                        Finding(
                            "MISSING_IMAGE",
                            "error",
                            lineno,
                            f"absolute-path image '{target[:60]}' does not exist",
                            "Fix the path or add the file.",
                        )
                    )
                continue
            if _is_remote(target):
                if target.lower().startswith("http"):
                    findings.append(
                        Finding(
                            "REMOTE_IMAGE",
                            "advisory",
                            lineno,
                            f"image '{target[:80]}' is remote",
                            "typeset_document localizes it on the next build (needs network once); failures fall back to Typst fetching it at compile time.",
                        )
                    )
                continue
            # Resolve ".." segments so validate agrees with typeset, which
            # copies such images into .typeset-assets at build time.
            candidate = local_image_path(doc_dir, target).resolve()
            if not candidate.is_file():
                findings.append(
                    Finding(
                        "MISSING_IMAGE",
                        "error",
                        lineno,
                        f"image '{target}' does not exist next to the document",
                        "Fix the path or add the file.",
                    )
                )
                continue
            suffix = candidate.suffix.lower().lstrip(".")
            if suffix not in SUPPORTED_FORMATS:
                findings.append(
                    Finding(
                        "UNSUPPORTED_IMAGE_FORMAT",
                        "error",
                        lineno,
                        f"image '{target}' uses unsupported format '.{suffix}'",
                        "Typst reads png, jpg, gif, webp, and svg.",
                    )
                )
                continue
            info = probe_image(candidate)
            if info["width"] and info["width"] * 72.0 / 96.0 > TEXT_WIDTH_PT:
                findings.append(
                    Finding(
                        "OVERSIZED_IMAGE",
                        "advisory",
                        lineno,
                        f"image '{target}' is wider than the text area at natural size",
                        "The engine constrains it to the text width; ship a pre-scaled file for best quality.",
                    )
                )
        for link_match in LINK_RE.finditer(line):
            target = link_match.group(1)
            if not _is_remote(target) and not (doc_dir / target).exists():
                findings.append(
                    Finding(
                        "MISSING_LINK_TARGET",
                        "advisory",
                        lineno,
                        f"link target '{target}' does not exist",
                        "",
                    )
                )
        words_latin += len(re.findall(r"[A-Za-z0-9]+", line))
        chars_cjk += len(re.findall(r"[\u4e00-\u9fff]", line))

    if fence:
        findings.append(
            Finding(
                "UNCLOSED_CODE_FENCE",
                "error",
                fence_line,
                "code fence opened here is never closed",
                f"Close it with a matching '{fence}'.",
            )
        )
    if not body.strip():
        findings.append(
            Finding(
                "EMPTY_DOCUMENT",
                "error",
                1,
                "document has no content",
                "Write content below the frontmatter.",
            )
        )

    return {
        "lines": len(lines),
        "codeBlocks": code_blocks,
        "codeLines": code_lines,
        "mermaidBlocks": mermaid_blocks,
        "tables": tables,
        "images": images,
        "headings": len(heading_lines),
        "h1": h1_count,
        "manualHeadings": manual_headings,
        "wordsLatin": words_latin,
        "charsCjk": chars_cjk,
    }
