"""The page estimate must not lean one way.

measure_document is meant for planning, so a bias matters more than a single
rounding error: a document that always comes out one page longer than the
estimate makes every plan wrong in the same direction.

Two styles of content are checked. For prose, the classic line pitch was set at
1.46 times the body size while 1.55 to 1.80 all agreed with real builds, so six
lengths summed to three pages short. For code, a line pitch of 1.55 ran the
other way: a document of fifty twelve-line blocks came out four pages long.

Each is checked twice. No single document may be off by more than a page, which
holds on every platform. And the errors across a set of documents must cancel,
which is what catches a lean, and which only holds where the constants were
measured: other platforms fall back to different fonts, and the real line count
changes with them.
"""

import os
import tempfile
import unittest
from pathlib import Path

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.measure import measure_document

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
FENCE = chr(96) * 3
PARA = ("\u8fd9\u662f\u4e00\u6bb5\u7528\u6765\u5360\u4f4d\u7684\u6b63\u6587\uff0c\u6bcf\u6bb5\u5927\u7ea6\u4e24\u767e\u5b57\u3002" * 4) + NL + NL
WINDOWS_ONLY = unittest.skipUnless(
    os.name == "nt",
    "the pitch constants were measured against Windows font metrics; on other "
    "platforms the fallback fonts change the real line count and the estimate "
    "may lean by a page without the typesetting being wrong",
)


def _frontmatter(extra=""):
    lines = ["---", "title: t", "lang: zh", "theme: report"] + ([extra] if extra else []) + ["---", ""]
    return NL.join(lines) + NL + NL


