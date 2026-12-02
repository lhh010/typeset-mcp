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

    def test_svg_viewport_dimensions(self):
        cases = [
            ("viewBox='0,0,24,24'", (24, 24)),
            ("width='2.54cm' height='36pt'", (96, 48)),
            ("width='50%' height='100%' viewBox='-1 -2 2.4e1 12'", (24, 12)),
            ("width='1in' viewBox='0 0 4 3'", (96, 72)),
            ("height='.5px' viewBox='0 0 4 1'", (2, 0.5)),
            ("width='50%' height='100%'", (None, None)),
            ("viewBox='0 0 -1 24'", (None, None)),
            ("width='0' viewBox='0 0 24 24'", (None, None)),
            ("width='1..5' height='2'", (None, None)),
        ]
        with scratch() as tmp:
            image = tmp / "figure.svg"
            for attributes, expected in cases:
                with self.subTest(attributes=attributes):
                    image.write_text(
                        "<!--" + "x" * 2500 + "-->"
                        f"<svg {attributes}><rect width='240' height='240'/></svg>",
                        encoding="utf-8",
                    )
                    info = probe_image(image)
                    self.assertEqual((info["width"], info["height"]), expected)


if __name__ == "__main__":
    unittest.main()
