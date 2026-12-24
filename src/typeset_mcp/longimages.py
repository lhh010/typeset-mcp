"""Read-only sizing and build-time slicing for opt-in scrolling captures."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

from .errors import TypesetError

# Share of the body height that decides how many pieces a capture is cut into.
# The rest is left for the caption line under each piece; a piece is drawn
# unbreakable, so a value too close to 1 pushes the whole piece to the next page
# and wastes more than it saves.
#
# The piece count rounds up, so the value matters most just past a boundary. A
# capture needing 6.06 pieces at 88% was cut into seven, each a ninth shorter,
# and the document gained a page; at 90% six pieces carry it. Measured across
# twelve capture sizes, 90% was never worse than 88% and saved a page in that one
# case, and 90% through 96% all gave the same result.
STRIP_BUDGET = .90


@dataclass(frozen=True)
class StripPlan:
    source: Path
    width: float
    height: float
    count: int


def plan_strips(source: Path, w: float, h: float, width: float, height: float) -> StripPlan | None:
    """All dimensions are points. Reserve space for the label and seam adjustments."""
    fitted = min(w, width)
    full_height = fitted * h / w
    if h < 2 * w or full_height <= height * .96:
        return None
    # Bound one capture to 24 pieces, scaling down unusually long logs.
    budget = height * STRIP_BUDGET
    if full_height > 24 * budget:
        fitted *= 24 * budget / full_height
        full_height = 24 * budget
    count = min(24, math.ceil(full_height / budget))
    return StripPlan(source, fitted, full_height, count)


def _ranges(image: Image.Image, count: int):
    """Prefer whitespace near a balanced cut, overlapping busy seams for context."""
    w, h = image.size
    start = 0
    radius = min(64, h // (count * 20))
    for i in range(1, count):
        target = round(h * i / count)
        band = image.crop((0, target - radius, w, target + radius + 1)).convert("L")
        # Prefer the middle of a quiet run to a one-pixel gap inside a glyph.
        quiet = []
        for row in range(band.height):
            low, high = band.crop((0, row, w, row + 1)).getextrema()
            quiet.append(high - low <= 6)
        choices = []
        run = 0
        for j, blank in enumerate(quiet + [False]):
            if blank:
                run += 1
                continue
            if run >= 3:
                center = j - run // 2
                choices.append((abs(center - radius) - min(run, 12), center))
            run = 0
        if choices:
            end = target + min(choices)[1] - radius
            yield start, end
            start = end
        else:
            pad = min(16, radius)
            yield start, target + pad
            start = target - pad
    yield start, h


def materialize(plan: StripPlan, base: Path) -> list[str]:
    """Only the compiler writes assets. The original is never modified."""
    folder = base / ".typeset-assets"
    try:
        folder.mkdir(exist_ok=True)
        if not folder.resolve().is_relative_to(base.resolve()):
            raise TypesetError("INVALID_PATH", "Image cache must be inside the document directory.")
        with plan.source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()[:24]
            stream.seek(0)
            paths = [folder / f"strip-v2-{digest}-{plan.count}-{i}.png" for i in range(plan.count)]
            if not all(path.is_file() for path in paths):
                with Image.open(stream) as image:
                    if image.width * image.height > 80_000_000:
                        raise TypesetError("IMAGE_TOO_LARGE", "Split captures must be at most 80 megapixels.")
                    for path, (start, end) in zip(paths, _ranges(image, plan.count)):
                        crop = image.crop((0, start, image.width, end))
                        if crop.mode not in ("RGB", "RGBA", "L", "LA"):
                            crop = crop.convert("RGBA")
                        with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                            temp = Path(tmp.name)
                        try:
                            crop.save(temp, format="PNG")
                            temp.replace(path)
                        finally:
                            temp.unlink(missing_ok=True)
        return [path.relative_to(base).as_posix() for path in paths]
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise TypesetError("IMAGE_SPLIT_FAILED", f"Cannot split {plan.source.name}: {exc}") from exc
