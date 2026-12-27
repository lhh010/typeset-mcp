"""Bounded local estimates of raster content and printed ink height. No OCR."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops

MAX_PIXELS = 16_000_000
MIN_INK_PT = 5.0  # A visible glyph is usually shorter than its font's em.


@dataclass(frozen=True)
class ImageContent:
    kind: str = "unknown"
    ink_px: float | None = None

    def ink_height(self, points_per_pixel: float) -> float | None:
        return round(self.ink_px * points_per_pixel, 2) if self.ink_px else None


def analyse(image: Image.Image) -> ImageContent:
    """Estimate typical glyph bands on a uniform background, declining noisy scans."""
    width, height = image.size
    if max(width, height) <= 64:
        return ImageContent("icon")
    if width * height > MAX_PIXELS or min(width, height) < 48:
        return ImageContent()
    scale = min(1, 1600 / max(width, height))
    if scale < 1:
        image = image.resize((round(width * scale), round(height * scale)), Image.Resampling.BOX)
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        gray = Image.new("L", image.size, 255)
        gray.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
    else:
        gray = image.convert("L")
    w, h = gray.size
    hist = gray.histogram()
    bg = max(range(256), key=hist.__getitem__)
    flat = sum(hist[max(0, bg - 3):bg + 4]) / (w * h)
    if flat < .35:
        return ImageContent("continuous-tone")
    if flat > .999:
        return ImageContent()
    # Letter strokes produce repeated short bands of horizontal transitions.
    # A long horizontal rule has few transitions, and vertical rules contribute
    # to the baseline, which we subtract before counting bands.
    edges = ImageChops.difference(gray, ImageChops.offset(gray, 1, 0))
    data = edges.point(lambda v: 255 if v >= 48 else 0).tobytes()
    counts = [data.count(255, start, start + w) for start in range(0, len(data), w)]
    baseline = median(counts)
    bands = [len(list(rows)) for active, rows in
             groupby(counts, key=lambda count: count >= max(6, baseline + 5)) if active]
    candidates = [n for n in bands if 5 <= n <= min(80, h * .15)]
    if len(candidates) < 4:
        return ImageContent()
    typical = median(candidates)
    consistent = [n for n in candidates if .68 * typical <= n <= 1.35 * typical]
    if len(consistent) < max(4, len(candidates) * .6):
        return ImageContent()
    # Pale, long horizontal or vertical rules distinguish diagrams from
    # plain text screenshots, including light terminal themes.
    mask = gray.point(lambda v: 255 if abs(v - bg) >= 28 else 0)
    rule = max(mask.resize(s, Image.Resampling.BOX).getextrema()[1]
               for s in ((1, h), (w, 1)))
    kind = "diagram" if bg > 200 and rule > 110 else "text"
    # Ignore incidental toolbar labels in screenshots dominated by a scene.
    # Text consoles have quiet interline gaps and ink throughout the crop.
    if kind == "text" and (baseline > 3 or sum(consistent) < h * .10):
        return ImageContent()
    return ImageContent(kind, round(median(consistent) * height / h, 2))


def inspect_image(path: Path) -> ImageContent:
    try:
        stat = path.stat()
        return _cached(path.resolve(), stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return ImageContent()


@lru_cache(maxsize=256)
def _cached(path, size, modified):
    # Only the classification and height live in the cache, never pixels.
    with Image.open(path, formats=("PNG", "JPEG", "WEBP", "GIF")) as image:
        return analyse(image)
