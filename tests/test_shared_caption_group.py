"""A run of images closed by a labelled one is one numbered figure.

The authoring guide asks for the first alt texts to be left empty and the
common caption and label to be put on the last image. Under imageLayout
pairs/auto the label survived parsing as a trailing Text node, so the closing
image looked like mixed content: it was cut out of the run, the run before it
was flushed without a caption, and the caption ended up on one image alone,
often on the next page and describing positions that no longer matched.
"""

import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]


class SharedCaptionGroupTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        # Four landscape screenshots of one size, as a lab report would hold.
        for index in range(4):
            Image.new("RGB", (1707, 1019), (30 * index, 60, 90)).save(self.dir / f"shot-{index}.png")

    def _build(self, layout):
        closing = "![Four observations (top-left: A; top-right: B; bottom-left: C; bottom-right: D)](shot-3.png){#fig-set}"
        body = "\n\n".join(["![](shot-0.png)", "![](shot-1.png)", "![](shot-2.png)", closing])
        md = self.dir / f"doc-{layout}.md"
        md.write_text(
            "---\ntitle: t\nlang: zh\ntheme: report\n"
            f"imageLayout: {layout}\n---\n\n{body}\n\nAs {{@fig-set}} shows, A and B differ.\n",
            encoding="utf-8",
        )
        return md

    def _typst(self, layout):
        receipt = typeset_markdown(self._build(layout))
        # A build that completes proves the reference resolved.
        self.assertTrue(Path(receipt["output"]).is_file())
        return Path(receipt["typstSource"]).read_text(encoding="utf-8")

    def test_all_four_images_form_one_grid(self):
        for layout in ["pairs", "auto"]:
            with self.subTest(layout=layout):
                typst = self._typst(layout)
                columns = re.findall(r"#grid\(columns: \(([^)]*)\)", typst)
                per_row = [c.count("pt") for c in columns]
                self.assertEqual(sum(per_row), 4, f"only {sum(per_row)} of 4 images are in grids")
                self.assertGreater(len(columns), 1, "four wide screenshots should not be one long column")

    def test_the_group_is_one_figure_with_its_label(self):
        for layout in ["pairs", "auto"]:
            with self.subTest(layout=layout):
                typst = self._typst(layout)
                self.assertEqual(len(re.findall(r"\)\s*<fig-set>", typst)), 1, "the label must be defined once")
                figure = re.search(r"#figure\(\[\n?#block[\s\S]*?supplement: \[图\]\) <fig-set>", typst)
                self.assertIsNotNone(figure, "the whole grid must be the labelled figure")

    def test_the_shared_caption_is_not_repeated_per_image(self):
        typst = self._typst("pairs")
        # "(4) Four observations" would mean the closing alt text was treated as
        # a note on the fourth image instead of the caption of the whole figure.
        self.assertNotIn("(4) Four observations", typst)
        self.assertEqual(typst.count("caption: [Four observations"), 1)


if __name__ == "__main__":
    unittest.main()

