import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageChops

from typeset_mcp.engine import typeset_markdown


class ImageFitTest(unittest.TestCase):
    def test_svg_icon_and_physical_width_in_pdf(self):
        scratch = Path(__file__).resolve().parents[1] / ".tmp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            root = Path(tmp)
            for name, attrs, size, color in [
                ("icon", 'viewBox="0 0 24 24"', "240", "red"),
                ("seal", 'width="1in" height="1in"', "100%", "blue"),
            ]:
                (root / f"{name}.svg").write_text(
                    f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>'
                    f'<rect width="{size}" height="{size}" fill="{color}"/></svg>',
                    encoding="utf-8",
                )
            md = root / "figures.md"
            md.write_text("![icon](icon.svg)\n\n![seal](seal.svg)\n", encoding="utf-8")
            receipt = typeset_markdown(md)
            with pdfium.PdfDocument(receipt["output"]) as doc:
                self.assertEqual(len(doc), 1)
                page = doc[0]
                bitmap = page.render(scale=1)  # one pixel per PDF point
                red, _, blue = bitmap.to_pil().convert("RGB").split()
                for foreground, other, points in [(red, blue, 18), (blue, red, 72)]:
                    mask = ImageChops.subtract(foreground, other).point(
                        lambda value: 255 if value > 128 else 0
                    )
                    bounds = mask.getbbox()
                    self.assertIsNotNone(bounds)
                    left, top, right, bottom = bounds
                    self.assertAlmostEqual(right - left, points, delta=1)
                    self.assertAlmostEqual(bottom - top, points, delta=1)
                bitmap.close()
                page.close()

    def test_drawn_bounds_and_aspect(self):
        scratch = Path(__file__).resolve().parents[1] / ".tmp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            root = Path(tmp)
            for name, size in [("icon", (24, 24)), ("diagram", (300, 2400))]:
                Image.new("RGB", size, "green").save(root / (name + ".png"))
            md = root / "report.md"
            md.write_text(
                "# Figures\n\n![width test](icon.png)\n\n"
                "![label (icon)](icon.png){width=15%} ![pair](icon.png){width=15%}\n\n"
                "![tall](diagram.png){width=100%}\n\n"
                "![bounded](diagram.png){width=24pt height=24pt}\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            widths = []
            positions = []
            with pdfium.PdfDocument(receipt["output"]) as doc:
                for page in doc:
                    for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                        left, bottom, right, top = obj.get_bounds()
                        self.assertGreaterEqual(bottom, 70)
                        self.assertLessEqual(top, page.get_height() - 70)
                        widths.append((right - left, top - bottom))
                        positions.append((left, bottom))
                    page.close()
            self.assertEqual(len(widths), 5)
            self.assertAlmostEqual(widths[0][0], 18, delta=0.1)
            self.assertAlmostEqual(widths[1][0], 0.15 * 470.56, delta=0.1)
            self.assertAlmostEqual(positions[1][1], positions[2][1], delta=0.1)
            self.assertGreater(positions[2][0], positions[1][0] + widths[1][0])
            for w, h in widths[3:]:
                self.assertAlmostEqual(h / w, 8, places=3)
            self.assertLessEqual(widths[-1][1], 24.1)
