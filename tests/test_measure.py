import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pngutil import make_png

from typeset_mcp.measure import measure_document

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


WIDE_TABLE = (
    "| 列一 | 列二 | 列三 | 列四 | 列五 | 列六 | 列七 | 列八 |\n"
    + "|---|---|---|---|---|---|---|---|\n"
    + "| 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 | 一段比较长的内容 |\n"
)
LONG_CODE = "x = abcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghijabcdefghij"


class MeasureTest(unittest.TestCase):
    def test_reports_layout_risks(self):
        with scratch() as tmp:
            (tmp / "wide.png").write_bytes(make_png(1000, 40))
            markdown = tmp / "doc.md"
            markdown.write_text(
                "# 估算\n\n"
                + "| A | B |\n|---|---|\n| 1 | 2 |\n\n"
                + WIDE_TABLE + "\n\n"
                + "![wide](wide.png)\n\n"
                + "```python\n" + LONG_CODE + "\n```\n"
                + "正常段落，用于估算页数。\n" * 30,
                encoding="utf-8",
            )
            report = measure_document(markdown)
            self.assertTrue(report["validationOk"], report)
            codes = {risk["code"] for risk in report["risks"]}
            self.assertIn("TABLE_TOO_WIDE", codes)
            self.assertIn("CODE_LINE_TOO_LONG", codes)
            self.assertIn("IMAGE_TOO_WIDE", codes)
            self.assertEqual(report["textWidthPt"], 470.56)
            fitted = [table for table in report["tables"] if table["fits"]]
            self.assertTrue(fitted)
            self.assertGreater(report["estimatedPages"], 0)

    def test_measure_is_theme_aware_for_beamer(self):
        with scratch() as tmp:
            markdown = tmp / "beamer.md"
            markdown.write_text(
                (FIXTURES / "beamer.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            report = measure_document(markdown)
            self.assertEqual(report["theme"], "beamer")
            self.assertEqual(report["textWidthPt"], 739.85)
            self.assertEqual(report["estimatedPages"], 4)
            self.assertEqual(report["risks"], [])

    def test_clean_document_has_no_risks(self):
        with scratch() as tmp:
            markdown = tmp / "clean.md"
            markdown.write_text(
                (FIXTURES / "clean.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            report = measure_document(markdown)
            self.assertEqual(report["risks"], [])
            self.assertTrue(all(table["fits"] for table in report["tables"]))


if __name__ == "__main__":
    unittest.main()
