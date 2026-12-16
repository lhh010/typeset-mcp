"""An image whose extension lies about its format must still build.

Typst decodes by extension. Many tools write JPEG data into ".png" files, and
such a file fails with "Invalid PNG signature" unless it is served under its
real extension. Files outside the document directory were already copied with
the right name; files inside it were referenced as they were and failed.
"""

import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.imageinfo import probe_image

REPO = Path(__file__).resolve().parents[1]


class MislabelledImageTest(unittest.TestCase):
    """Screenshots saved as JPEG data under ".png" names."""

    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for index in range(4):
            shot = self.dir / f"shot-{index}.png"
            Image.new("RGB", (1707, 1019), (20 * index, 40, 60)).save(shot, format="JPEG")
            # The premise of the test: the name says PNG, the bytes say JPEG.
            self.assertEqual("jpeg", probe_image(shot)["format"])

    def _document(self, layout, labelled):
        images = ""
        for index in range(4):
            images += f"![Shot {index}](shot-{index}.png)"
            images += f"{{#fig-{index}}}" if labelled else ""
            images += "\n\n"
        md = self.dir / "doc.md"
        md.write_text(
            "---\ntitle: t\nlang: zh\ntheme: report\n"
            f"imageLayout: {layout}\n---\n\n{images}",
            encoding="utf-8",
        )
        return md

    def test_builds_under_every_layout(self):
        for layout in ["adaptive", "auto", "pairs", "single"]:
            for labelled in [False, True]:
                with self.subTest(layout=layout, labelled=labelled):
                    receipt = typeset_markdown(self._document(layout, labelled))
                    self.assertTrue(Path(receipt["output"]).is_file())

    def test_images_are_served_as_jpeg(self):
        receipt = typeset_markdown(self._document("adaptive", labelled=True))
        typst = Path(receipt["typstSource"]).read_text(encoding="utf-8")
        referenced = re.findall(r'image\(\s*"([^"]+)"', typst)
        self.assertEqual(len(referenced), 4)
        for path in referenced:
            self.assertTrue(path.endswith(".jpg"), f"{path} is still served under a false name")

    def test_originals_are_untouched(self):
        # Optimised copies ("shot-0.opt.png") may be written beside the originals;
        # the originals themselves must keep their name and their bytes.
        names = [f"shot-{i}.png" for i in range(4)]
        before = {name: (self.dir / name).read_bytes() for name in names}
        typeset_markdown(self._document("adaptive", labelled=False))
        after = {name: (self.dir / name).read_bytes() for name in names}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
