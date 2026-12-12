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

    def test_continuation_includes_displaced_page_only(self):
        from pypdf import PdfWriter

        with scratch() as root:
            pdf = root / "long.pdf"
            writer = PdfWriter()
            for _ in range(25):
                writer.add_blank_page(width=72, height=72)
            writer.write(pdf)
            first = render_pages(pdf, dpi=24)
            self.assertEqual([p["page"] for p in first["pages"]], [*range(1, 24), 25])
            self.assertEqual(first["omitted"], 1)
            self.assertEqual(first["unrenderedPages"], [24])
            rest = render_pages(pdf, pages=first["unrenderedPages"], dpi=24)
            self.assertEqual([p["page"] for p in rest["pages"]], [24])
            self.assertEqual(rest["unrenderedPages"], [])

    def test_renders_selected_pages(self):
        receipt = render_pages(Path(self.receipt["output"]), pages=[1])
        self.assertEqual(len(receipt["pages"]), 1)
        self.assertEqual(receipt["pages"][0]["page"], 1)
        self.assertIn("page-1.png", receipt["pages"][0]["file"])

    def test_numbered_contact_sheet_for_sparse_selection(self):
        from PIL import Image

        pdf = Path(self.receipt["output"])
        receipt = render_pages(pdf, pages=[3, 1, 3], dpi=55, contact_sheet=True)
        sheet = receipt["contactSheet"]
        self.assertEqual(sheet["pages"], [1, 3])
        self.assertEqual(sheet["columns"], 2)
        with Image.open(sheet["file"]) as image:
            self.assertEqual(image.size, (sheet["width"], sheet["height"]))
        self.assertTrue(all(Path(p["file"]).is_file() for p in receipt["pages"]))
        self.assertNotIn("contactSheet", render_pages(pdf, pages=[1], dpi=55))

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
