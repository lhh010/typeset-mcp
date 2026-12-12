"""Cover layouts: selection, inference, and real builds."""

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from typeset_mcp.covers import COVER_LAYOUTS, build_cover, choose_layout
from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]


def _build(self, frontmatter_lines):
    (REPO / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=REPO / ".tmp") as name:
        md = Path(name) / "doc.md"
        head = "---" + chr(10) + chr(10).join(["theme: report", "lang: zh"] + frontmatter_lines) + chr(10) + "---" + chr(10) + chr(10)
        md.write_text(head + "## Section" + chr(10) + chr(10) + "Body.", encoding="utf-8")
        receipt = typeset_markdown(md)
        # Copy the PDF out before the temporary directory is removed.
        kept = Path(name).parent / (Path(name).name + "-kept.pdf")
        kept.write_bytes(Path(receipt["output"]).read_bytes())
        self.addCleanup(kept.unlink, missing_ok=True)
        receipt["output"] = str(kept)
        return receipt


class ChooseLayoutTest(unittest.TestCase):
    def test_explicit_layout_wins(self):
        for layout in COVER_LAYOUTS:
            self.assertEqual(choose_layout({"title": "t", "cover": layout}), layout)

    def test_course_information_preserves_default(self):
        self.assertEqual(choose_layout({"title": "t", "course": "net"}), "formal")
        self.assertEqual(choose_layout({"title": "t", "studentId": "1"}), "formal")

    def test_title_only_still_gets_a_full_cover(self):
        # A report with just a title is common; it must keep its cover page
        # and outline. minimal has to be asked for by name.
        self.assertEqual(choose_layout({"title": "t"}), "formal")

    def test_letter_aliases_and_body_styles(self):
        for style in ("classic", "modern", "mono", "editorial"):
            self.assertEqual(choose_layout({"style": style}), "formal")
            for code, name in zip("ABC", ("formal", "technical", "bold")):
                self.assertEqual(build_cover({"style": style, "title": "T", "cover": code}),
                                 build_cover({"style": style, "title": "T", "cover": name}))

    def test_unknown_value_falls_back(self):
        self.assertEqual(choose_layout({"title": "t", "cover": "fancy", "author": "a"}), "formal")


class BuildCoverTest(unittest.TestCase):
    def test_no_title_gives_no_cover(self):
        self.assertEqual(build_cover({}), "")

    def test_title_argument_fills_a_missing_title(self):
        out = build_cover({"cover": "minimal"}, "Fallback")
        self.assertIn("Fallback", out)

    def test_placeholders_are_all_replaced(self):
        out = build_cover({"title": "T", "cover": "course", "course": "C"})
        self.assertNotIn("@@", out)

    def test_values_are_escaped(self):
        out = build_cover({"title": "a#b", "cover": "minimal"})
        self.assertNotIn("a#b", out)


class RealBuildTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def _pages_text(self, receipt):
        reader = PdfReader(receipt["output"])
        return len(reader.pages), " ".join(p.extract_text() or "" for p in reader.pages)

    def test_course_cover_shows_the_course_table(self):
        receipt = _build(self, [
            "title: 实验报告", "cover: course", "author: Student", "course: 计算机网络",
            "studentId: \"20260000\"", "date: \"2026-12-11\"",
        ])
        pages, text = self._pages_text(receipt)
        flat = " ".join(text.split())
        self.assertEqual(pages, 3)  # cover, outline, body
        self.assertIn("课程", flat)
        self.assertIn("计算机网络", flat)
        self.assertIn("学号", flat)

    def test_new_covers_preserve_metadata_and_outlines(self):
        for option in ("", "cover: A", "cover: B", "cover: C"):
            with self.subTest(option=option):
                receipt = _build(self, [
                    "title: 视觉巡线", "author: Lee", "course: Robotics", "style: editorial",
                    "studentId: S123", "reportNo: LAB-07", "date: 2026-12-12",
                    "environment: Gazebo", "coverImage: track", option,
                ])
                pages = PdfReader(receipt["output"]).pages
                self.assertEqual(len(pages), 3)
                cover = "".join(pages[0].extract_text().split())
                for item in ("视觉巡线", "Lee", "Robotics", "S123", "LAB-07", "2026-12-12", "Gazebo"):
                    self.assertIn(item, cover)
                self.assertEqual("闭合黄线" in cover, option == "cover: B")
                self.assertTrue(pages[1].get("/Annots"))

    def test_minimal_cover_does_not_take_a_page(self):
        receipt = _build(self, ["title: 速查表", "subtitle: 复习用", "cover: minimal"])
        pages, text = self._pages_text(receipt)
        self.assertEqual(pages, 1)
        self.assertIn("速查表", text)
        self.assertIn("复习用", text)
        self.assertNotIn("目录", text)  # no outline on a single-page sheet

    def test_title_only_keeps_cover_and_outline(self):
        # A plain "title only" report is common: it keeps a full cover page
        # and an outline. The minimal layout is never inferred from sparseness.
        receipt = _build(self, ["title: 只有标题"])
        pages, text = self._pages_text(receipt)
        self.assertEqual(pages, 3)  # cover, outline, body
        self.assertIn("目录", text)

    def test_titlepage_keeps_details_off_the_first_screenful(self):
        receipt = _build(self, [
            "title: 论文", "author: Student", "institution: 某大学",
            "date: \"2026 年 12 月\"", "reportNo: \"No. 7\"", "cover: titlepage",
        ])
        pages, text = self._pages_text(receipt)
        flat = " ".join(text.split())
        self.assertGreaterEqual(pages, 3)
        for expected in ["论文", "Student", "某大学", "No. 7"]:
            self.assertIn(expected, flat)

    def test_plain_cover_still_renders_author_footnotes(self):
        receipt = _build(self, [
            "title: 报告", "author: 张三, 李四", "date: \"2026\"", "cover: plain",
            "authorNotes:", "  李四: 通讯作者。",
        ])
        _, text = self._pages_text(receipt)
        self.assertIn("通讯作者", " ".join(text.split()))

    def test_course_cover_table_has_no_table_styling(self):
        # The info block is a grid, so no tinted header or rules leak in.
        source = build_cover({"title": "T", "cover": "course", "course": "C"})
        self.assertIn("#grid(", source)
        self.assertNotIn("#table(", source)


if __name__ == "__main__":
    unittest.main()
