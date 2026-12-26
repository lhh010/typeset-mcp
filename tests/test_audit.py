import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.audit import audit_pdf, inspect_pdf
from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown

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
class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        set_cache_dir(REPO / ".typst" / "cache")
        SCRATCH.mkdir(exist_ok=True)
        holder = tempfile.TemporaryDirectory(dir=SCRATCH)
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

    def test_table_geometry_is_measured(self):
        report = audit_pdf(Path(self.receipt["output"]))
        geometry = report["metrics"]["tableGeometry"]
        self.assertTrue(geometry, "expected the clean fixture table to be detected")
        first = geometry[0]["tables"][0]
        self.assertEqual(first["columns"], 2)
        self.assertEqual(first["rows"], 4)
        self.assertGreater(first["rowPitchPt"], 0)
        self.assertLess(first["rightPt"], 595 - 62)

    def test_inspect_reports_structure(self):
        info = inspect_pdf(Path(self.receipt["output"]))
        self.assertGreaterEqual(info["pages"], 1)
        self.assertIn("排版验收", info["sampleText"])
        self.assertTrue(info["fonts"])


GRAY_ON_WHITE = (
    '#set page(paper: "a4", margin: 2cm)\n'
    '#set text(lang: "zh", size: 12pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
    '#text(fill: rgb("#888888"))[灰色文字样本，用于验证对比度检测规则是否生效。]\n'
)


def _dark_source(text_fill: str) -> str:
    return (
        '#set page(paper: "a4", margin: 2cm, fill: rgb("#222222"))\n'
        '#set text(lang: "zh", size: 12pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
        f'#text(fill: rgb("{text_fill}"))[深色页面上的文字样本，用于验证背景色参与对比度计算。]\n'
    )


WIDE_TABLE_SOURCE = (
    '#set page(paper: "a4", margin: 2.2cm)\n'
    '#set text(lang: "zh", size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
    '#table(columns: 3, [a], [b], [c], [1], [2], ["' + "z" * 200 + '"], [3], [4], [ok])\n'
)

OVERFLOW_SOURCE = (
    '#set page(paper: "a4", margin: 2cm)\n'
    '#set text(lang: "zh", size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
    "```\n" + "z" * 200 + "\n```\n"
)


