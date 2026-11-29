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

    def test_blocked_url_is_dropped(self):
        with scratch() as tmp:
            markdown = "# t\n\n![secret](http://169.254.169.254/a.png)\n\n正文。\n"
            rewritten, manifest = imagefetch.localize_images(markdown, tmp)
            self.assertIn("*secret*", rewritten)
            self.assertNotIn("169.254.169.254", rewritten)
            self.assertIsNone(manifest[0]["file"])
            self.assertTrue(manifest[0]["dropped"])
            self.assertIn("blocked", manifest[0]["error"])
            self.assertFalse((tmp / ".typeset-assets").exists())

    def test_too_many_remote_images_are_skipped(self):
        original = imagefetch._fetch
        imagefetch._fetch = lambda url: make_png(4, 4)
        try:
            with scratch() as tmp:
                urls = "\n".join(
                    f"![i{index}](https://example.com/{index}.png)"
                    for index in range(60)
                )
                markdown = "# t\n\n" + urls + "\n"
                _rewritten, manifest = imagefetch.localize_images(markdown, tmp)
                self.assertEqual(len(manifest), 60)
                skipped = [
                    entry for entry in manifest if "skipped" in entry.get("error", "")
                ]
                self.assertEqual(len(skipped), 10)
                written = [entry for entry in manifest if entry.get("file")]
                self.assertEqual(len(written), 50)
        finally:
            imagefetch._fetch = original

    def test_html_disguised_as_svg_is_rejected(self):
        html = b"<!DOCTYPE html><html><body><svg></svg></body></html>"
        self.assertIsNone(imagefetch._extension("https://x/y.svg", html))
        svg = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"></svg>'
        self.assertEqual(imagefetch._extension("https://x/y.svg", svg), ".svg")

    def test_cached_image_is_reused(self):
        original = imagefetch._fetch
        calls = []

        def counted(url):
            calls.append(url)
            return make_png(8, 8)

        imagefetch._fetch = counted
        try:
            with scratch() as tmp:
                markdown = "# t\n\n![pic](https://example.com/pic.png)\n"
                first, manifest_one = imagefetch.localize_images(markdown, tmp)
                second, manifest_two = imagefetch.localize_images(markdown, tmp)
                self.assertEqual(len(calls), 1)
                self.assertEqual(first, second)
                self.assertTrue(manifest_two[0].get("cached"))
                self.assertEqual(
                    manifest_one[0]["file"], manifest_two[0]["file"]
                )
        finally:
            imagefetch._fetch = original


if __name__ == "__main__":
    unittest.main()
