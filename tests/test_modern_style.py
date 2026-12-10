"""Modern visual style: hierarchy, fonts, three-line tables."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import build_preamble, _modern_style_block

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


SAMPLE = """
# 报告

## 一节

正文一段。

### 小节

更多正文。

| a | b |
|---|---|
| 1 | 2 |
"""


class ModernStyleTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def _build(self, tmp: Path, frontmatter: str) -> dict:
        md = tmp / "doc.md"
        md.write_text("---\n" + frontmatter + "\n---\n\n" + SAMPLE, encoding="utf-8")
        return typeset_markdown(md)

    def test_classic_is_the_default_and_has_no_modern_block(self):
        with scratch() as tmp:
            receipt = self._build(tmp, "title: t\ntheme: minimal")
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertNotIn("typeset-mcp style: modern", source)

    def test_modern_block_is_emitted(self):
        with scratch() as tmp:
            receipt = self._build(tmp, "title: t\ntheme: minimal\nstyle: modern")
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("typeset-mcp style: modern (sans", source)

    def test_font_family_serif_switches_fonts(self):
        with scratch() as tmp:
            receipt = self._build(tmp, "title: t\ntheme: minimal\nstyle: modern\nfontFamily: serif")
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("Noto Serif SC", source)
            self.assertNotIn("Noto Sans SC", source)

    def test_unknown_style_falls_back_to_classic(self):
        preamble = build_preamble("zh", True, "minimal", style="fancy")
        self.assertNotIn("style: modern", preamble)

    def test_unknown_font_family_falls_back_to_sans(self):
        with scratch() as tmp:
            receipt = self._build(tmp, "title: t\ntheme: minimal\nstyle: modern\nfontFamily: comic")
            source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
            self.assertIn("Noto Sans SC", source)

    def test_heading_sizes_form_a_descending_staircase(self):
        block = _modern_style_block("minimal", "blue", "sans", '"1.1"')
        self.assertIn("level: 1): set text(size: 22pt", block)
        self.assertIn("level: 2): set text(size: 15pt", block)
        self.assertIn("level: 3): set text(size: 11.5pt", block)

    def test_chapter_heading_has_no_rule(self):
        # Requested design: no divider line under level-1 headings.
        block = _modern_style_block("report", "blue", "sans", '"1.1"')
        self.assertNotIn("level: 1): it => line", block)

    def test_modern_builds_for_every_theme(self):
        for theme in ("minimal", "report", "homework", "beamer"):
            with self.subTest(theme=theme):
                with scratch() as tmp:
                    receipt = self._build(tmp, f"title: t\ntheme: {theme}\nstyle: modern")
                    self.assertTrue(Path(receipt["output"]).is_file())

    def test_serif_modern_builds(self):
        with scratch() as tmp:
            receipt = self._build(tmp, "title: t\ntheme: report\nstyle: modern\nfontFamily: serif")
            self.assertTrue(Path(receipt["output"]).is_file())


if __name__ == "__main__":
    unittest.main()
