"""Image probing: format and pixel size from file headers, no dependencies."""

from __future__ import annotations

import math
import re
import struct
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

SUPPORTED_FORMATS = {"png", "jpg", "jpeg", "gif", "webp", "svg"}


def local_image_path(base: Path, target: str) -> Path:
    """Use the same one-pass URL decoding and literal fallback as the renderer."""
    if "%" in target:
        decoded = unquote(target)
        if decoded != target and (base / decoded).is_file():
            return base / decoded
    return base / target


def _sniff_format(data: bytes, fallback: str) -> str:
    """Detect the real image format from magic bytes, not the file extension.

    Screenshot tools often export JPEG data under a .png name; trusting the
    extension then makes the dimensions unreadable.
    """
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return fallback


def probe_image(path: Path) -> dict:
    """Return {"format", "width", "height}; dimensions are None when unknown."""
    fmt = path.suffix.lower().lstrip(".")
    if fmt not in SUPPORTED_FORMATS:
        return {"format": fmt or "?", "width": None, "height": None}
    try:
        # Raster screenshots are probed during validation, planning and
        # rendering. Avoid reading an entire multi-megabyte PNG each time.
        with path.open("rb") as source:
            data = source.read(32)
            fmt = _sniff_format(data, fmt)
            if fmt in ("jpeg", "jpg", "svg"):
                data += source.read()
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


_SVG_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_SVG_LENGTH = re.compile(rf"({_SVG_NUMBER})(px|pt|pc|in|cm|mm|q)?", re.IGNORECASE)
_SVG_PX_PER_UNIT = {
    "": 1, "px": 1, "pt": 96 / 72, "pc": 16, "in": 96,
    "cm": 96 / 2.54, "mm": 96 / 25.4, "q": 96 / 101.6,
}


def _svg_length(value: str) -> float | None:
    match = _SVG_LENGTH.fullmatch(value.strip())
    if match:
        pixels = float(match[1]) * _SVG_PX_PER_UNIT[(match[2] or "").lower()]
        if math.isfinite(pixels) and pixels >= 0:
            return pixels
    return None


def _svg_size(data: bytes) -> tuple[float | None, float | None]:
    try:
        _, root = next(ElementTree.iterparse(BytesIO(data), events=("start",)))
    except (ElementTree.ParseError, StopIteration, LookupError, ValueError):
        return None, None
    if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg"):
        return None, None

    width = _svg_length(root.get("width", ""))
    height = _svg_length(root.get("height", ""))
    if width == 0 or height == 0:
        return None, None
    if width is not None and height is not None:
        return width, height

    # Percentages have no absolute size without a viewport. Use the viewBox
    # as the nominal size, or its aspect ratio if one absolute axis is known.
    parts = re.split(r"\s*,\s*|\s+", root.get("viewBox", "").strip())
    if len(parts) != 4 or not all(re.fullmatch(_SVG_NUMBER, part) for part in parts):
        return None, None
    _, _, box_width, box_height = map(float, parts)
    if not (0 < box_width < math.inf and 0 < box_height < math.inf):
        return None, None
    if width is not None:
        height = width * (box_height / box_width)
    elif height is not None:
        width = height * (box_width / box_height)
    else:
        return box_width, box_height
    if not (0 < width < math.inf and 0 < height < math.inf):
        return None, None
    return width, height
