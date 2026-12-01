import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.errors import TypesetError
from typeset_mcp.render import render_pages

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class RenderPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        set_cache_dir(REPO / ".typst" / "cache")
        SCRATCH.mkdir(exist_ok=True)
        holder = tempfile.TemporaryDirectory(dir=SCRATCH)
        cls.addClassCleanup(holder.cleanup)
        directory = Path(holder.name)
        markdown = directory / "doc.md"
        markdown.write_text(
            (FIXTURES / "report.md").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        cls.receipt = typeset_markdown(markdown)

    def test_renders_all_pages(self):
        receipt = render_pages(Path(self.receipt["output"]))
        self.assertEqual(receipt["totalPages"], self.receipt["pages"])
        self.assertTrue(receipt["pages"])
        for entry in receipt["pages"]:
            self.assertTrue(Path(entry["file"]).is_file(), entry["file"])
            self.assertGreater(entry["width"], 0)
            self.assertGreater(entry["bytes"], 0)

    def test_empty_pages_list_renders_all(self):
        receipt = render_pages(Path(self.receipt["output"]), pages=[])
        self.assertEqual(len(receipt["pages"]), receipt["totalPages"])

    def test_renders_selected_pages(self):
        receipt = render_pages(Path(self.receipt["output"]), pages=[1])
        self.assertEqual(len(receipt["pages"]), 1)
        self.assertEqual(receipt["pages"][0]["page"], 1)
        self.assertIn("page-1.png", receipt["pages"][0]["file"])

    def test_invalid_page_raises(self):
        with self.assertRaises(TypesetError) as context:
            render_pages(Path(self.receipt["output"]), pages=[99])
        self.assertEqual(context.exception.code, "INVALID_PAGE")

    def test_missing_file_raises(self):
        with self.assertRaises(TypesetError) as context:
            render_pages(Path("no-such.pdf"))
        self.assertEqual(context.exception.code, "FILE_NOT_FOUND")

    def test_render_error_payload_keeps_pages_field(self):
        import json

        from typeset_mcp.server import render_pages as tool

        result = tool("no-such.pdf", None, 110)
        payload = json.loads(result[0])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload.get("pages"), [])
        self.assertEqual(payload["error"]["code"], "FILE_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
