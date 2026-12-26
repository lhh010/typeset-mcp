import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pngutil import make_png

from typeset_mcp.engine import set_cache_dir, typeset_markdown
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
    def test_table_diagnostics_inside_columns_keep_source_order(self):
        table = "| A | B |\n|---|---|\n| " + "列" * 26 + " | b |\n"
        for theme in ("minimal", "beamer"):
            with self.subTest(theme=theme), scratch() as tmp:
                md = tmp / "columns.md"
                head = f"---\ntitle: Demo\ntheme: {theme}\n---\n\n## Intro\n\n"
                md.write_text(head + "::: columns\n\n" + table + "\n::: column-break\n\n"
                              + table + "\n:::\n\nAfter\n\n" + table, encoding="utf-8")
                plan = measure_document(md)
                self.assertEqual([t["line"] for t in plan["tables"]], [10, 16, 24])
                self.assertEqual([r["line"] for r in plan["risks"]
                                  if r["code"] == "TABLE_TOO_WIDE"], [10, 16])
                self.assertEqual(plan["estimatedPages"], 2 if theme == "beamer" else 1)

    def test_image_flow_agrees_with_real_pagination(self):
        set_cache_dir(REPO / ".typst" / "cache")
        img = "![Shot](wide.png)"
        shots = "\n\n".join([img] * 5)
        for body, pages in [
            (shots, 5),  # two 375pt images cannot share a 700pt page
            (shots.replace(img, img + "{width=80pt}"), 1),
            ("---\nimageLayout: pairs\n---\n\n" + shots, 2),
            ("- first\n\n    " + "\n\n    ".join([img] * 4), 4),
        ]:
            with self.subTest(body=body[:24]), scratch() as tmp:
                (tmp / "wide.png").write_bytes(make_png(560, 500))
                md = tmp / "shots.md"
                md.write_text(body + "\n", encoding="utf-8")
                before = set(tmp.iterdir())
                plan = measure_document(md)
                self.assertEqual(before, set(tmp.iterdir()))
                self.assertEqual(plan["estimatedPages"], pages)
                self.assertEqual(typeset_markdown(md)["pages"], pages)

    def test_long_table_and_fenced_example(self):
        header = "| Key | Value |\n|---|---|\n"
        with scratch() as tmp:
            md = tmp / "rows.md"
            md.write_text("~~~md\n" + header + "| a | b |\n~~~\n\n" +
                          header + "| A | Yes |\n" * 70, encoding="utf-8")
            plan = measure_document(md)
            table, = plan["tables"]
            self.assertEqual((table["line"], table["rows"]), (7, 71))
            self.assertGreater(table["estHeightPt"], 1000)
            self.assertEqual(plan["estimatedPages"], 2)
            set_cache_dir(REPO / ".typst" / "cache")
            self.assertEqual(typeset_markdown(md)["pages"], 2)

    def test_nested_table_uses_cell_width_for_each_image_occurrence(self):
        with scratch() as tmp:
            (tmp / "screen.png").write_bytes(make_png(800, 400))
            md = tmp / "mixed.md"
            shot = "![Screen](screen.png)"
            md.write_text(f"{shot}\n\n- Group\n\n    | Left | Right |\n    |---|---|\n"
                          f"    | {shot} | {shot} |\n\n{shot}{{width=80pt}}\n", encoding="utf-8")
            plan = measure_document(md)
            table, = plan["tables"]
            self.assertEqual(table["rows"], 2)
            first, left, right, last = plan["images"]
            self.assertLess(left["fitWidthPt"], first["fitWidthPt"] / 2)
            self.assertEqual(left["fitHeightPt"], right["fitHeightPt"])
            self.assertEqual(last["fitHeightPt"], 40)
            self.assertEqual(plan["estimatedPages"], 1)

    def test_weak_breaks_do_not_create_blank_pages(self):
        with scratch() as tmp:
            md = tmp / "break.md"
            br = "::: pagebreak\n\n"
            md.write_text(br * 2 + "A\n\n" + br * 2 + "B\n\n" + br, encoding="utf-8")
            plan = measure_document(md)
            self.assertEqual((plan["manualBreaks"], plan["estimatedPages"]), (1, 2))
            md.write_text("---\ntheme: beamer\ntitle: Demo\n---\n\n## A\n\n" +
                          br + "## B\n\ntext\n", encoding="utf-8")
            self.assertEqual(measure_document(md)["estimatedPages"], 3)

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
