import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pypdf import PdfReader

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.imageresize import batch_optimize, optimize_image
from typeset_mcp.project import typeset_project

from cjkskip import skip_if_no_cjk

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class ImageResizeTest(unittest.TestCase):
    def test_oversized_image_gets_optimized(self):
        from pngutil import make_png
        with scratch() as tmp:
            big = tmp / "big.png"
            big.write_bytes(make_png(2000, 400))
            original_size = big.stat().st_size
            result = optimize_image(big)
            self.assertIsNotNone(result, "2000px image should be optimized")
            self.assertLess(result.stat().st_size, original_size * 0.5)
            result.unlink(missing_ok=True)

    def test_small_image_not_optimized(self):
        from pngutil import make_png
        with scratch() as tmp:
            small = tmp / "small.png"
            small.write_bytes(make_png(200, 100))
            result = optimize_image(small)
            self.assertIsNone(result, "200px image fits, no optimization")


class ThemeAccentTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_accent_color_applied(self):
        with scratch() as tmp:
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\ntitle: 配色\ntheme: report\naccent: green\n---\n\n# 配色\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("#2f6d49", source)

    def test_footer_applied(self):
        with scratch() as tmp:
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\ntitle: 页脚\ntheme: report\nfooter: 内部文档\n---\n\n# 页脚\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("内部文档", source)
            self.assertIn("place(bottom", source)


@skip_if_no_cjk
class ProjectTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_multi_chapter_project(self):
        with scratch() as tmp:
            (tmp / "ch1.md").write_text(
                "---\ntitle: 第一章\n---\n\n# 第一章\n\n## 小节 A\n\n第一章正文。\n\nroot/**chapter**/end\n",
                encoding="utf-8",
            )
            (tmp / "ch2.md").write_text(
                "---\ntitle: 第二章\n---\n\n# 第二章\n\n## 小节 B\n\n第二章正文。\n",
                encoding="utf-8",
            )
            (tmp / "book.yaml").write_text(
                "title: 测试手册\nauthor: 测试组\ntheme: report\nlang: zh\nchapters:\n  - ch1.md\n  - ch2.md\n",
                encoding="utf-8",
            )
            receipt = typeset_project(tmp / "book.yaml")
            self.assertTrue(Path(receipt["output"]).is_file())
            self.assertGreaterEqual(receipt["pages"], 3)
            self.assertEqual(len(receipt["chapters"]), 2)
            reader = PdfReader(receipt["output"])
            self.assertIn("root/chapter/end", "".join(page.extract_text() or "" for page in reader.pages))
            cover = reader.pages[0].extract_text() or ""
            self.assertIn("测试手册", cover)
            outline = reader.pages[1].extract_text() or ""
            self.assertIn("小节 A", outline)
            self.assertIn("小节 B", outline)

    def test_missing_chapter_raises(self):
        with scratch() as tmp:
            (tmp / "book.yaml").write_text(
                "title: 缺章\nchapters:\n  - nope.md\n",
                encoding="utf-8",
            )
            from typeset_mcp.errors import TypesetError
            with self.assertRaises(TypesetError) as ctx:
                typeset_project(tmp / "book.yaml")
            self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
