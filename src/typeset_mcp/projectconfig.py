"""Project-level defaults from typeset.yaml, discovered upward from the document.

Keys mirror frontmatter; frontmatter values override config values.
Paths inside the config (stylesheet, buildDir) stay relative to the
document, not the config file, so one config can serve a tree.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .errors import TypesetError
from .workspace import roots

CONFIG_NAMES = ("typeset.yaml", "typeset.yml")
ALLOWED_KEYS = {
    "title",
    "subtitle",
    "author",
    "date",
    "lang",
    "theme",
    "style",
    "accent",
    "fontFamily",
    "footer",
    "headingNumbering",
    "cover",
    "coverImage",
    "course",
    "institution",
    "department",
    "studentId",
    "instructor",
    "reportNo",
    "environment",
    "outline",
    "pageIndex",
    "indexSummaries",
    "indexBacklinks",
    "pageSummaries",
    "cjkSpacing",
    "runningHeader",
    "pagination",
    "imageLayout",
    "longImages",
    "affiliation",
    "numbering",
    "keywords",
    "stylesheet",
    "buildDir",
}


def load_project_config(start: Path) -> tuple[dict, Path | None]:
    """Return (settings, path) from the nearest typeset.yaml up to a root."""
    current = Path(start).resolve()
    stop_at = {root.resolve() for root in roots()}
    while True:
        for name in CONFIG_NAMES:
            candidate = current / name
            if candidate.is_file():
                try:
                    data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
                    raise TypesetError(
                        "PROJECT_CONFIG_INVALID",
                        f"{candidate} is not readable YAML: {error}",
                    ) from error
                if data is None:
                    return {}, candidate
                if not isinstance(data, dict):
                    raise TypesetError(
                        "PROJECT_CONFIG_INVALID",
                        f"{candidate} must be a YAML mapping of keys",
                    )
                known = {
                    key: value for key, value in data.items() if key in ALLOWED_KEYS
                }
                return known, candidate
        if current in stop_at or current.parent == current:
            return {}, None
        current = current.parent
