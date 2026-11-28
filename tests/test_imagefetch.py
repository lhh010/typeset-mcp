import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import typeset_mcp.imagefetch as imagefetch
from pngutil import make_png

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class LocalizeImagesTest(unittest.TestCase):
    def test_remote_image_is_downloaded_and_rewritten(self):
        original = imagefetch._fetch
        imagefetch._fetch = lambda url: make_png(32, 16)
        try:
            with scratch() as tmp:
                markdown = "# t\n\n![pic](https://example.com/pic.png)\n"
                rewritten, manifest = imagefetch.localize_images(markdown, tmp)
                self.assertEqual(len(manifest), 1)
                self.assertIsNotNone(manifest[0]["file"])
                self.assertEqual(manifest[0]["bytes"], len(make_png(32, 16)))
                target = tmp / ".typeset-assets" / manifest[0]["file"]
                self.assertTrue(target.is_file())
                self.assertIn(".typeset-assets/", rewritten)
                self.assertIn("![pic](.typeset-assets/", rewritten)
        finally:
            imagefetch._fetch = original

    def test_failed_download_keeps_remote_reference(self):
        original = imagefetch._fetch

        def fail(url):
            raise OSError("offline")

        imagefetch._fetch = fail
        try:
            with scratch() as tmp:
                markdown = "# t\n\n![pic](https://example.com/pic.png)\n"
                rewritten, manifest = imagefetch.localize_images(markdown, tmp)
                self.assertEqual(rewritten, markdown)
                self.assertIsNone(manifest[0]["file"])
                self.assertIn("error", manifest[0])
                self.assertFalse((tmp / ".typeset-assets").exists())
        finally:
            imagefetch._fetch = original


if __name__ == "__main__":
    unittest.main()
