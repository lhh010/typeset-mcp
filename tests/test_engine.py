import base64
import tempfile
import unittest
from pathlib import Path

from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown
from typeset_mcp.errors import TypesetError
from typeset_mcp.mdconvert import markdown_to_typst

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]

# 1x1 transparent PNG.
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class EngineTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_pipeline_builds_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            markdown = Path(tmp) / "doc.md"
            markdown.write_text(
                (FIXTURES / "clean.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            pdf = Path(receipt["output"])
            self.assertTrue(pdf.is_file())
            self.assertGreater(pdf.stat().st_size, 1000)
            self.assertGreaterEqual(receipt["pages"], 1)
            self.assertTrue(Path(receipt["typstSource"]).is_file())

    def test_relative_image_resolves(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "dot.png").write_bytes(PNG_1PX)
            markdown = Path(tmp) / "img.md"
            markdown.write_text(
                "# 带图文档\n\n![一个点](dot.png)\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertTrue(Path(receipt["output"]).is_file())

    def test_validation_blocks_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            markdown = Path(tmp) / "broken.md"
            markdown.write_text(
                (FIXTURES / "broken.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with self.assertRaises(TypesetError) as context:
                typeset_markdown(markdown)
            self.assertEqual(context.exception.code, "VALIDATION_FAILED")
            self.assertIn("validation", context.exception.details)

    def test_markdown_to_typst_prepends_title(self):
        source = markdown_to_typst("正文\n", {"title": "补充标题"})
        self.assertIn("= 补充标题", source)
        self.assertIn("#set page", source)


if __name__ == "__main__":
    unittest.main()
