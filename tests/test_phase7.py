"""Phase 7 features: two-column layout, cross-references, new templates."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.columns import convert_columns
from typeset_mcp.xref import convert_references
from typeset_mcp.template import create_project
from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class ConvertColumnsTest(unittest.TestCase):
    def test_beamer_columns_with_break(self):
        source = (
            "::: columns\n"
            "- left item 1\n- left item 2\n\n"
            "::: column-break\n"
            "- right item 1\n- right item 2\n"
            ":::"
        )
        result = convert_columns(source, "beamer")
        self.assertIn("#grid(", result)
        self.assertIn("columns: 2", result)

    def test_flowing_columns_without_break(self):
        source = (
            "::: columns\n"
            "Long text that flows into two columns\n"
            ":::"
        )
        result = convert_columns(source, "report")
        self.assertIn("#columns(count: 2", result)

    def test_no_columns_untouched(self):
        source = "Regular text here."
        result = convert_columns(source, "beamer")
        self.assertEqual(source, result)


class CrossReferenceTest(unittest.TestCase):
    def test_heading_label_conversion(self):
        source = "== Introduction {#intro}\n\nBody"
        result = convert_references(source)
        self.assertIn("<intro>", result)
        self.assertNotIn("{#intro}", result)

    def test_inline_reference_conversion(self):
        source = "See {{@intro}} for details"
        result = convert_references(source)
        self.assertIn("#ref(<intro>)", result)
        self.assertNotIn("{{@intro}}", result)

    def test_no_refs_untouched(self):
        source = "Regular text without refs"
        result = convert_references(source)
        self.assertEqual(source, result)


class NewTemplateTest(unittest.TestCase):
    def test_exam_template(self):
        with scratch() as tmp:
            create_project(tmp / "exam", "exam")
            self.assertTrue((tmp / "exam" / "project.yaml").exists())
            self.assertTrue((tmp / "exam" / "exam.md").exists())

    def test_cheatsheet_template(self):
        with scratch() as tmp:
            create_project(tmp / "sheet", "cheatsheet")
            self.assertTrue((tmp / "sheet" / "project.yaml").exists())
            self.assertTrue((tmp / "sheet" / "sheet.md").exists())


class BeamerColumnsIntegrationTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_two_column_slide_compiles(self):
        with scratch() as tmp:
            md = tmp / "slide.md"
            content = (
                "---\ntitle: Columns Test\ntheme: beamer\nlang: en\n---\n\n"
                "## Slide 1\n\n"
                "::: columns\n"
                "- Point one\n- Point two\n\n"
                "::: column-break\n"
                "- Point three\n- Point four\n"
                ":::\n"
            )
            md.write_text(content, encoding="utf-8")
            receipt = typeset_markdown(md)
            self.assertTrue(Path(receipt["output"]).is_file())


if __name__ == "__main__":
    unittest.main()