import tempfile
import unittest
from pypdf import PdfReader, PdfWriter
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.audit import audit_pdf, inspect_pdf
from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        set_cache_dir(REPO / ".typst" / "cache")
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

    def test_low_contrast_on_white(self):
        report = self._audit_source(GRAY_ON_WHITE, "gray.typ")
        self.assertIn("LOW_CONTRAST", report["counts"], report["counts"])

    def test_background_color_participates(self):
        readable = self._audit_source(_dark_source("#999999"), "dark999.typ")
        self.assertNotIn("LOW_CONTRAST", readable["counts"], readable["counts"])
        unreadable = self._audit_source(_dark_source("#777777"), "dark777.typ")
        self.assertIn("LOW_CONTRAST", unreadable["counts"], unreadable["counts"])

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
        with scratch() as tmp:
            typ = tmp / "split.typ"
            typ.write_text(source, encoding="utf-8")
            pdf = tmp / "split.pdf"
            compile_pdf(typ, pdf)
            pages = PdfReader(pdf).pages
            for order, expected in [((0, 1), [1]), ((0, None, 1), []), ((None, 0, 1), [2])]:
                with self.subTest(order=order):
                    writer = PdfWriter()
                    for index in order:
                        if index is None:
                            writer.add_blank_page(width=pages[0].mediabox.width, height=pages[0].mediabox.height)
                        else:
                            writer.add_page(pages[index])
                    sample = tmp / "sample.pdf"
                    writer.write(sample)
                    findings = audit_pdf(sample)["findings"]
                    self.assertEqual(
                        [f["page"] for f in findings if f["code"] == "TABLE_SPLIT_ACROSS_PAGES"],
                        expected,
                    )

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
