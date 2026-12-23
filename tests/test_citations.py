"""Citations: [@key] syntax, bibliography resolution, Typst call shapes."""

import unittest
from pathlib import Path

from typeset_mcp.citations import (
    BIB_PLACEHOLDER,
    bib_style,
    bibliography_block,
    convert_citations,
    has_citations,
    resolve_bibliography,
)

REPO = Path(__file__).resolve().parents[1]


class DetectTest(unittest.TestCase):
    def test_detects_single_and_multi_citations(self):
        self.assertTrue(has_citations("see [@knuth1984]"))
        self.assertTrue(has_citations("see [@a; @b]"))

    def test_detects_bibliography_block(self):
        self.assertTrue(has_citations("::: bibliography refs.bib\n:::"))

    def test_plain_brackets_are_not_citations(self):
        # A reference-style link "[text][1]" has no @ and must not count.
        self.assertFalse(has_citations("a [text][1] b"))
        self.assertFalse(has_citations("no cites here [1]"))


class ConvertTest(unittest.TestCase):
    """md2typst escapes "[@k]" to "\\[\\@k\\]"; conversion runs after it."""

    BS = chr(92)

    def test_single_key(self):
        src = "见 " + self.BS + "[" + self.BS + "@knuth1984" + self.BS + "] 所述。"
        self.assertEqual(convert_citations(src), "见 #cite(<knuth1984>) 所述。")

    def test_multiple_keys_become_adjacent_cites(self):
        # Typst 0.15 cite() takes one label only, so keys are emitted separately.
        src = self.BS + "[" + self.BS + "@a; " + self.BS + "@b" + self.BS + "]"
        self.assertEqual(convert_citations(src), "#cite(<a>), #cite(<b>)")

    def test_prefix_and_suffix_become_plain_text(self):
        src = self.BS + "[见 " + self.BS + "@x, 第 3 页" + self.BS + "]"
        out = convert_citations(src)
        self.assertIn("#cite(<x>)", out)
        self.assertIn("见", out)
        self.assertIn("第 3 页", out)
        # No prefix:/suffix: named args: Typst rejects them.
        self.assertNotIn("prefix:", out)
        self.assertNotIn("suffix:", out)

    def test_reference_style_link_is_left_alone(self):
        src = "[脚注][1] and [文字](http://x)"
        self.assertEqual(convert_citations(src), src)

    def test_never_emits_an_empty_cite(self):
        self.assertNotIn("#cite()", convert_citations("[脚注][1] [a][b]"))

    def test_unescaped_form_is_also_handled(self):
        self.assertEqual(convert_citations("见 [@k]"), "见 #cite(<k>)")


class ResolveTest(unittest.TestCase):
    def setUp(self):
        import tempfile

        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "refs.bib").write_text("@book{k, title={T}}", encoding="utf-8")

    def test_block_is_replaced_by_placeholder(self):
        md, bib = resolve_bibliography("x\n::: bibliography refs.bib\n:::\n", self.dir)
        self.assertIn(BIB_PLACEHOLDER, md)
        self.assertNotIn("::: bibliography", md)
        self.assertIsNotNone(bib)

    def test_path_is_root_relative(self):
        # Typst rejects absolute paths (a drive letter is an invalid component).
        _, bib = resolve_bibliography("::: bibliography refs.bib", self.dir)
        self.assertFalse(Path(bib).is_absolute())

    def test_extension_is_optional(self):
        _, bib = resolve_bibliography("::: bibliography refs", self.dir)
        self.assertEqual(Path(bib).as_posix(), "refs.bib")

    def test_missing_file_yields_none(self):
        _, bib = resolve_bibliography("::: bibliography nope.bib", self.dir)
        self.assertIsNone(bib)

    def test_document_without_block_is_untouched(self):
        md = "just text"
        self.assertEqual(resolve_bibliography(md, self.dir), (md, None))


class BlockTest(unittest.TestCase):
    def test_none_path_gives_no_output(self):
        self.assertEqual(bibliography_block(None, "zh", None), "")

    def test_default_style_by_language(self):
        self.assertEqual(bib_style("zh", None), "gb-7714-2015-numeric")
        self.assertEqual(bib_style("en", None), "ieee")

    def test_explicit_style_wins(self):
        self.assertEqual(bib_style("zh", "apa"), "apa")

    def test_unknown_style_falls_back(self):
        self.assertEqual(bib_style("en", "made-up"), "ieee")

    def test_titles_are_localised(self):
        self.assertIn("参考文献", bibliography_block(Path("r.bib"), "zh", None))
        self.assertIn("References", bibliography_block(Path("r.bib"), "en", None))


if __name__ == "__main__":
    unittest.main()
