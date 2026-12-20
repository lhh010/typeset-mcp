"""cjkSpacing: false keeps CJK text exactly as written.

Typst puts about a quarter of an em between Chinese and a Latin letter or digit,
so a group label written tight comes out with spaces around its number. That is
the convention for prose and stays the default. In short table labels some want
the text as written, and a reader comparing a PDF with its Markdown source sees
the difference at once.

The default must not change, and the rule must precede custom stylesheets so
that they can still override it.
"""

import re
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.project import typeset_project

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
DI = "\u7b2c"          # the character before the number in a group label
ZU = "\u7ec4"          # the character after it
SPACED = re.compile(DI + r"\s\d+\s" + ZU)
TIGHT = re.compile(DI + r"\d+" + ZU)
RULE = "#set text(cjk-latin-spacing: none)"


def _count(pdf):
    spaced = tight = 0
    for page in pdfium.PdfDocument(pdf):
        text = page.get_textpage().get_text_range()
        spaced += len(SPACED.findall(text))
        tight += len(TIGHT.findall(text))
    return spaced, tight


class CjkSpacingTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _build(self, extra, stylesheet=None):
        rows = NL.join("|" + DI + str(n) + ZU + "|\u7528 Box \u7684\u63d0\u4ea4\u8bb0\u5f55 |" + str(n) + "|"
                       for n in (2, 10, 14))
        md = self.dir / "doc.md"
        text = "---" + NL + "title: t" + NL + "lang: zh" + NL + "theme: report" + NL + "style: modern" + NL
        if stylesheet:
            (self.dir / "extra.typ").write_text(stylesheet, encoding="utf-8")
            text += "stylesheet: extra.typ" + NL
        text += extra + "---" + NL + NL + "|\u7ec4\u522b|\u4f18\u52bf|\u5206|" + NL + "|---|---|---|" + NL + rows + NL
        md.write_text(text, encoding="utf-8")
        return typeset_markdown(md)

    def test_the_default_keeps_the_gap(self):
        receipt = self._build("")
        self.assertNotIn(RULE, Path(receipt["typstSource"]).read_text(encoding="utf-8"))
        spaced, tight = _count(receipt["output"])
        self.assertEqual((spaced, tight), (3, 0))

    def test_false_sets_the_text_as_written(self):
        receipt = self._build("cjkSpacing: false" + NL)
        self.assertIn(RULE, Path(receipt["typstSource"]).read_text(encoding="utf-8"))
        spaced, tight = _count(receipt["output"])
        self.assertEqual((spaced, tight), (0, 3))

    def test_true_is_the_same_as_leaving_it_out(self):
        receipt = self._build("cjkSpacing: true" + NL)
        self.assertNotIn(RULE, Path(receipt["typstSource"]).read_text(encoding="utf-8"))
        self.assertEqual(_count(receipt["output"]), (3, 0))

    def test_a_stylesheet_can_still_override_it(self):
        # A stylesheet is the author's last word. The rule must come first.
        receipt = self._build("cjkSpacing: false" + NL, stylesheet="#set text(cjk-latin-spacing: auto)" + NL)
        source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
        self.assertLess(source.index(RULE), source.index("#set text(cjk-latin-spacing: auto)"))
        self.assertEqual(_count(receipt["output"]), (3, 0))

    def test_a_non_boolean_value_is_rejected(self):
        md = self.dir / "bad.md"
        md.write_text("---" + NL + "title: t" + NL + "cjkSpacing: nope" + NL + "---" + NL, encoding="utf-8")
        self.assertFalse(validate_markdown(md)["ok"])

    def test_the_key_works_in_a_book_manifest(self):
        book = self.dir / "book"
        book.mkdir()
        (book / "chapter1.md").write_text("# Ch" + NL + NL + "|" + DI + "2" + ZU + "|a|1|" + NL + "|---|---|---|" + NL, encoding="utf-8")
        manifest = "title: t" + NL + "lang: zh" + NL + "theme: report" + NL + "cjkSpacing: false" + NL + "chapters: [chapter1.md]" + NL
        (book / "book.yaml").write_text(manifest, encoding="utf-8")
        receipt = typeset_project(book / "book.yaml")
        source = next(book.glob("*.project.typ")).read_text(encoding="utf-8")
        self.assertIn(RULE, source)
        self.assertEqual(_count(receipt["output"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
