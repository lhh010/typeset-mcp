import tempfile
import unittest
from pathlib import Path

from typeset_mcp.errors import TypesetError
from typeset_mcp.mdlint import validate_markdown

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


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

    def test_h1_missing_depends_on_any_title(self):
        SCRATCH.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            titled = Path(tmp) / "titled.md"
            titled.write_text(
                "---\ntitle: 有题\n---\n\n正文内容。\n",
                encoding="utf-8",
            )
            report = validate_markdown(titled)
            self.assertNotIn("H1_MISSING", report["counts"])

            bare = Path(tmp) / "bare.md"
            bare.write_text("正文内容。\n", encoding="utf-8")
            report = validate_markdown(bare)
            self.assertIn("H1_MISSING", report["counts"])
            self.assertIn("filename", report["findings"][0]["message"])

    def test_pipe_inside_header_math_is_named(self):
        # A conditional probability written $P(S|C)$ in a table header. Markdown
        # splits the cell at that pipe, the header no longer matches its column
        # row, and the table silently stops being a table. Reporting only the
        # body rows sent the author to look at the wrong line: a real 61 KB exam
        # file was blocked this way and the cause sat in the header.
        SCRATCH.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            doc = Path(tmp) / "header.md"
            doc.write_text(
                "---\ntitle: t\n---\n\n"
                "| S | $P(S|C)\\cdot P(R|C)$ | 乘积 |\n"
                "|:-:|:-:|:-:|\n"
                "| T | 0.08 | 0.0792 |\n"
                "| F | 0.72 | 0.6480 |\n",
                encoding="utf-8",
            )
            report = validate_markdown(doc)
            self.assertFalse(report["ok"])
            finding = next(f for f in report["findings"] if f["code"] == "TABLE_MATH_PIPE")
            # 1 ---, 2 title, 3 ---, 4 blank, 5 the header. Findings used to be one
            # line low whenever a document had frontmatter, which sent the author
            # to the line above the problem; this is the first test to pin a line.
            self.assertEqual(finding["line"], 5)
            # the whole formula is quoted, so the author can find it by search
            self.assertIn("$P(S|C)\\cdot P(R|C)$", finding["message"])
            self.assertIn("\\mid", finding["hint"])

    def test_well_formed_header_math_is_not_flagged(self):
        # The conditional bar, an escaped pipe, and math without a pipe are all
        # legitimate; none of them may be read as a stray pipe.
        SCRATCH.mkdir(exist_ok=True)
        three = "|:-:|:-:|:-:|\n| T | 0.08 | 0.0792 |\n| F | 0.72 | 0.6480 |\n"
        four = "|:-:|:-:|:-:|:-:|\n| a | 1.2 | 3.4 | b |\n| c | 5.6 | 7.8 | d |\n"
        # (header, a column row and body rows with the same number of cells)
        tables = (
            ("| S | $P(S\\mid C)$ | 乘积 |\n", three),
            ("| S | a\\|b | 乘积 |\n", three),
            ("| S | $P(S)$ and $P(R)$ | 乘积 |\n", three),
            # every cell is a formula: the pipes separate cells, not math
            ("| $x_i$ | $y_i$ | $(y_i - \\hat{y}_i)^2$ |\n", three),
            # a formula, then text, then a pipe: not inside the math either
            ("| 点 | 到 $\\mu_1(1,2)$ | 到 $\\mu_2(6,5)$ | 分配 |\n", four),
        )
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            for header, rows in tables:
                with self.subTest(header=header.strip()):
                    doc = Path(tmp) / "ok.md"
                    doc.write_text("---\ntitle: t\n---\n\n" + header + rows, encoding="utf-8")
                    report = validate_markdown(doc)
                    self.assertNotIn("TABLE_MATH_PIPE", report["counts"], report["findings"])
                    self.assertNotIn("TABLE_COLUMN_MISMATCH", report["counts"], report["findings"])

    def test_missing_file_raises(self):
        with self.assertRaises(TypesetError) as context:
            validate_markdown(FIXTURES / "no-such-file.md")
        self.assertEqual(context.exception.code, "FILE_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
