"""Image optimization: downsample oversized images at typeset time.

Screenshots at 2559px become ~11MB when embedded losslessly. Resizing
to the text-area width at print DPI (200) and re-encoding as JPEG
typically shrinks them 5-10x with no visible quality loss for photos
and screenshots. Line art and text-heavy images stay PNG.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from .errors import TypesetError
from .imageinfo import probe_image
from .layout import BEAMER_TEXT_WIDTH_PT, TEXT_WIDTH_PT

TARGET_DPI = 200
JPEG_THRESHOLD = 0.85  # if JPEG is at least this much smaller, use it


def optimize_image(source: Path, theme: str = "minimal") -> Path | None:
    """Return an optimized sibling (or None if not worth resizing)."""
    info = probe_image(source)
    if not info["width"] or not info["height"]:
        return None
    if info["format"] not in ("png", "jpg", "jpeg"):
        return None  # svg, gif, webp: leave as-is

    text_width = BEAMER_TEXT_WIDTH_PT if theme == "beamer" else TEXT_WIDTH_PT
    target_px = int(text_width / 72.0 * TARGET_DPI)
    natural_width_pt = info["width"] * 72.0 / 96.0

    if natural_width_pt <= text_width * 1.1:
        return None  # already fits, no benefit
    if info["width"] <= target_px:
        return None  # not enough pixels to downsample

    try:
        image = Image.open(source)
        if image.mode == "P":
            image = image.convert("RGB")
        elif image.mode == "RGBA" and info["format"] == "png":
            # flatten alpha onto white for JPEG
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(image, mask=image.split()[3])
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")

        ratio = target_px / info["width"]
        new_size = (target_px, int(info["height"] * ratio))
        resized = image.resize(new_size, Image.LANCZOS)

        # try JPEG
        jpeg_path = source.with_suffix(".opt.jpg")
        resized.save(str(jpeg_path), "JPEG", quality=85, optimize=True)
        jpeg_size = jpeg_path.stat().st_size
        png_path = source.with_suffix(".opt.png")
        resized.save(str(png_path), "PNG", optimize=True)
        png_size = png_path.stat().st_size
        source_size = source.stat().st_size

        if jpeg_size < png_size * JPEG_THRESHOLD and jpeg_size < source_size * 0.5:
            png_path.unlink(missing_ok=True)
            return jpeg_path
        if png_size < source_size * 0.5:
            jpeg_path.unlink(missing_ok=True)
            return png_path

        # neither is worth it
        jpeg_path.unlink(missing_ok=True)
        png_path.unlink(missing_ok=True)
        return None
    except Exception:
        return None


def batch_optimize(directory: Path, theme: str = "minimal") -> list[dict]:
    """Optimize all images in a directory; return a manifest."""
    manifest: list[dict] = []
    for source in sorted(directory.rglob("*.png")) + sorted(directory.rglob("*.jpg")):
        if ".opt." in source.name or source.parent.name == ".typeset-assets":
            continue
        result = optimize_image(source, theme)
        if result is not None:
            manifest.append(
                {
                    "source": source.name,
                    "optimized": result.name,
                    "originalBytes": source.stat().st_size,
                    "optimizedBytes": result.stat().st_size,
                    "savings": f"{100 - result.stat().st_size * 100 // source.stat().st_size}%",
                }
            )
    return manifest
