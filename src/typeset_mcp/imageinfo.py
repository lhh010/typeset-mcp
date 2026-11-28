"""Image probing: format and pixel size from file headers, no dependencies."""

from __future__ import annotations

import re
import struct
from pathlib import Path

SUPPORTED_FORMATS = {"png", "jpg", "jpeg", "gif", "webp", "svg"}


def probe_image(path: Path) -> dict:
    """Return {"format", "width", "height}; dimensions are None when unknown."""
    fmt = path.suffix.lower().lstrip(".")
    if fmt not in SUPPORTED_FORMATS:
        return {"format": fmt or "?", "width": None, "height": None}
    try:
        data = path.read_bytes()
    except OSError:
        return {"format": fmt, "width": None, "height": None}
    width = height = None
    if fmt == "png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
    elif fmt == "gif" and data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
    elif fmt in ("jpg", "jpeg") and data[:2] == b"\xff\xd8":
        width, height = _jpeg_size(data)
    elif fmt == "webp":
        width, height = _webp_size(data)
    elif fmt == "svg":
        width, height = _svg_size(data)
    return {"format": fmt, "width": width, "height": height}


def _jpeg_size(data: bytes) -> tuple[int | None, int | None]:
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = struct.unpack(">H", data[index + 2 : index + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[index + 5 : index + 9])
            return width, height
        index += 2 + length
    return None, None


def _webp_size(data: bytes) -> tuple[int | None, int | None]:
    if len(data) >= 30 and data[12:16] == b"VP8X":
        return (
            int.from_bytes(data[24:27], "little") + 1,
            int.from_bytes(data[27:30], "little") + 1,
        )
    if len(data) >= 30 and data[12:16] == b"VP8 ":
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if len(data) >= 25 and data[12:16] == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None, None


def _svg_size(data: bytes) -> tuple[int | None, int | None]:
    head = data[:2048].decode("utf-8", "ignore")
    width_match = re.search(r'\bwidth="([\d.]+)', head)
    height_match = re.search(r'\bheight="([\d.]+)', head)
    if width_match and height_match:
        return int(float(width_match.group(1))), int(float(height_match.group(1)))
    view_box = re.search(r'viewBox="([\d.\-\s]+)"', head)
    if view_box:
        parts = view_box.group(1).split()
        if len(parts) == 4:
            return int(float(parts[2])), int(float(parts[3]))
    return None, None
