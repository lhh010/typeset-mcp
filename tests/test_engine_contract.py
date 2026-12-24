"""The Typst behaviour the converter relies on, checked against the engine in use.

The converter is written for Typst 0.15 and says so in several comments: cite
takes one label, place has no span argument, cjk-latin-spacing is auto or none,
and so on. Each of those is an assumption about the engine. If a new Typst is
installed, an assumption can stop holding, and the first sign would be a document
that fails to compile for a reason nobody recognises.

Each test here compiles a few lines of Typst through the real engine and records
what is true now. A Typst release that changes one of them fails the suite by
name, so the change is found here rather than in a user's document. When that
happens, read the release notes, adjust the converter, and update this file.
"""

import unittest
from pathlib import Path

from typeset_mcp.engine import compile_pdf, set_cache_dir

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
Q = chr(34)
PRE = (
    "#set page(width: 200pt, height: 200pt, margin: 4pt)" + NL
    + "#set text(size: 9pt, font: (" + Q + "Times New Roman" + Q + ", " + Q + "Microsoft YaHei" + Q + "))" + NL
)


class EngineContractTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        import tempfile

        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "r.bib").write_text("@article{a, title={T}, author={A}, year={2020}}" + NL, encoding="utf-8")

    def _builds(self, body: str) -> bool:
        """True when the engine compiles these lines without an error."""
        source = self.dir / "probe.typ"
        source.write_text(PRE + body + NL, encoding="utf-8")
        try:
            compile_pdf(source, self.dir / "probe.pdf", root=self.dir)
        except Exception:
            return False
        return True

    def test_cite_takes_exactly_one_label(self):
        # citations.py emits adjacent cites rather than one cite of several keys.
        bib = "#bibliography(" + Q + "r.bib" + Q + ")"
        self.assertTrue(self._builds("#cite(<a>) #cite(<a>) " + bib))
        self.assertFalse(self._builds("#cite(<a>, <a>) " + bib), "cite now accepts several labels")

    def test_cite_has_no_prefix_or_suffix(self):
        # The locator words are set as plain text for this reason.
        bib = "#bibliography(" + Q + "r.bib" + Q + ")"
        self.assertFalse(self._builds("#cite(<a>, prefix: [see]) " + bib), "cite gained a prefix argument")

    def test_place_spans_columns_only_by_floating_and_has_no_span(self):
        # tablewidth.py floats a wide table across both columns with exactly
        # this call: the placement is the first positional argument, and scope
        # is accepted only together with float. There is no span argument, which
        # is why a wide table moves to the top or bottom instead of staying put.
        floated = "#place(top, scope: " + Q + "parent" + Q + ", float: true, clearance: 12pt, rect(width: 10pt, height: 10pt))"
        two_columns = "#set page(columns: 2)" + NL
        self.assertTrue(self._builds(two_columns + floated), "the call that floats a wide table no longer compiles")
        self.assertFalse(self._builds("#place(span: 2, rect(width: 10pt, height: 10pt))"), "place gained a span argument")

    def test_cjk_latin_spacing_is_auto_or_none(self):
        # cjkSpacing: false turns the gap off with none. The set rule needs a
        # line of its own before the text.
        self.assertTrue(self._builds("#set text(cjk-latin-spacing: none)" + NL + "x"))
        self.assertFalse(self._builds("#set text(cjk-latin-spacing: enabled)" + NL + "x"), "enabled is now accepted")

    def test_a_query_result_has_no_before_method(self):
        # The running header filters headings by page number for this reason.
        self.assertTrue(self._builds("#context { let h = query(heading).filter(x => true); h.len() }"))
        before = "#context { query(heading).before(here()) }"
        self.assertFalse(self._builds(before), "a query result gained before()" )

    def test_outline_title_is_an_unoutlined_heading(self):
        # The running header asks for outlined headings only, to leave the
        # contents page out. If Typst made the title an outlined heading,
        # the word Contents would appear on every page of a document with
        # no headings of its own.
        import pypdfium2 as pdfium

        lines = [
            PRE,
            "#outline(title: [Contents])",
            "#context {",
            "  for h in query(heading) {",
            "    text(repr(h.level) + " + Q + "/" + Q + " + repr(h.outlined) + " + Q + "/" + Q + " + repr(h.body) + " + Q + " # " + Q + ")",
            "  }",
            "}",
        ]
        source = self.dir / "outline.typ"
        source.write_text(NL.join(lines) + NL, encoding="utf-8")
        out = self.dir / "outline.pdf"
        compile_pdf(source, out, root=self.dir)
        doc = pdfium.PdfDocument(out)
        text = " ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
        self.assertIn("1/false/[Contents]", text.replace(" ", ""), "the outline title is no longer an unoutlined level-1 heading")


if __name__ == "__main__":
    unittest.main()
