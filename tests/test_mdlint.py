import unittest
from pathlib import Path

from typeset_mcp.errors import TypesetError
from typeset_mcp.mdlint import validate_markdown

FIXTURES = Path(__file__).parent / "fixtures"


class ValidateMarkdownTest(unittest.TestCase):
    def test_clean_document_passes(self):
        report = validate_markdown(FIXTURES / "clean.md")
        errors = [f for f in report["findings"] if f["level"] == "error"]
        self.assertEqual(errors, [])
        self.assertTrue(report["ok"])
        self.assertEqual(report["frontmatter"]["title"], "验收测试文档")
        self.assertGreater(report["stats"]["charsCjk"], 20)
        self.assertGreaterEqual(report["stats"]["tables"], 1)

    def test_broken_document_reports_expected_codes(self):
        report = validate_markdown(FIXTURES / "broken.md")
        self.assertFalse(report["ok"])
        counts = report["counts"]
        expected = (
            "HEADING_SKIP",
            "TABLE_COLUMN_MISMATCH",
            "MISSING_IMAGE",
            "UNCLOSED_CODE_FENCE",
            "LONG_CODE_LINE",
            "FRONTMATTER_TYPE",
            "UNKNOWN_THEME",
            "MISSING_LINK_TARGET",
        )
        for code in expected:
            self.assertIn(code, counts, f"expected {code} in {counts}")

    def test_missing_file_raises(self):
        with self.assertRaises(TypesetError) as context:
            validate_markdown(FIXTURES / "no-such-file.md")
        self.assertEqual(context.exception.code, "FILE_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
