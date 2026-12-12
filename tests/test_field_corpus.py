"""Build synthetic field shapes and check what reaches the PDF."""

import re
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader

from cjkskip import skip_if_no_cjk
from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import convert_markdown_body
from typeset_mcp.tablewidth import constrain_wide_tables

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "tests" / "fixtures" / "corpus"


class FieldCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        set_cache_dir(REPO / ".typst" / "cache")
        scratch = REPO / ".tmp"
        scratch.mkdir(exist_ok=True)
        holder = tempfile.TemporaryDirectory(dir=scratch)
        cls.addClassCleanup(holder.cleanup)
        cls.root = Path(holder.name)
        cls.builds = {}
        for name in ("identifiers", "comparison"):
            md = cls.root / f"{name}.md"
            md.write_bytes((CORPUS / md.name).read_bytes())
            receipt = typeset_markdown(md)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            cls.builds[name] = source, receipt["output"]

    def test_short_columns_leave_room_for_the_identifier(self):
        source, pdf = self.builds["identifiers"]
        self.assertIn("columns: (auto, auto, 1fr), align: (right, center, left)", source)
        self.assertIn("columns: (auto, 1fr)", source)
        with pdfium.PdfDocument(pdf) as document:
            page = document[0]
            text = page.get_textpage()
            start, _ = text.search("ALPHA").get_next()
            # With equal thirds the value starts beyond the midpoint.
            self.assertLess(text.get_charbox(start)[0], page.get_width() * 0.4)

    def test_captioned_table_and_adjacent_link_table(self):
        source, _ = self.builds["comparison"]
        self.assertIn("#figure(table(columns: (1fr, auto, 1fr)", source)
        self.assertIn("#table(columns: 2,", source)
        self.assertIn("#table(columns: (auto, 1fr, 1fr, 1fr)", source)

    def test_table_only_math_imports_mitex_once(self):
        for head, body in (("$x$", "1"), ("x", "$x+1$"), ("$x$", "$x+1$")):
            with self.subTest(head=head, body=body):
                source = convert_markdown_body(f"| ID | {head} |\n|---|---|\n| A | {body} |\n")
                self.assertEqual(source.count('#import "@preview/mitex:'), 1)
                self.assertIn("#mi(", source)

    def test_glyphs_stay_inside_both_margins(self):
        for name, (_, pdf) in self.builds.items():
            with self.subTest(name=name), pdfium.PdfDocument(pdf) as document:
                self.assertEqual(len(document), 1)
                page = document[0]
                text = page.get_textpage()
                # A4 minimal has 62pt horizontal margins. Allow glyph overhang.
                for i in range(text.count_chars()):
                    left, _, right, _ = text.get_charbox(i)
                    if right > left:
                        self.assertGreaterEqual(left, 59)
                        self.assertLessEqual(right, page.get_width() - 59)

    def test_long_tokens_survive_wrapping_and_escaping(self):
        for name, (_, pdf) in self.builds.items():
            md = (CORPUS / f"{name}.md").read_text(encoding="utf-8")
            tokens = re.findall(r"[A-Za-z0-9_]{28,}", md)
            self.assertEqual(len(tokens), 2)
            text = "".join(PdfReader(pdf).pages[0].extract_text().split())
            for token in tokens:
                self.assertIn(token, text)

    @skip_if_no_cjk
    def test_adjacent_cjk_latin_digits_and_code(self):
        source, pdf = self.builds["identifiers"]
        sentence = "第3批样本在LakeView2中通过API校验，共12条。"
        self.assertIn(sentence, source)
        text = PdfReader(pdf).pages[0].extract_text()
        self.assertIn(sentence, "".join(text.split()))
        self.assertTrue(any("采集点A的site_tag_v2与样本B一致" in "".join(line.split())
                            for line in text.splitlines()), text)

    @skip_if_no_cjk
    def test_cjk_boundaries_have_one_automatic_gap(self):
        _, pdf = self.builds["identifiers"]
        with pdfium.PdfDocument(pdf) as document:
            page = document[0]
            text = page.get_textpage()
            for before, after in (("第", "3"), ("3", "批"), ("在", "LakeView2"),
                                  ("LakeView2", "中"), ("过", "API"), ("API", "校")):
                with self.subTest(before=before, after=after):
                    start, length = text.search(before).get_next()
                    end, _ = text.search(after).get_next()
                    right = text.get_charbox(start + length - 1, loose=True)[2]
                    left = text.get_charbox(end, loose=True)[0]
                    # Typst adds a quarter em at a 10.5pt text size.
                    self.assertAlmostEqual(left - right, 10.5 / 4, delta=0.8)

    def test_repeated_header_and_row_order_across_pages(self):
        md = self.root / "long.md"
        rows = [f"| Row{i:02} | values_series_group_lake_samples_revision_{i:02} |"
                for i in range(89)]
        md.write_text("---\nstyle: modern\n---\n\n| Entry | Data |\n|---|---|\n"
                      + "\n".join(rows) + "\n", encoding="utf-8")
        pages = PdfReader(typeset_markdown(md)["output"]).pages
        self.assertGreater(len(pages), 1)
        seen = []
        for page in pages:
            text = page.extract_text()
            self.assertIn("Entry", text)
            seen.extend(re.findall(r"Row(\d+)", text))
        self.assertEqual(list(map(int, seen)), list(range(len(rows))))

    def test_literal_examples_and_explicit_tracks_are_untouched(self):
        example = "#table(columns: 2, [one], [" + "a" * 40 + "])"
        literal = "```typst\n" + example + "\n```\n"
        explicit = example.replace("columns: 2", "columns: (40pt, 1fr)")
        self.assertEqual(constrain_wide_tables(literal + explicit), literal + explicit)

    def test_nested_label_and_long_prose_share_space(self):
        table = ('#table(columns: 3, [`]`], [#link("a]b")[' + "z" * 40
                 + ']], [这是一段可以自然换行的长文本说明。])')
        self.assertIn("columns: (auto, 1fr, 1fr)", constrain_wide_tables(table))
