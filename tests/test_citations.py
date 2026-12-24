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


class StyleCatalogueTest(unittest.TestCase):
    """Every style the code offers must be a name Typst accepts."""

    def setUp(self):
        import tempfile

        from typeset_mcp.engine import set_cache_dir

        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "refs.bib").write_text(
            "@article{k, title={T}, author={A}, year={2020}}", encoding="utf-8"
        )

    def test_every_offered_style_builds(self):
        # A name Typst does not know fails the whole document, and three such
        # names sat on this list unnoticed because nothing compiled them.
        from typeset_mcp.engine import typeset_markdown
        from typeset_mcp.citations import BIB_STYLES

        self.assertGreaterEqual(len(BIB_STYLES), 3)
        for style in BIB_STYLES:
            with self.subTest(style=style):
                md = self.dir / "doc.md"
                md.write_text(
                    "---\ntitle: t\nlang: zh\ntheme: minimal\nbibStyle: "
                    + style
                    + "\n---\n\nOne [@k].\n\n::: bibliography refs.bib\n:::\n",
                    encoding="utf-8",
                )
                typeset_markdown(md)  # raises COMPILE_FAILED on an unknown name

    def test_the_old_names_that_never_worked_are_gone(self):
        from typeset_mcp.citations import BIB_STYLES

        for name in ("numeric", "author-date", "chicago"):
            self.assertNotIn(name, BIB_STYLES)


class StyleLintTest(unittest.TestCase):
    """An unknown bibStyle is an error before any compiling, not a silent swap."""

    def setUp(self):
        import tempfile

        from typeset_mcp.engine import set_cache_dir

        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _lint(self, style):
        from typeset_mcp.mdlint import validate_markdown

        md = self.dir / "doc.md"
        md.write_text(
            "---\ntitle: t\nbibStyle: " + style + "\n---\n\nOne [@k].\n",
            encoding="utf-8",
        )
        return validate_markdown(md)

    def test_a_name_typst_rejects_is_a_lint_error(self):
        for style in ("numeric", "chicago", "made-up"):
            with self.subTest(style=style):
                result = self._lint(style)
                codes = [f["code"] for f in result["findings"] if f["level"] == "error"]
                self.assertIn("LAYOUT_OPTION", codes)
                self.assertFalse(result["ok"])

    def test_a_real_style_passes(self):
        result = self._lint("chicago-author-date")
        self.assertTrue(result["ok"], result["findings"])

    def test_titles_are_localised(self):
        self.assertIn("参考文献", bibliography_block(Path("r.bib"), "zh", None))
        self.assertIn("References", bibliography_block(Path("r.bib"), "en", None))


if __name__ == "__main__":
    unittest.main()
