"""Labelled figures that are not part of a shared-caption run.

The pairs and auto layouts close a run of images on the one carrying a label.
That path was reached only when other images were already waiting, so under
these two layouts the plainest uses failed to build with "label does not
exist": a single labelled figure, and two labelled figures in a row.
"""

import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]


class StandaloneLabelledFigureTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, colour in [("a.png", (90, 120, 150)), ("b.png", (150, 110, 80))]:
            Image.new("RGB", (1200, 760), colour).save(self.dir / name)

    def _typst(self, layout, body):
        md = self.dir / "doc.md"
        md.write_text(
            "---\ntitle: t\nlang: zh\ntheme: report\n"
            f"imageLayout: {layout}\n---\n\n{body}\n",
            encoding="utf-8",
        )
        receipt = typeset_markdown(md)   # a dangling label is a compile error
        self.assertTrue(Path(receipt["output"]).is_file())
        return Path(receipt["typstSource"]).read_text(encoding="utf-8")

    def test_a_single_labelled_figure_builds_under_pairs_and_auto(self):
        for layout in ["pairs", "auto"]:
            with self.subTest(layout=layout):
                typst = self._typst(layout, "![A caption](a.png){#fig-one}\n\nSee {{@fig-one}}.")
                self.assertEqual(len(re.findall(r"\)\s*<fig-one>", typst)), 1)

    def test_two_labelled_figures_in_a_row_stay_two(self):
        for layout in ["pairs", "auto"]:
            with self.subTest(layout=layout):
                typst = self._typst(
                    layout,
                    "![First](a.png){#fig-p}\n\n![Second](b.png){#fig-q}\n\n{{@fig-p}} and {{@fig-q}}.",
                )
                for label in ["fig-p", "fig-q"]:
                    self.assertEqual(len(re.findall(r"\)\s*<" + label + ">", typst)), 1,
                                     f"{label} must be defined exactly once")
                self.assertIn("caption: [First]", typst)
                self.assertIn("caption: [Second]", typst)

    def test_a_label_followed_by_prose_is_not_a_closing_label(self):
        typst = self._typst("pairs", "![caption](a.png){#fig-x} and then prose")
        self.assertIn("and then prose", typst)


if __name__ == "__main__":
    unittest.main()

