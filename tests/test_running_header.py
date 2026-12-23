"""A running header names the chapter a page belongs to.

A long report or book otherwise gives no sign of where a page sits. The header
is opt-in, because it changes the look of every body page, and it is looked up at
layout time rather than counted, so a chapter that spans pages keeps its name
without any bookkeeping.
"""

import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.project import typeset_project

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
BODY = ("\u6b63\u6587\u3002" * 400) + NL + NL
TOP_MARGIN_PT = 2.5 / 2.54 * 72


def _header_text(pdf, page_index):
    """Characters in the top margin, above the body area, read left to right.

    CJK glyph boxes differ slightly in height, so ordering by the top edge
    shuffles the characters; the left edge keeps the reading order.
    """
    page = pdfium.PdfDocument(pdf)[page_index]
    body_top = page.get_size()[1] - TOP_MARGIN_PT
    text_page = page.get_textpage()
    chars = []
    for k in range(text_page.count_chars()):
        try:
            left, _b, _r, top = text_page.get_charbox(k)
        except Exception:
            continue
        char = text_page.get_text_range(k, 1)
        if char.strip() and top > body_top + 10:
            chars.append((round(left, 1), char))
    return "".join(c for _x, c in sorted(chars))


class RunningHeaderTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _build(self, extra):
        md = self.dir / "doc.md"
        md.write_text(NL.join([
            "---", "title: \u62a5\u544a", "lang: zh", "theme: report", extra, "---", "",
            "= \u7b2c\u4e00\u7ae0", "", BODY * 3,
            "= \u7b2c\u4e8c\u7ae0", "", BODY * 3,
        ]) + NL, encoding="utf-8")
        return typeset_markdown(md)["output"]

    def test_the_header_is_absent_unless_asked_for(self):
        pdf = self._build("")
        count = len(pdfium.PdfDocument(pdf))
        for page in range(count):
            self.assertEqual(_header_text(pdf, page), "", f"page {page + 1} carries a header")

    def test_the_header_names_the_current_chapter(self):
        pdf = self._build("runningHeader: true")
        count = len(pdfium.PdfDocument(pdf))
        self.assertGreaterEqual(count, 5, "the fixture should span several pages")
        # The cover keeps its own layout.
        self.assertEqual(_header_text(pdf, 0), "")
        seen = [_header_text(pdf, page) for page in range(1, count)]
        first = [i for i, text in enumerate(seen) if "\u7b2c\u4e00\u7ae0" in text]
        second = [i for i, text in enumerate(seen) if "\u7b2c\u4e8c\u7ae0" in text]
        self.assertTrue(first, "no page names the first chapter")
        self.assertTrue(second, "no page names the second chapter")
        self.assertLess(max(first), min(second), "the chapters are out of order")

    def test_the_contents_page_and_a_document_without_headings_stay_clean(self):
        # The contents page is itself a level-1 heading with outlined false.
        # Counting it put the word Contents in the margin on the contents page
        # and, when a document had no headings at all, on every body page.
        pdf = self._build("runningHeader: true")
        count = len(pdfium.PdfDocument(pdf))
        for page in range(count):
            self.assertNotIn("\u76ee\u5f55", _header_text(pdf, page), f"page {page + 1} shows the contents label")

        plain = self.dir / "plain.md"
        plain.write_text(NL.join([
            "---", "title: \u62a5\u544a", "lang: zh", "theme: report",
            "runningHeader: true", "---", "", BODY * 3,
        ]) + NL, encoding="utf-8")
        bare = typeset_markdown(plain)["output"]
        for page in range(len(pdfium.PdfDocument(bare))):
            self.assertEqual(_header_text(bare, page), "", f"page {page + 1} of a headingless document has a header")

    def test_a_book_carries_the_header_too(self):
        book = self.dir / "book"
        book.mkdir()
        for index, name in enumerate(["\u7b2c\u4e00\u7ae0", "\u7b2c\u4e8c\u7ae0"], start=1):
            (book / ("c%d.md" % index)).write_text("# " + name + NL + NL + BODY * 3, encoding="utf-8")
        (book / "book.yaml").write_text(
            "title: \u4e66" + NL + "lang: zh" + NL + "theme: report" + NL
            + "runningHeader: true" + NL + "chapters: [c1.md, c2.md]" + NL,
            encoding="utf-8",
        )
        pdf = typeset_project(book / "book.yaml")["output"]
        count = len(pdfium.PdfDocument(pdf))
        seen = [_header_text(pdf, page) for page in range(count)]
        self.assertTrue(any("\u7b2c\u4e00\u7ae0" in text for text in seen))
        self.assertTrue(any("\u7b2c\u4e8c\u7ae0" in text for text in seen))


if __name__ == "__main__":
    unittest.main()
