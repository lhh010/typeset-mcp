"""Structural regression cases, no private images or OCR dependencies."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from pypdf import PdfReader

from typeset_mcp.audit import PdfFinding, audit_pdf
from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown
from typeset_mcp.imagecontent import analyse, inspect_image
from typeset_mcp.mdconvert import markdown_to_typst
from typeset_mcp.measure import measure_document
from typeset_mcp.quality import quality_score


def diagram():
    im = Image.new("RGB", (1000, 1300), "white")
    draw = ImageDraw.Draw(im)
    for x in (100, 500, 900):
        draw.line((x, 10, x, 1280), fill="#aaa")
    for y in range(80, 1200, 80):
        draw.line((100, y, 900, y), fill="black")
        for x in range(210, 350, 8):
            draw.rectangle((x, y - 14, x + 2, y - 7), fill="black")
    return im


class ReadabilityTest(unittest.TestCase):
    def setUp(self):
        repo = Path(__file__).resolve().parents[1]
        set_cache_dir(repo / ".typst/cache")
        scratch = repo / ".tmp"
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.md = self.root / "input.md"

    def build(self, source):
        typ = self.root / "check.typ"
        pdf = self.root / "check.pdf"
        typ.write_text(source, encoding="utf-8")
        compile_pdf(typ, pdf)
        return pdf

    def test_sizing_and_pdf_audit_use_the_same_ink_scale(self):
        diagram().save(self.root / "lines.png")
        self.md.write_text("Before.\n\n![Process](lines.png){#fig-x}\n\nAfter.", encoding="utf-8")
        plan = measure_document(self.md)
        pic, = plan["images"]
        self.assertEqual(pic["contentKind"], "diagram")
        self.assertGreater(pic["fitHeightPt"], 500)
        self.assertLessEqual(pic["fitHeightPt"], 547)
        self.assertIn("IMAGE_TEXT_SMALL", [r["code"] for r in plan["risks"]])
        pdf = Path(typeset_markdown(self.md)["output"])
        report = audit_pdf(pdf)
        self.assertEqual(report["counts"]["IMAGE_TEXT_SMALL"], 1)
        self.assertAlmostEqual(report["metrics"]["imageInkHeightsPt"][0]["heights"][0],
                               pic["estimatedInkHeightPt"], delta=.03)
        self.assertTrue(report["ok"])

    def test_explicit_size_and_manual_layout_remain_authoritative(self):
        diagram().save(self.root / "lines.png")
        self.md.write_text("![Plot](lines.png){width=100pt}", encoding="utf-8")
        image, = measure_document(self.md)["images"]
        self.assertEqual(image["fitWidthPt"], 100)
        self.assertLess(image["estimatedInkHeightPt"], 1)
        self.md.write_text("---\nimageLayout: single\n---\n\n![Plot](lines.png)", encoding="utf-8")
        self.assertGreater(measure_document(self.md)["images"][0]["fitHeightPt"], 600)

    def test_terminal_icon_and_continuous_tone(self):
        im = Image.new("RGB", (600, 400), "#103040")
        draw = ImageDraw.Draw(im)
        for y in range(10, 390, 34):
            for x in range(20, 420, 12):
                draw.rectangle((x, y, x + 3, y + 15), fill="white")
        self.assertEqual(analyse(im).kind, "text")
        self.assertEqual(analyse(im).ink_px, 16)
        self.assertEqual(analyse(im.resize((45, 45))).kind, "icon")
        self.assertEqual(analyse(Image.linear_gradient("L")).kind, "continuous-tone")
        self.assertIsNone(analyse(Image.new("RGB", (900, 700))).ink_px)

    def test_slide_ink_estimate_respects_explicit_size(self):
        diagram().save(self.root / "lines.png")
        self.md.write_text("---\ntitle: Test\ntheme: beamer\n---\n\n## Test\n\n"
                           "![Plot](lines.png){width=100pt}", encoding="utf-8")
        plan = measure_document(self.md)
        self.assertEqual(plan["images"][0]["estimatedInkHeightPt"], .8)
        self.assertEqual(plan["recommendations"], [])

    def test_cache_refresh_and_invalid_input(self):
        path = self.root / "x.png"
        diagram().save(path)
        self.assertEqual(inspect_image(path).kind, "diagram")
        path.write_bytes(b"not an image")
        self.assertEqual(inspect_image(path).kind, "unknown")

    def test_medium_table_moves_and_long_table_repeats_header(self):
        for rows in (12, 55):
            body = "| Key | Result |\n|---|---|\n" + "".join(
                f"| item {i} | value {i} |\n" for i in range(rows))
            source = markdown_to_typst(body, {"style": "modern", "lang": "en"}, self.root)
            source = source.replace("#table(columns:", "#v(480pt)\n#table(columns:", 1)
            pdf = self.build(source)
            pages = [p.extract_text() for p in PdfReader(pdf).pages]
            self.assertEqual(sum(p.count("value") for p in pages), rows)
            if rows == 12:
                self.assertNotIn("value", pages[0])
                self.assertEqual(pages[1].count("value"), 12)
            else:
                self.assertIn("value", pages[0])
                self.assertIn("Result", pages[1])

    def test_one_row_tail_needs_matching_header(self):
        rows = ", ".join(f"[Row {n}], [Value {n}]" for n in range(9))
        template = ('#set page(width: 400pt, height: 400pt, margin: 36pt)\n'
                    '#set table(inset: 5pt)\n'
                    '#align(bottom)[#table(columns: (130pt,130pt), [Name], [Detail], '
                    + rows + ')]\n#pagebreak()\n'
                    '#table(columns: (130pt,130pt), [Name], [Detail], [Last], [Value])')
        for label, count in (("Detail", 1), ("Other", 0)):
            source = template.replace("[Detail], [Last]", f"[{label}], [Last]")
            report = audit_pdf(self.build(source))
            self.assertEqual(report["counts"].get("SHORT_TABLE_CONTINUATION", 0), count)

    def test_caption_stranded_after_an_image(self):
        Image.new("RGB", (200, 200), "green").save(self.root / "photo.png")
        source = ('#set page(width: 400pt, height: 400pt, margin: 36pt)\n'
                  '#align(bottom)[#image("photo.png", width: 160pt)]\n'
                  '#pagebreak()\nFigure 2: Example')
        self.assertIn("DETACHED_FIGURE_CAPTION", audit_pdf(self.build(source))["counts"])
        self.assertNotIn("DETACHED_FIGURE_CAPTION",
                         audit_pdf(self.build(source.replace("2:", "2 shows")))["counts"])

    def test_explainable_score_and_ending_exemptions(self):
        pages = [dict(page=i, depth=.04 if i == 3 else .85, images=0,
                      landscape=False, contents=False, overflow=False) for i in range(1, 4)]
        findings = [PdfFinding("IMAGE_TEXT_SMALL", "advisory", 1, "", "")] * 2
        score = quality_score(pages, findings)
        self.assertEqual(score["method"], "layout-v2")
        self.assertEqual(score["score"], 96)
        pages[-1]["images"] = 1
        self.assertEqual(quality_score(pages, findings)["score"], 98)
        self.assertEqual(quality_score(pages[:2], [])["score"], 100)

    def test_recommendations_are_read_only_and_respect_settings(self):
        text = "---\ntitle: Demo\nabstract: Sample\n---\n\n## Part\n\nText"
        self.md.write_text(text, encoding="utf-8")
        tips = measure_document(self.md)["recommendations"]
        self.assertEqual(tips[0]["value"], "academic")
        self.assertEqual(self.md.read_text(encoding="utf-8"), text)
        (self.root / "typeset.yaml").write_text("theme: minimal\n", encoding="utf-8")
        self.assertEqual(measure_document(self.md)["recommendations"], [])
