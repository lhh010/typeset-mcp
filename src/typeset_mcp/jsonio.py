from __future__ import annotations

import json


def json_text(value: object) -> str:
    """Compact JSON with real Unicode; every tool returns this shape."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
