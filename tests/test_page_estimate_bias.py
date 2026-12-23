"""The page estimate must not lean one way.

measure_document is meant for planning, so a bias matters more than a single
rounding error: a document that always comes out one page longer than the
estimate makes every plan wrong in the same direction. The classic style did
exactly that. Its line pitch was set at 1.46 times the body size, while 1.55 to
1.80 all agreed with real builds; at six lengths the estimate summed to three
pages short.

Each style is therefore checked twice: no single document may be off by more
than one page, and the errors across a set of lengths must cancel out. The
second check is the one that catches a lean.
"""

import tempfile
import unittest
from pathlib import Path

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.measure import measure_document

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
PARA = ("\u8fd9\u662f\u4e00\u6bb5\u7528\u6765\u5360\u4f4d\u7684\u6b63\u6587\uff0c\u6bcf\u6bb5\u5927\u7ea6\u4e24\u767e\u5b57\u3002" * 4) + NL + NL

# Lengths that the pitch constant was chosen from, so a lean shows up as a sum.
LENGTHS = (12, 20, 30, 45, 60, 80)
STYLES = {
    "classic": "theme: report",
    "styled": "theme: report" + NL + "style: modern",
    "paper": "theme: academic" + NL + "abstract: " + "\u6458\u8981\u3002" * 30,
}


class PageEstimateBiasTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _pair(self, style, count):
        md = self.dir / ("%s-%d.md" % (style, count))
        md.write_text(
            "---" + NL + "title: t" + NL + "lang: zh" + NL + STYLES[style] + NL + "---" + NL + NL + PARA * count,
            encoding="utf-8",
        )
        estimate = measure_document(md)["estimatedPages"]
        actual = typeset_markdown(md)["pages"]
        return estimate, actual

    def test_each_style_is_accurate_and_unbiased(self):
        for style in STYLES:
            with self.subTest(style=style):
                errors = []
                for count in LENGTHS:
                    estimate, actual = self._pair(style, count)
                    self.assertLessEqual(
                        abs(actual - estimate), 1,
                        f"{style} at {count} paragraphs: estimated {estimate}, built {actual}",
                    )
                    errors.append(actual - estimate)
                # A lean in one direction is the failure this guards against.
                self.assertLessEqual(
                    abs(sum(errors)), 1,
                    f"{style} leans: per-length errors {errors}",
                )


if __name__ == "__main__":
    unittest.main()
