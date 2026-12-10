"""Heading numbering: automatic detection of manually numbered headings."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import _headings_carry_manual_numbers

from pypdf import PdfReader

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


NUMBERED = (
    "## 1 研究方法\n\n正文。\n\n"
    "## 2 实验结果\n\n正文。\n\n"
    "### 2.1 细节\n\n正文。\n"
)
PLAIN = "## 研究方法\n\n正文。\n\n## 实验结果\n\n正文。\n"


class ManualNumberDetectionTest(unittest.TestCase):
    def test_detects_markdown_headings(self):
        self.assertTrue(_headings_carry_manual_numbers(NUMBERED))

    def test_detects_typst_headings(self):
        typst = NUMBERED.replace("## ", "== ").replace("### ", "=== ")
        self.assertTrue(_headings_carry_manual_numbers(typst))

    def test_plain_headings_are_not_manual(self):
        self.assertFalse(_headings_carry_manual_numbers(PLAIN))

    def test_single_numbered_heading_does_not_trigger(self):
        body = "## 1 引言\n\n## 方法\n\n## 结论\n"
        self.assertFalse(_headings_carry_manual_numbers(body))

    def test_fewer_than_two_headings_never_trigger(self):
        self.assertFalse(_headings_carry_manual_numbers("## 1 只有一个\n"))


class NumberingNotDoubledTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def _text(self, tmp: Path, frontmatter: str) -> str:
        md = tmp / "doc.md"
        md.write_text("---\n" + frontmatter + "\n---\n\n" + NUMBERED, encoding="utf-8")
        receipt = typeset_markdown(md)
        return " ".join(p.extract_text() or "" for p in PdfReader(receipt["output"]).pages)

    def test_numbers_are_not_doubled_by_default(self):
        with scratch() as tmp:
            text = self._text(tmp, "title: t\ntheme: minimal")
            self.assertNotIn("1 1 研究", text.replace("\n", " "))
            self.assertNotIn("2.1 2.1", text.replace("\n", " "))

    def test_explicit_numbering_still_wins(self):
        # The user asked for automatic numbering, so honour it even though
        # the headings carry numbers.
        with scratch() as tmp:
            text = self._text(tmp, "title: t\ntheme: minimal\nheadingNumbering: true")
            self.assertIn("研究", text)  # builds, and keeps the user setting

    def test_plain_document_keeps_automatic_numbering(self):
        with scratch() as tmp:
            md = tmp / "doc.md"
            md.write_text("---\ntitle: t\ntheme: minimal\n---\n\n" + PLAIN, encoding="utf-8")
            receipt = typeset_markdown(md)
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn('numbering: "1.1"', source)


if __name__ == "__main__":
    unittest.main()
