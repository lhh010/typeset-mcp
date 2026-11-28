import tempfile
import unittest
from pathlib import Path

from typeset_mcp.audit import audit_pdf, inspect_pdf
from typeset_mcp.engine import set_cache_dir, typeset_markdown

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]


class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        set_cache_dir(REPO / ".typst" / "cache")
        scratch_root = REPO / ".tmp"
        scratch_root.mkdir(exist_ok=True)
        holder = tempfile.TemporaryDirectory(dir=scratch_root)
        cls.addClassCleanup(holder.cleanup)
        cls.directory = holder.name
        markdown = Path(cls.directory) / "doc.md"
        markdown.write_text(
            (FIXTURES / "clean.md").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        cls.receipt = typeset_markdown(markdown)

    def test_clean_pdf_has_no_errors(self):
        report = audit_pdf(Path(self.receipt["output"]))
        errors = [f for f in report["findings"] if f["level"] == "error"]
        self.assertEqual(errors, [])
        self.assertTrue(report["ok"])
        self.assertGreater(report["metrics"]["chars"], 50)
        self.assertTrue(
            all(font["embedded"] for font in report["metrics"]["fonts"]),
            report["metrics"]["fonts"],
        )

    def test_inspect_reports_structure(self):
        info = inspect_pdf(Path(self.receipt["output"]))
        self.assertGreaterEqual(info["pages"], 1)
        self.assertIn("排版验收", info["sampleText"])
        self.assertTrue(info["fonts"])


if __name__ == "__main__":
    unittest.main()
