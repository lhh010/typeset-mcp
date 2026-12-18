"""A table too wide for one column of a two-column page spans both of them.

In the academic theme a column is 227pt. Numbers have nowhere to break, so a
table of 8 or more numeric columns cannot be squeezed into it: Typst leaves the
columns at their natural width and they overprint each other. Measured on a real
paper, 7 columns fit and 8 overprint, about 30pt per column either way.

Typst only supports spanning for floating content, so such a table is floated
across the page, as a LaTeX table* is.
"""

import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.layout import PAPER_COLUMN_PT, TEXT_WIDTH_PT

REPO = Path(__file__).resolve().parents[1]

VALUES = ["BCE", "0.00457", "188.9280", "192.4487", "0.48962", "1.2386", "15.2778", "12.3348", "20.4323"]
NAMES = ["VAE + LS", "MGDA-LGN", "AMTL-min", "UPGrad", "MSE + LS"]


def _markdown(columns: int) -> str:
    head = "| Method | " + " | ".join(VALUES[: columns - 1]) + " |"
    rule = "|---|" + "---|" * (columns - 1)
    rows = chr(10).join("| " + n + " | " + " | ".join(VALUES[: columns - 1]) + " |" for n in NAMES)
    prose = "We compare reconstruction objectives on held-out data. " * 30
    return head + chr(10) + rule + chr(10) + rows + chr(10) + chr(10) + prose + chr(10)


def _table_width(pdf: str) -> float:
    """Width of the table's widest row.

    A line of body text reaches across both columns, so only lines that hold a
    table row are measured. They are found by the row label at their start.
    """
    tp = pdfium.PdfDocument(pdf)[0].get_textpage()
    chars = []
    for k in range(tp.count_chars()):
        try:
            left, _bottom, right, top = tp.get_charbox(k)
        except Exception:
            continue
        if tp.get_text_range(k, 1).strip():
            chars.append((top, left, right))
    text = tp.get_text_range()
    row_tops = set()
    for name in NAMES:
        start = 0
        while (found := text.find(name, start)) >= 0:
            try:
                row_tops.add(round(tp.get_charbox(found)[3]))
            except Exception:
                pass
            start = found + 1
    widths = []
    for top in row_tops:
        on_row = [(left, right) for t, left, right in chars if abs(t - top) <= 2]
        if on_row:
            widths.append(max(r for _l, r in on_row) - min(l for l, _r in on_row))
    return max(widths) if widths else 0.0


class WideTableSpansColumnsTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _build(self, columns: int, theme: str = "academic") -> str:
        md = self.dir / ("doc-%s-%d.md" % (theme, columns))
        front = (
            "---" + chr(10) + "title: T" + chr(10) + "author: A" + chr(10) + "lang: en" + chr(10)
            + "theme: " + theme + chr(10) + "abstract: An abstract." + chr(10)
            + "affiliation: A university" + chr(10) + "---" + chr(10) + chr(10)
        )
        md.write_text(front + _markdown(columns), encoding="utf-8")
        receipt = typeset_markdown(md)
        self.assertTrue(Path(receipt["output"]).is_file())
        return receipt["output"]

    def test_a_table_too_wide_for_one_column_spans_the_page(self):
        # 9 columns would get about 26pt each, less than a number needs.
        self.assertGreater(_table_width(self._build(9)), PAPER_COLUMN_PT + 40)

    def test_a_table_that_fits_one_column_is_left_alone(self):
        self.assertLess(_table_width(self._build(7)), PAPER_COLUMN_PT)

    def test_a_single_column_document_never_spans(self):
        # There the column is the whole text area, so there is nothing to span.
        self.assertLessEqual(_table_width(self._build(10, theme="report")), TEXT_WIDTH_PT + 1)


if __name__ == "__main__":
    unittest.main()