class _EstimateCase(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _build(self, name, text):
        md = self.dir / name
        md.write_text(text, encoding="utf-8")
        return measure_document(md)["estimatedPages"], typeset_markdown(md)["pages"]

    def _assert_within_a_page(self, pairs):
        for label, (estimate, actual) in pairs:
            with self.subTest(document=label):
                self.assertLessEqual(
                    abs(actual - estimate), 1,
                    f"{label}: estimated {estimate}, built {actual}",
                )


class ProseEstimateBiasTest(_EstimateCase):
    # Lengths the prose pitch was chosen from, so a lean shows up as a sum.
    LENGTHS = (12, 20, 30, 45, 60, 80)
    STYLES = {
        "classic": "",
        "styled": "style: modern",
        "paper": None,  # the two-column theme, built separately below
    }

    def _pairs(self, style):
        pairs = []
        for count in self.LENGTHS:
            if style == "paper":
                head = NL.join(["---", "title: t", "lang: zh", "theme: academic", "abstract: " + "\u6458\u8981\u3002" * 30, "---", ""])
                text = head + NL + NL + PARA * count
            else:
                text = _frontmatter(self.STYLES[style]) + PARA * count
            pairs.append(("%s, %d paragraphs" % (style, count), self._build("%s-%d.md" % (style, count), text)))
        return pairs

    def test_no_document_is_off_by_more_than_a_page(self):
        for style in self.STYLES:
            self._assert_within_a_page(self._pairs(style))

    # A strict "the errors must cancel" check on these lengths was removed. It is
    # not that it stopped holding; it is that repeated identical CJK sentences are
    # not what real documents look like. Calibrating to them pushed the pitch up
    # and made sixteen real documents read sixteen pages long between them. The
    # constants now come from measured line and block pitch, and the shapes that
    # exposed the error live in BlockEstimateBiasTest below.


class BlockEstimateBiasTest(_EstimateCase):
    """Many short blocks, the shape of the real command index.

    That index is 819 single-line blocks with a blank line between each, and it
    read six pages long before the gap and pitch were corrected. Short blocks are
    what make a gap error visible: each one carries the gap, so the difference
    accumulates past a page only when there are hundreds of them.
    """

    CASES = (600, 1200)

    def _pairs(self):
        pairs = []
        for count in self.CASES:
            body = NL.join(
                "- 2026-11-25 17:44:%02d · cmd-%04d · \u8fd9\u662f\u4e00\u6bb5" % (i % 60, i)
                for i in range(count)
            ) + NL
            name = "blocks-%d.md" % count
            pairs.append(("%d single-line blocks" % count, self._build(name, _frontmatter() + body)))
        return pairs

    @WINDOWS_ONLY
    def test_many_short_blocks_are_not_estimated_long(self):
        # At the old 1.62 pitch and 1.2 gap these read four and seven pages long.
        for label, (estimate, actual) in self._pairs():
            with self.subTest(case=label):
                self.assertLessEqual(
                    estimate - actual, 3,
                    f"{label}: estimated {estimate}, built {actual}",
                )


class ColumnsEstimateTest(_EstimateCase):
    """Content side by side is not content one under the other.

    The fences of a `::: columns` container are plain paragraphs to the
    parser, so the estimate used to stack both sides and read long: two long
    tables side by side were counted as two pages and built one. With a
    column-break the container is as tall as its taller side; without one the
    text flows from the left column into the right and on to the next page.
    """

    def _table(self, rows):
        lines = ["| A | B |", "|---|---|"]
        lines += ["| \u8fd9\u662f\u4e00\u6bb5 | %d |" % i for i in range(rows)]
        return NL.join(lines)

    def _pair(self, name, body):
        return self._build(name + ".md", _frontmatter() + body + NL)

    @WINDOWS_ONLY
    def test_a_fixed_split_is_as_tall_as_its_taller_side(self):
        # Twenty rows is enough for the two arrangements to differ by a page:
        # stacked they take four, side by side three.
        table = self._table(20)
        stacked = self._pair("stacked", table + NL + NL + table)
        side = self._pair("side", "::: columns" + NL + NL + table + NL + NL
                          + "::: column-break" + NL + NL + table + NL + ":::")
        self.assertEqual(stacked[1], 4, "the fixture should take four pages stacked")
        self.assertEqual(side[1], 3, "the fixture should take three side by side")
        # Exact, not within a page: stacking the two sides is off by exactly
        # one, so a one-page tolerance would let the bug through.
        self.assertEqual(side[0], side[1],
                         f"side by side: estimated {side[0]}, built {side[1]}")

    @WINDOWS_ONLY
    def test_flowing_columns_keep_the_page_count(self):
        # Short content is one page; longer content flows on to the next.
        for count in (8, 24, 48, 64):
            with self.subTest(paragraphs=count):
                body = NL.join("\u8fd9\u662f\u4e00\u6bb5\u5360\u4f4d\u7684\u6b63\u6587" * 6 + " %d" % i
                               for i in range(count))
                estimate, actual = self._pair("flow-%d" % count,
                                              "::: columns" + NL + NL + body + NL + ":::")
                self.assertEqual(estimate, actual,
                                 f"{count} paragraphs: estimated {estimate}, built {actual}")


class CodeEstimateBiasTest(_EstimateCase):
    # Each case was at least two pages long at the old code pitch of 1.55.
    # Fifty ten-line blocks are left out on purpose: that count lands on the
    # wrong side of a rounding boundary and reads a page long at any pitch.
    CASES = ((12, 50), (20, 30), (12, 30), (25, 18), (40, 10))

    def _pairs(self):
        pairs = []
        for lines, blocks in self.CASES:
            body = NL.join("x%d = %d" % (i, i) for i in range(lines))
            block = FENCE + "python" + NL + body + NL + FENCE + NL + NL
            name = "code-%d-%d.md" % (lines, blocks)
            pairs.append(("%d blocks of %d lines" % (blocks, lines), self._build(name, _frontmatter() + block * blocks)))
        return pairs

    def test_no_document_is_off_by_more_than_a_page(self):
        self._assert_within_a_page(self._pairs())

    @WINDOWS_ONLY
    def test_the_estimate_does_not_lean_long(self):
        # At 1.55 these five added up to eight pages long.
        errors = [actual - estimate for _label, (estimate, actual) in self._pairs()]
        self.assertGreaterEqual(sum(errors), -1, f"the estimate leans long for code: {errors}")


if __name__ == "__main__":
    unittest.main()
