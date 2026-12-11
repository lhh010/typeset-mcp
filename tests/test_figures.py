"""Numbered figures and tables: labels, captions, references, real builds."""

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.figures import (
    bind_table_captions,
    convert_figure_refs,
    convert_figures,
)

REPO = Path(__file__).resolve().parents[1]

BS = chr(92)


def _scratch():
    (REPO / ".tmp").mkdir(exist_ok=True)
    return tempfile.TemporaryDirectory(dir=REPO / ".tmp")


def _image_call(alt: str) -> str:
    # The shape md2typst emits, including the escaped attribute block.
    return '#image("a.png", alt: "' + alt + '"){' + BS + '#fig-x}'


class ConvertFiguresTest(unittest.TestCase):
    def test_labelled_image_becomes_a_figure(self):
        out = convert_figures(_image_call("架构图"))
        self.assertTrue(out.startswith("#figure("), out)
        self.assertIn("caption: [架构图]", out)
        self.assertIn("supplement: [图]", out)
        self.assertTrue(out.endswith("<fig-x>"), out)

    def test_inner_call_loses_its_hash(self):
        # Inside figure(...) we are in code mode; a leading # would not compile.
        out = convert_figures(_image_call("c"))
        self.assertIn("#figure(image(", out)
        self.assertNotIn("#figure(#image", out)

    def test_unlabelled_image_is_left_alone(self):
        src = '#image("a.png", alt: "c")'
        self.assertEqual(convert_figures(src), src)

    def test_class_attribute_becomes_kind(self):
        src = '#image("a.png", alt: "c"){' + BS + '#fig-x .wide}'
        self.assertIn('kind: "wide"', convert_figures(src))

    def test_english_supplement(self):
        self.assertIn("supplement: [Figure]", convert_figures(_image_call("c"), "en"))


class BindTableCaptionsTest(unittest.TestCase):
    TABLE = '#table(columns: 2, align: (auto, auto),' + chr(10) + '  table.header([a], [b]),' + chr(10) + '  [1], [2],' + chr(10) + ')'
    CAPTION = ': 实验结果 {' + BS + '#tbl-r}'

    def test_caption_attaches_to_the_table_above(self):
        out = bind_table_captions(self.TABLE + chr(10) + chr(10) + self.CAPTION)
        self.assertIn("#figure(table(", out)  # positional, and no leading #
        self.assertIn("caption: [实验结果]", out)
        self.assertIn("supplement: [表]", out)
        self.assertTrue(out.rstrip().endswith("<tbl-r>"))
        self.assertNotIn(": 实验结果", out)  # the raw caption line is gone

    def test_table_without_caption_is_untouched(self):
        src = self.TABLE + chr(10) + chr(10) + "following paragraph"
        self.assertEqual(bind_table_captions(src), src)

    def test_table_body_brackets_do_not_break_the_wrapper(self):
        # Cells use [..]; the table must be passed positionally, not in [...].
        out = bind_table_captions(self.TABLE + chr(10) + self.CAPTION)
        self.assertNotIn("#figure([#table", out)

    def test_only_the_intended_table_is_wrapped(self):
        two = self.TABLE + chr(10) + chr(10) + self.TABLE + chr(10) + chr(10) + self.CAPTION
        out = bind_table_captions(two)
        self.assertEqual(out.count("#figure("), 1)
        self.assertEqual(out.count("table.header"), 2)


class FigureRefsTest(unittest.TestCase):
    def test_escaped_reference(self):
        src = "如 {{" + BS + "@fig-a}} 所示"
        self.assertEqual(convert_figure_refs(src), "如 #ref(<fig-a>) 所示")

    def test_plain_reference(self):
        self.assertEqual(convert_figure_refs("{{@tbl-b}}"), "#ref(<tbl-b>)")

    def test_bare_at_is_not_a_reference(self):
        # mail handles look identical to bare references and must survive.
        src = "contact someone@example.com"
        self.assertEqual(convert_figure_refs(src), src)


class EndToEndTest(unittest.TestCase):
    """A real build: numbering is resolved by Typst, not by us."""

    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_figures_tables_are_numbered_and_referenced(self):
        from PIL import Image

        with _scratch() as name:
            d = Path(name)
            Image.new("RGB", (240, 140), (20, 60, 120)).save(d / "a.png")
            Image.new("RGB", (240, 140), (120, 60, 20)).save(d / "b.png")
            md = d / "doc.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10)
                + "lang: zh" + chr(10) + "---" + chr(10) + chr(10)
                + "![架构](a.png){#fig-arch}" + chr(10) + chr(10)
                + "如 {{@fig-arch}} 所示。" + chr(10) + chr(10)
                + "| a | b |" + chr(10) + "|---|---|" + chr(10) + "| 1 | 2 |" + chr(10) + chr(10)
                + ": 结果 {#tbl-r}" + chr(10) + chr(10)
                + "见 {{@tbl-r}}。" + chr(10) + chr(10)
                + "![无标签](b.png)" + chr(10),
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            text = " ".join(p.extract_text() or "" for p in PdfReader(receipt["output"]).pages)
            flat = " ".join(text.split())
            self.assertIn("图 1", flat)   # auto number + resolved reference
            self.assertIn("表 1", flat)
            self.assertNotIn("图 2", flat)  # the unlabelled image is not numbered
            self.assertNotIn("{{", flat)   # no raw syntax leaks
