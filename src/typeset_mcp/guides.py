"""Bundled methodology guides; tools expose them for progressive disclosure."""

from __future__ import annotations

import re
from pathlib import Path

from .errors import TypesetError

GUIDES_DIR = Path(__file__).parent / "data" / "guides"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DESCRIPTION_RE = re.compile(r"<!--\s*description:\s*(.+?)\s*-->")


def list_guides() -> list[dict]:
    guides: list[dict] = []
    for path in sorted(GUIDES_DIR.glob("*.md")):
        first = path.read_text(encoding="utf-8").splitlines() or [""]
        match = DESCRIPTION_RE.match(first[0])
        guides.append(
            {"name": path.stem, "description": match.group(1) if match else ""}
        )
    return guides


def read_guide(name: str) -> str:
    if not NAME_RE.match(name):
        raise TypesetError("GUIDE_NOT_FOUND", f"no guide named '{name}'")
    path = GUIDES_DIR / f"{name}.md"
    if not path.is_file():
        available = ", ".join(g["name"] for g in list_guides())
        raise TypesetError(
            "GUIDE_NOT_FOUND", f"no guide named '{name}' (available: {available})"
        )
    return path.read_text(encoding="utf-8")
