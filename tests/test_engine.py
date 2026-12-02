import base64
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pypdf import PdfReader

from pngutil import make_png

from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown
from typeset_mcp.errors import TypesetError
from typeset_mcp.mdconvert import markdown_to_typst

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    """Project-local scratch dir; never the system TEMP (may be unwritable)."""
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)

# 1x1 transparent PNG.
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class EngineTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_slash_at_strong_boundaries_in_table(self):
        with scratch() as tmp:
            markdown = tmp / "paths.md"
            markdown.write_text(
                "# Paths\n\n| Path | Literal |\n|---|---|\n"
                "| tests/__init__.py | `tests/__init__.py` |\n\n"
                "root/**bold**/end and **/inside/** plus **L**egal.\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("tests/#strong[init];.py", source)
            text = "".join(PdfReader(receipt["output"]).pages[0].extract_text().split())
            for expected in ("tests/init.py", "tests/__init__.py", "root/bold/end", "/inside/", "Legal"):
                self.assertIn(expected, text)

    def test_pipeline_builds_pdf(self):
        with scratch() as tmp:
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
            self.assertEqual(len(receipt["fingerprint"]), 64)

    def test_relative_image_resolves(self):
        with scratch() as tmp:
            (Path(tmp) / "dot.png").write_bytes(PNG_1PX)
            markdown = Path(tmp) / "img.md"
            markdown.write_text(
                "# 带图文档\n\n![一个点](dot.png)\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertTrue(Path(receipt["output"]).is_file())

    def test_validation_blocks_build(self):
        with scratch() as tmp:
            markdown = Path(tmp) / "broken.md"
            markdown.write_text(
                (FIXTURES / "broken.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with self.assertRaises(TypesetError) as context:
                typeset_markdown(markdown)
            self.assertEqual(context.exception.code, "VALIDATION_FAILED")
            self.assertIn("validation", context.exception.details)

    def test_mermaid_diagram_compiles(self):
        with scratch() as tmp:
            markdown = tmp / "diagram.md"
            markdown.write_text(
                "# 流程\n\n```mermaid\ngraph TD\n  A[开始] --> B[结束]\n```\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertTrue(Path(receipt["output"]).is_file())
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("#mermaid(", source)

    def test_wide_image_gets_width_constraint(self):
        with scratch() as tmp:
            (tmp / "wide.png").write_bytes(make_png(1000, 40))
            markdown = tmp / "img.md"
            markdown.write_text(
                "# 宽图\n\n![wide](wide.png)\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("width: 100%", source)
            self.assertTrue(Path(receipt["output"]).is_file())

    def test_compile_failure_propagates(self):
        with scratch() as tmp:
            typ = tmp / "bad.typ"
            typ.write_text(
                '#set page(paper: "a4")\n#undefined-function()\n',
                encoding="utf-8",
            )
            with self.assertRaises(TypesetError) as context:
                compile_pdf(typ, tmp / "bad.pdf")
            self.assertEqual(context.exception.code, "COMPILE_FAILED")
            self.assertIn("undefined", context.exception.message.lower())

    def test_markdown_to_typst_prepends_title(self):
        source = markdown_to_typst("正文\n", {"title": "补充标题"})
        self.assertIn("= 补充标题", source)
        self.assertIn("#set page", source)


if __name__ == "__main__":
    unittest.main()
