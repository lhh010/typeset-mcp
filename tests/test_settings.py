import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pngutil import make_png
from pypdf import PdfReader

from typeset_mcp.audit import audit_pdf
from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.errors import TypesetError
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.publish import publish

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class StylesheetTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_stylesheet_is_inlined_and_applied(self):
        with scratch() as tmp:
            (tmp / "style.typ").write_text("#set text(size: 9pt)\n", encoding="utf-8")
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\ntitle: 样式\nstylesheet: style.typ\n---\n\n# 样式\n\n正文内容一。\n\n正文内容二。\n\n正文内容三。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("// ---- stylesheet: style.typ ----", source)
            self.assertIn("#set text(size: 9pt)", source)
            report = audit_pdf(Path(receipt["output"]))
            self.assertEqual(report["metrics"]["bodySizePt"], 9.0)

    def test_missing_stylesheet_fails_validation(self):
        with scratch() as tmp:
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\nstylesheet: nope.typ\n---\n\n# t\n\n正文。\n",
                encoding="utf-8",
            )
            report = validate_markdown(markdown)
            self.assertFalse(report["ok"])
            self.assertIn("STYLESHEET_NOT_FOUND", report["counts"])
            with self.assertRaises(TypesetError) as context:
                typeset_markdown(markdown)
            self.assertEqual(context.exception.code, "VALIDATION_FAILED")


class ProjectConfigTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_config_supplies_defaults(self):
        with scratch() as tmp:
            (tmp / "typeset.yaml").write_text(
                "theme: report\nauthor: 配置作者\n",
                encoding="utf-8",
            )
            markdown = tmp / "doc.md"
            markdown.write_text(
                "# 项目标题\n\n## 章节\n\n配置驱动的内容。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            self.assertIn("projectConfig", receipt)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("theme: report", source)
            cover = PdfReader(receipt["output"]).pages[0].extract_text() or ""
            self.assertIn("配置作者", cover)
            self.assertIn("项目标题", cover)

    def test_frontmatter_overrides_config(self):
        with scratch() as tmp:
            (tmp / "typeset.yaml").write_text("theme: report\n", encoding="utf-8")
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\ntheme: minimal\n---\n\n# 标题\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("theme: minimal", source)
            self.assertNotIn("#outline(", source)

    def test_invalid_config_raises(self):
        with scratch() as tmp:
            (tmp / "typeset.yaml").write_text("- just\n- a\n- list\n", encoding="utf-8")
            markdown = tmp / "doc.md"
            markdown.write_text("# t\n\n正文。\n", encoding="utf-8")
            with self.assertRaises(TypesetError) as context:
                validate_markdown(markdown)
            self.assertEqual(context.exception.code, "PROJECT_CONFIG_INVALID")


class ReceiptContractTest(unittest.TestCase):
    def test_json_text_serializes_yaml_dates(self):
        import datetime

        from typeset_mcp.jsonio import json_text

        text = json_text({"ok": True, "date": datetime.date(2026, 11, 29)})
        self.assertIn("2026-11-29", text)

    def test_tool_wrapper_surfaces_internal_errors(self):
        import json

        from typeset_mcp.server import _tool

        @_tool
        def boom(value: str) -> dict:
            raise ValueError(f"boom {value}")

        payload = json.loads(boom("x"))
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "INTERNAL_ERROR")
        self.assertIn("boom x", payload["error"]["message"])

    def test_yaml_date_passes_validation(self):
        with scratch() as tmp:
            markdown = tmp / "dated.md"
            markdown.write_text(
                "---\ntitle: 有题\ndate: 2026-11-29\n---\n\n正文内容。\n",
                encoding="utf-8",
            )
            report = validate_markdown(markdown)
            self.assertTrue(report["ok"], report["counts"])


class BuildDirTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def test_build_dir_relocates_artifacts_and_images(self):
        with scratch() as tmp:
            (tmp / "dot.png").write_bytes(make_png(40, 20))
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\nbuildDir: build\ntitle: 重定位\n---\n\n# 重定位\n\n![dot](dot.png)\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            typ = Path(receipt["typstSource"])
            pdf = Path(receipt["output"])
            self.assertEqual(typ.parent.name, "build")
            self.assertEqual(pdf.parent.name, "build")
            source = typ.read_text(encoding="utf-8")
            self.assertIn("../dot.png", source)
            self.assertTrue(pdf.is_file())

    def test_nested_build_dir_and_publish(self):
        with scratch() as tmp:
            (tmp / "dot.png").write_bytes(make_png(40, 20))
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\nbuildDir: build/sub\ntitle: t\n---\n\n# t\n\n![dot](dot.png)\n\n正文。\n",
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            typ = Path(receipt["typstSource"])
            self.assertEqual((typ.parent.parent.name, typ.parent.name), ("build", "sub"))
            source = typ.read_text(encoding="utf-8")
            self.assertIn("../../dot.png", source)
            final = tmp / "final.pdf"
            pub = publish(Path(receipt["output"]), final, remove_source=True)
            self.assertTrue(final.is_file())
            self.assertFalse(typ.is_file())
            self.assertFalse(Path(receipt["output"]).is_file())

    def test_invalid_build_dir_fails(self):
        with scratch() as tmp:
            markdown = tmp / "doc.md"
            markdown.write_text(
                "---\nbuildDir: ../evil\n---\n\n# t\n\n正文。\n",
                encoding="utf-8",
            )
            report = validate_markdown(markdown)
            self.assertIn("BUILD_DIR_INVALID", report["counts"])


if __name__ == "__main__":
    unittest.main()
