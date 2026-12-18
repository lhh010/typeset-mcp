"""A no-break space pasted after a comma must not make a list unbreakable.

Text copied from a PDF or a web page often carries U+00A0 where a space was
meant. Between a comma and the next item it is only a separator, but it also
forbids a line break, so a run of code spans joined with a comma and a no-break
space became one unbreakable line. In a real Java textbook one such line ran
125pt past the page edge, and another spread its few leading characters across
the whole width.

Only the ones after a comma are replaced. Elsewhere a no-break space may be
exactly what the author wanted, so it is kept: between a value and its unit,
between CJK and a code span, and anywhere inside code, which is shown as written.
"""

import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from typeset_mcp.engine import set_cache_dir
from typeset_mcp.nbsp import NBSP, loosen_lists
from typeset_mcp.project import typeset_project

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
BT = chr(96)


class LoosenListsTest(unittest.TestCase):
    def test_a_no_break_space_after_a_comma_becomes_a_space(self):
        text = "a: " + BT + "x" + BT + "," + NBSP + BT + "y" + BT + "," + NBSP + BT + "z" + BT
        self.assertEqual(loosen_lists(text), "a: " + BT + "x" + BT + ", " + BT + "y" + BT + ", " + BT + "z" + BT)

    def test_a_no_break_space_elsewhere_is_kept(self):
        for text in ["10" + NBSP + "kg", "\u4f7f\u7528" + BT + "new" + NBSP + "\u5173\u952e\u5b57", "a, b"]:
            with self.subTest(text=text):
                self.assertEqual(loosen_lists(text), text)

    def test_code_is_shown_as_written(self):
        fenced = BT * 3 + NL + "x = [1," + NBSP + "2]" + NL + BT * 3
        inline = "call " + BT + "f(a," + NBSP + "b)" + BT
        double = BT * 2 + "a " + BT + " b," + NBSP + "c" + BT * 2
        tilde = "~~~" + NL + "a," + NBSP + "b" + NL + "~~~"
        for code in [fenced, inline, double, tilde]:
            with self.subTest(code=code):
                self.assertEqual(loosen_lists(code), code)

    def test_prose_after_a_code_block_is_still_loosened(self):
        text = BT * 3 + NL + "a," + NBSP + "b" + NL + BT * 3 + NL + "and c," + NBSP + "d"
        self.assertEqual(loosen_lists(text), BT * 3 + NL + "a," + NBSP + "b" + NL + BT * 3 + NL + "and c, d")


class PastedListBuildsTest(unittest.TestCase):
    """The shape from the textbook: a long run of code spans in a narrow list item.

    It is built as a book, because that is where the line overflows. As a single
    document the same list sits well inside the page, so a test built that way
    passes with or without the fix and guards nothing.
    """

    NAMES = ["InputStream", "OutputStream", "FileInputStream", "FileOutputStream",
             "DataInputStream", "DataOutputStream", "ObjectInputStream", "ObjectOutputStream"]

    def test_a_pasted_list_no_longer_runs_off_the_page(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)

        item = "\u4e8c\u8fdb\u5236 I/O\uff1a" + ("," + NBSP).join(BT + n + BT for n in self.NAMES)
        body = "# Chapter" + NL + NL + "- **\u91cd\u70b9:**" + NL + "  - " + item + "\u3002" + NL
        (folder / "chapter1.md").write_text(body, encoding="utf-8")
        (folder / "book.yaml").write_text(
            "title: t" + NL + "lang: zh" + NL + "theme: report" + NL
            + "headingNumbering: false" + NL + "chapters: [chapter1.md]" + NL,
            encoding="utf-8",
        )
        document = pdfium.PdfDocument(typeset_project(folder / "book.yaml")["output"])

        # The right edge of the rightmost glyph on any page. Without the fix the
        # list reaches 721pt on a 595pt page, 125pt past the page edge.
        rightmost, width = 0.0, 0.0
        for page in document:
            width = float(page.get_size()[0])
            text_page = page.get_textpage()
            for index in range(text_page.count_chars()):
                try:
                    _left, _bottom, right, _top = text_page.get_charbox(index)
                except Exception:
                    continue
                if text_page.get_text_range(index, 1).strip():
                    rightmost = max(rightmost, right)
        self.assertLess(rightmost, width - 40, f"text reaches {rightmost:.1f}pt of a {width:.0f}pt page")


if __name__ == "__main__":
    unittest.main()
