import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pngutil import make_png

from typeset_mcp.imageinfo import probe_image

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class ImageInfoTest(unittest.TestCase):
    def test_png_dimensions(self):
        with scratch() as tmp:
            image = tmp / "x.png"
            image.write_bytes(make_png(640, 480))
            info = probe_image(image)
            self.assertEqual(info["format"], "png")
            self.assertEqual((info["width"], info["height"]), (640, 480))

    def test_svg_dimensions(self):
        with scratch() as tmp:
            image = tmp / "x.svg"
            image.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"></svg>',
                encoding="utf-8",
            )
            info = probe_image(image)
            self.assertEqual(info["format"], "svg")
            self.assertEqual((info["width"], info["height"]), (120, 80))

    def test_unsupported_format_reports_no_dimensions(self):
        with scratch() as tmp:
            image = tmp / "x.bmp"
            image.write_bytes(b"BMfake")
            info = probe_image(image)
            self.assertEqual(info["format"], "bmp")
            self.assertIsNone(info["width"])


if __name__ == "__main__":
    unittest.main()