@skip_if_no_cjk
class ContrastAndGeometryTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def _audit_source(self, source: str, name: str) -> dict:
        with scratch() as tmp:
            typ = tmp / name
            typ.write_text(source, encoding="utf-8")
            pdf = tmp / "out.pdf"
            compile_pdf(typ, pdf)
            return audit_pdf(pdf)

    def test_page_numbers_are_not_orphan_headings(self):
        # A code-heavy document takes its body size from the code (9pt), so the
        # 10.5pt page number clears the heading threshold. It sits on the bottom
        # line of every page, so every page was reported as ending in an orphan
        # heading: a real 25-page contest-notes file lost 15 points to 25 of
        # them, none of which existed.
        fence = "```" + "cpp" + chr(10)
        blocks = "".join(fence + "int value_%d = %d;" % (i, i) + chr(10) + "```" + chr(10) + chr(10)
                         for i in range(120))
        with scratch() as tmp:
            md = tmp / "code.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "lang: zh" + chr(10) + "theme: minimal" + chr(10)
                + "---" + chr(10) + chr(10) + blocks,
                encoding="utf-8",
            )
            report = audit_pdf(Path(typeset_markdown(md)["output"]))
        self.assertGreaterEqual(report["metrics"]["pages"], 5, "the fixture should span pages")
        self.assertNotIn("ORPHAN_HEADING", report["counts"], report["counts"])

    def test_low_contrast_on_white(self):
        report = self._audit_source(GRAY_ON_WHITE, "gray.typ")
        self.assertIn("LOW_CONTRAST", report["counts"], report["counts"])

    def test_background_color_participates(self):
        readable = self._audit_source(_dark_source("#999999"), "dark999.typ")
        self.assertNotIn("LOW_CONTRAST", readable["counts"], readable["counts"])
        unreadable = self._audit_source(_dark_source("#777777"), "dark777.typ")
        self.assertIn("LOW_CONTRAST", unreadable["counts"], unreadable["counts"])

    def test_aligned_code_is_not_read_as_a_table(self):
        # "int value_1 = 1;" repeats its token positions line after line, which is
        # exactly the shape the table heuristic looks for. A real 25-page
        # contest-notes file was reported as one long two-column table that
        # continued across pages. Code is monospaced and a table's cells are not.
        fence = "```" + "cpp" + chr(10)
        body = "".join(fence + "int value_%d = %d;" % (i, i) + chr(10) + "```" + chr(10) + chr(10)
                       for i in range(20))
        with scratch() as tmp:
            md = tmp / "code.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10) + "---" + chr(10) + chr(10) + body,
                encoding="utf-8",
            )
            report = audit_pdf(Path(typeset_markdown(md)["output"]))
        geometry = report["metrics"].get("tableGeometry") or []
        tables = [table for page in geometry for table in page.get("tables", [])]
        self.assertEqual(tables, [], f"code read as {len(tables)} table(s)")

    def test_a_real_table_is_still_measured(self):
        # The monospace and row-count guards must not hide an actual table.
        rows = "".join("| a%d | b%d | c%d |" % (i, i, i) + chr(10) for i in range(12))
        with scratch() as tmp:
            md = tmp / "table.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10) + "---" + chr(10) + chr(10)
                + "| A | B | C |" + chr(10) + "|---|---|---|" + chr(10) + rows,
                encoding="utf-8",
            )
            report = audit_pdf(Path(typeset_markdown(md)["output"]))
        geometry = report["metrics"].get("tableGeometry") or []
        tables = [table for page in geometry for table in page.get("tables", [])]
        self.assertTrue(tables, "a real table was not measured")
        self.assertGreaterEqual(tables[0]["rows"], 10)

    def test_a_table_of_code_cells_is_measured(self):
        # Every cell is inline code, so the whole table is monospaced and the
        # font rule alone leaves it out: a command reference lost its table
        # checks. A table draws a rule under every row, three or more at an
        # even pitch, and a monospaced run inside such a stack is a cell.
        tick = chr(96)
        rows = "".join("| " + tick + "--flag-%d" % i + tick + " | " + tick + "value_%d" % i + tick
                       + " |" + chr(10) for i in range(8))
        with scratch() as tmp:
            md = tmp / "code-table.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10) + "---" + chr(10)
                + chr(10) + "| Command | Effect |" + chr(10) + "|---|---|" + chr(10) + rows,
                encoding="utf-8",
            )
            report = audit_pdf(Path(typeset_markdown(md)["output"]))
        geometry = report["metrics"].get("tableGeometry") or []
        tables = [table for page in geometry for table in page.get("tables", [])]
        self.assertEqual(len(tables), 1, f"a table of code cells: {tables}")
        self.assertGreaterEqual(tables[0]["rows"], 9)
        self.assertEqual(tables[0]["columns"], 2)

    def test_one_line_code_blocks_are_not_read_as_cells(self):
        # A boxed single line has a rule above and below it too, and those rules
        # are the wider: the block spans the text width. Two rules do not make a
        # stack, so these stay code however many of them share token positions.
        fence = "```" + "cpp" + chr(10)
        body = "".join(fence + "int value_%d = %d;" % (i, i) + chr(10) + "```" + chr(10) + chr(10)
                       for i in range(20))
        with scratch() as tmp:
            md = tmp / "boxes.md"
            md.write_text(
                "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10) + "---" + chr(10) + chr(10) + body,
                encoding="utf-8",
            )
            report = audit_pdf(Path(typeset_markdown(md)["output"]))
        geometry = report["metrics"].get("tableGeometry") or []
        tables = [table for page in geometry for table in page.get("tables", [])]
        self.assertEqual(tables, [], f"boxed code read as {len(tables)} table(s)")

    def test_wide_table_flags_beyond_text_area(self):
        report = self._audit_source(WIDE_TABLE_SOURCE, "widetable.typ")
        self.assertIn("TABLE_BEYOND_TEXT_AREA", report["counts"], report["counts"])
        self.assertTrue(report["metrics"]["tableGeometry"])

    def test_table_split_across_pages_is_flagged(self):
        rows = ", ".join(f"[row {index}], [value {index}]" for index in range(60))
        source = (
            '#set page(paper: "a4", margin: 2.2cm)\n'
            '#set text(lang: "zh", size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
            f"#table(columns: 2, [name], [value], {rows})\n"
        )
        report = self._audit_source(source, "split.typ")
        self.assertIn("TABLE_SPLIT_ACROSS_PAGES", report["counts"], report["counts"])

    def test_internal_links_are_counted(self):
        with scratch() as tmp:
            markdown = tmp / "report.md"
            markdown.write_text(
                (FIXTURES / "report.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            receipt = typeset_markdown(markdown)
            report = audit_pdf(Path(receipt["output"]))
            self.assertGreaterEqual(report["metrics"]["linksInternal"], 1)
            self.assertNotIn("BROKEN_LINK", report["counts"])

    def test_justified_text_does_not_flood_overflow(self):
        paragraph = "这是一段用于回归测试的很长正文文字，" * 12
        source = (
            '#set page(paper: "a4", margin: 2.2cm)\n'
            '#set text(lang: "zh", size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))\n'
            f"#par(justify: true)[{paragraph}]\n"
        )
        report = self._audit_source(source, "justified.typ")
        self.assertNotIn("TEXT_OVERFLOW_RISK", report["counts"], report["counts"])

    def test_long_raw_line_flags_overflow(self):
        report = self._audit_source(OVERFLOW_SOURCE, "overflow.typ")
        self.assertIn("TEXT_OVERFLOW_RISK", report["counts"], report["counts"])


if __name__ == "__main__":
    unittest.main()
