"""Round 10 regression: ../ escaping paths and mislabeled image formats."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.imageinfo import probe_image
from typeset_mcp.mdconvert import _constrain_images

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


def _png(path: Path, width: int, height: int) -> None:
    """Write a real PNG without depending on the test-path import of pngutil."""
    from PIL import Image

    Image.new("RGB", (width, height), (200, 30, 30)).save(path, format="PNG")


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class EscapingPathTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_dotdot_path_escaping_root_is_copied_to_assets(self):
        """../images outside the md dir must be copied so Typst can read them."""
        with scratch() as tmp:
            doc_dir = tmp / "sub" / "report"
            doc_dir.mkdir(parents=True)
            img = tmp / "shared" / "fig.png"
            img.parent.mkdir()
            _png(img, 300, 200)

            body = f'#image("../../shared/fig.png", alt: "t")'
            result = _constrain_images(body, doc_dir, "report")
            self.assertIn(".typeset-assets/", result)
            self.assertNotIn("../../shared", result)

    def test_report_with_escaping_images_compiles(self):
        with scratch() as tmp:
            doc_dir = tmp / "report"
            doc_dir.mkdir()
            img = tmp / "materials" / "fig.png"
            img.parent.mkdir()
            _png(img, 300, 200)
            md = doc_dir / "doc.md"
            md.write_text(
                "---\ntitle: t\ntheme: report\n---\n\n# T\n\n![fig](../materials/fig.png)\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            self.assertTrue(Path(receipt["output"]).is_file())


class MislabeledFormatTest(unittest.TestCase):
    def test_jpeg_named_png_is_sniffed_as_jpeg(self):
        """A JPEG stored under a .png name must be recognized by magic bytes."""
        with scratch() as tmp:
            from PIL import Image
            fake = tmp / "screenshot.png"
            Image.new("RGB", (120, 80), (10, 20, 30)).save(fake, format="JPEG")
            info = probe_image(fake)
            self.assertEqual(info["format"], "jpeg")
            self.assertEqual((info["width"], info["height"]), (120, 80))

    def test_jpeg_named_png_embeds_with_correct_extension(self):
        with scratch() as tmp:
            from PIL import Image
            doc_dir = tmp / "report"
            doc_dir.mkdir()
            img = tmp / "materials" / "shot.png"
            img.parent.mkdir()
            Image.new("RGB", (120, 80), (10, 20, 30)).save(img, format="JPEG")
            body = '#image("../materials/shot.png", alt: "t")'
            result = _constrain_images(body, doc_dir, "report")
            self.assertIn(".typeset-assets/", result)
            self.assertIn(".jpg", result)
            self.assertNotIn(".png", result)
            assets = list((doc_dir / ".typeset-assets").glob("*"))
            self.assertEqual(len(assets), 1)
            self.assertEqual(assets[0].suffix, ".jpg")


if __name__ == "__main__":
    unittest.main()
