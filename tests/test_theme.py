import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pypdf import PdfReader

from typeset_mcp.audit import audit_pdf, inspect_pdf
from typeset_mcp.engine import set_cache_dir, typeset_markdown

from cjkskip import skip_if_no_cjk

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


@skip_if_no_cjk
class ThemeTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_report_theme_builds_cover_and_outline(self):
        with scratch() as tmp:
            markdown = tmp / "report.md"
            markdown.write_text(
                (FIXTURES / "report.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertTrue(Path(receipt["output"]).is_file())
            self.assertGreaterEqual(receipt["pages"], 3)

            reader = PdfReader(str(Path(receipt["output"])))
            cover = reader.pages[0].extract_text() or ""
            self.assertIn("深度学习系统年报", cover)
            self.assertIn("2026 年度技术评审", cover)
            self.assertIn("author", cover.lower())

            outline_page = reader.pages[1].extract_text() or ""
            self.assertIn("目录", outline_page)
            self.assertIn("训练基础设施", outline_page)

            body_page = reader.pages[2].extract_text() or ""
            self.assertIn("训练基础设施", body_page)

            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("#outline(", source)
            self.assertNotIn("= 深度学习系统年报", source)

            report = audit_pdf(Path(receipt["output"]))
            errors = [f for f in report["findings"] if f["level"] == "error"]
            self.assertEqual(errors, [])

    def test_beamer_theme_builds_slides(self):
        with scratch() as tmp:
            markdown = tmp / "beamer.md"
            markdown.write_text(
                (FIXTURES / "beamer.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertTrue(Path(receipt["output"]).is_file())
            self.assertGreaterEqual(receipt["pages"], 4)

            reader = PdfReader(str(Path(receipt["output"])))
            first = reader.pages[0]
            self.assertGreater(
                float(first.mediabox.width),
                float(first.mediabox.height),
                "beamer pages must be landscape",
            )
            title = first.extract_text() or ""
            self.assertIn("快速上手指南", title)
            texts = [page.extract_text() or "" for page in reader.pages]
            self.assertIn("第一部分", texts[1])
            self.assertIn("第二部分", texts[2])
            self.assertIn("总结", texts[3])

    def test_report_sections_without_h1_are_promoted(self):
        with scratch() as tmp:
            markdown = tmp / "sections.md"
            markdown.write_text(
                "---\ntitle: 报告标题\ntheme: report\n---\n\n## 系统概览\n\n正文一。\n\n## 运行指标\n\n正文二。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("= 系统概览", source)
            self.assertNotIn("== 系统概览", source)
            body_text = PdfReader(str(Path(receipt["output"]))).pages[2].extract_text() or ""
            self.assertNotIn("0.1", body_text)
            self.assertNotIn("0.2", body_text)

    def test_outline_title_follows_language(self):
        with scratch() as tmp:
            markdown = tmp / "en.md"
            markdown.write_text(
                "---\ntitle: English Report\nlang: en\ntheme: report\n---\n\n# English Report\n\n## Section One\n\nBody.\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("Contents", source)
            self.assertNotIn("[目录]", source)

    def test_document_metadata_is_written(self):
        with scratch() as tmp:
            markdown = tmp / "report.md"
            markdown.write_text(
                (FIXTURES / "report.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            info = inspect_pdf(Path(receipt["output"]))
            self.assertEqual(info["metadata"].get("Title"), "深度学习系统年报")
            self.assertEqual(info["metadata"].get("Author"), "Author Name")


if __name__ == "__main__":
    unittest.main()
