"""Phase 6 features: absolute path images, setext trap, homework theme,
convert_figures, Big delimiter fix, create_project."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pypdf import PdfReader

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import _fix_big_delimiters
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.template import create_project
from typeset_mcp.convertfigs import convert_figures

from cjkskip import skip_if_no_cjk

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class AbsolutePathImageTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_absolute_path_image_compiles(self):
        with scratch() as tmp:
            from pngutil import make_png
            img_dir = tmp / "external"
            img_dir.mkdir()
            img = img_dir / "test_fig.png"
            img.write_bytes(make_png(300, 200))
            abs_path = str(img).replace("\\", "/")
            md = tmp / "doc.md"
            md.write_text(
                "---\ntitle: abs\ntheme: minimal\n---\n\n# abs\n\n![img](" + abs_path + ")\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            self.assertTrue(Path(receipt["output"]).is_file())

    def test_absolute_outside_root_copied_to_assets(self):
        with scratch() as tmp:
            from pngutil import make_png
            img_dir = tmp / "elsewhere"
            img_dir.mkdir()
            img = img_dir / "remote.png"
            img.write_bytes(make_png(200, 100))
            abs_path = str(img).replace("\\", "/")
            md = tmp / "doc.md"
            md.write_text(
                "---\ntitle: ext\n---\n\n# ext\n\n![img](" + abs_path + ")\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            self.assertTrue(Path(receipt["output"]).is_file())


class SetextTrapTest(unittest.TestCase):
    def test_bare_equals_line_triggers_error(self):
        with scratch() as tmp:
            md = tmp / "doc.md"
            md.write_text(
                "---\ntitle: t\n---\n\n# Title\n\nsome paragraph text\n= \n\nMore text.\n",
                encoding="utf-8",
            )
            report = validate_markdown(md)
            self.assertIn("SETEXT_H1_TRAP", report["counts"])


class BigDelimiterTest(unittest.TestCase):
    def test_big_lceil_replaced(self):
        source = "$\\Big\\lceil x \\Big\\rfloor$"
        fixed = _fix_big_delimiters(source)
        self.assertIn("\\left\\lceil", fixed)
        self.assertIn("\\right\\rfloor", fixed)
        self.assertNotIn("\\Big\\lceil", fixed)


@skip_if_no_cjk
class HomeworkThemeTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_homework_theme_compact_layout(self):
        with scratch() as tmp:
            md = tmp / "hw.md"
            md.write_text(
                "---\ntitle: 作业 5\nauthor: 张三\ntheme: homework\nlang: zh\n---\n\n## 题目 1\n\n解题过程。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(md)
            self.assertTrue(Path(receipt["output"]).is_file())
            reader = PdfReader(receipt["output"])
            self.assertLessEqual(len(reader.pages), 2)
            text = reader.pages[0].extract_text() or ""
            self.assertIn("作业 5", text)


class CreateProjectTest(unittest.TestCase):
    def test_homework_template(self):
        with scratch() as tmp:
            project_dir = tmp / "hw"
            result = create_project(project_dir, "homework")
            self.assertTrue((project_dir / "project.yaml").exists())
            self.assertTrue((project_dir / "problems.md").exists())

    def test_unknown_template_raises(self):
        with scratch() as tmp:
            from typeset_mcp.errors import TypesetError
            with self.assertRaises(TypesetError):
                create_project(tmp / "x", "nonexistent")


class ConvertFiguresTest(unittest.TestCase):
    def test_pdf_converted_to_png(self):
        with scratch() as tmp:
            from typeset_mcp.engine import compile_pdf
            set_cache_dir(REPO / ".typst" / "cache")
            source = tmp / "test.typ"
            source.write_text('#set page(width: 100pt, height: 50pt)\nHello', encoding="utf-8")
            pdf = tmp / "test.pdf"
            compile_pdf(source, pdf, root=tmp, package_cache_path=REPO / ".typst" / "cache")
            self.assertTrue(pdf.exists())
            result = convert_figures(tmp, dpi=100)
            self.assertGreaterEqual(result["converted"], 1)
            self.assertTrue((tmp / "test.png").exists())


if __name__ == "__main__":
    unittest.main()