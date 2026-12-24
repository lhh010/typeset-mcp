"""Exercise real Typst output, the read-only estimate and lossless capture seams."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw
from pypdf import PdfReader

from typeset_mcp.audit import audit_pdf
from typeset_mcp.engine import set_cache_dir, typeset_markdown
from typeset_mcp.longimages import _ranges, plan_strips
from typeset_mcp.layout import image_area
from typeset_mcp.mdconvert import convert_markdown_body
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.measure import measure_document
from typeset_mcp.project import typeset_project


class LongImageTest(unittest.TestCase):
    def setUp(self):
        repo = Path(__file__).resolve().parents[1]
        set_cache_dir(repo / ".typst" / "cache")
        scratch = repo / ".tmp"
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.md = self.root / "logs.md"
        self.png = self.root / "log.png"
        with Image.new("RGB", (500, 2100), "white") as image:
            draw = ImageDraw.Draw(image)
            for y in range(0, 2100, 20):
                draw.rectangle((10, y, 440, y + 10), fill=(y % 251, 40, 50))
            image.save(self.png)

    def write(self, options="", body="![Log](log.png)"):
        self.md.write_text(f"---\nlang: en\n{options}\n---\n\n{body}\n", encoding="utf-8")

    def test_fit_is_default_and_manual_images_are_exempt(self):
        for options, attrs in [("", ""), ("longImages: split", "{width=50pt}"),
                               ("longImages: split\ntheme: beamer", "")]:
            self.write(options, "# Demo\n\n![Log](log.png)" + attrs)
            self.assertNotIn("parts", measure_document(self.md)["images"][0])
        self.assertFalse((self.root / ".typeset-assets").exists())
        self.write("longImages: chop")
        self.assertFalse(validate_markdown(self.md)["ok"])

    def test_split_png_reconstructs_entire_image_and_caches_by_content(self):
        original = self.png.read_bytes()
        self.write("longImages: split\nbuildDir: builds",
                   "![Log](log.png)\n\n::: pagebreak\n\nAppendix.")
        plan = measure_document(self.md)
        self.assertEqual(plan["images"][0]["parts"], 3)
        self.assertEqual(plan["estimatedPages"], 4)
        cache = self.root / ".typeset-assets"
        self.assertFalse(cache.exists())
        result = typeset_markdown(self.md)
        self.assertEqual(result["pages"], 4)
        self.assertTrue(audit_pdf(Path(result["output"]))["ok"])
        pages = PdfReader(result["output"]).pages
        for i, page in enumerate(pages[:3], 1):
            self.assertIn(f"({i}/3)", "".join(page.extract_text().split()))
        self.assertIn("Appendix", pages[3].extract_text())
        self.assertEqual(original, self.png.read_bytes())
        pieces = sorted(cache.glob("strip-*.png"))
        self.assertEqual(len(pieces), 3)
        with Image.open(self.png) as image:
            y = 0
            for path in pieces:
                with Image.open(path) as crop:
                    expected = image.crop((0, y, image.width, y + crop.height))
                    self.assertIsNone(ImageChops.difference(expected, crop).getbbox())
                    y += crop.height
            self.assertEqual(y, image.height)
        Image.new("RGB", (500, 2100), "blue").save(self.png)
        typeset_markdown(self.md)
        self.assertEqual(len(list(cache.glob("strip-*.png"))), 6)

    def test_busy_seams_repeat_pixels_and_huge_captures_are_bounded(self):
        with Image.new("RGB", (80, 3200), "white") as im:
            ImageDraw.Draw(im).line((10, 0, 10, 3199), fill="black")
            segments = list(_ranges(im, 4))
            self.assertEqual((segments[0][0], segments[-1][1]), (0, im.height))
            for (_, end), (start, _) in zip(segments, segments[1:]):
                self.assertEqual(end - start, 32)
        self.assertEqual(plan_strips(self.png, 100, 100000, 470, 700).count, 24)

    def test_gallery_and_chapter_builds_support_splits(self):
        self.png.rename(self.root / "长图.png")
        self.write("imageLayout: pairs\nlongImages: split", "# Logs\n\n![Log](长图.png)")
        self.assertEqual(measure_document(self.md)["imageRows"][0][0]["parts"], 3)
        self.assertEqual(typeset_markdown(self.md)["pages"], 3)
        manifest = self.root / "book.yaml"
        manifest.write_text("title: Logs\nlang: en\nlongImages: split\nchapters: [logs.md]\n",
                            encoding="utf-8")
        result = typeset_project(manifest)
        self.assertIn("(3/3)", "".join(PdfReader(result["output"]).pages[-1].extract_text().split()))

    def test_pieces_do_not_waste_a_page_between_them(self):
        # Each piece is drawn unbreakable, so whatever a piece leaves unused at
        # the foot of its page is lost. At the old budget of 78% a 3000pt capture
        # needed six pieces and left 1200pt empty in total, nearly two pages.
        tall = self.root / "tall.png"
        with Image.new("RGB", (500, 4000), "white") as image:
            draw = ImageDraw.Draw(image)
            for y in range(0, 4000, 20):
                draw.rectangle((10, y, 440, y + 10), fill=(y % 251, 40, 50))
            image.save(tall)
        plan = plan_strips(tall, 500 * .75, 4000 * .75, 470, 700)
        self.assertIsNotNone(plan)
        _, body_height = image_area("minimal")
        unused = plan.count * body_height - plan.height
        self.assertLess(
            unused, body_height,
            f"{plan.count} pieces leave {unused:.0f}pt unused, more than one page",
        )

    def test_a_capture_just_over_a_piece_boundary_is_not_cut_into_an_extra_piece(self):
        # The piece count rounds up, so a capture needing 6.06 pieces used to be
        # cut into seven, each a ninth shorter, and the document gained a page.
        # Counting against 90% of the body height lets six pieces carry it. At
        # 88% the same capture took seven; measured across twelve capture sizes,
        # the higher value was never worse and saved a page here.
        narrow = self.root / "narrow.png"
        with Image.new("RGB", (700, 5549), "white") as image:
            draw = ImageDraw.Draw(image)
            for y in range(0, 5549, 20):
                draw.rectangle((10, y, 640, y + 10), fill=(y % 251, 40, 50))
            image.save(narrow)
        plan = plan_strips(narrow, 700 * .75, 5549 * .75, 471, 700)
        self.assertIsNotNone(plan)
        # Assert the outcome, not a formula over the module's own constant: a
        # formula would move with the constant and could never fail. This
        # capture is 3734pt tall, 6.06 pieces at 88% and 5.93 at 90%.
        self.assertEqual(plan.count, 6)
        self.assertLessEqual(
            plan.height / plan.count,
            700 * .96,
            "an even piece would not fit the page with its caption",
        )

    def test_pagebreak_is_weak_and_literal_in_examples(self):
        marker = "\n\n::: pagebreak\n\n"
        self.write(body=marker + "One" + marker * 2 + "Two" + marker)
        self.assertEqual(measure_document(self.md)["manualBreaks"], 1)
        self.assertEqual(typeset_markdown(self.md)["pages"], 2)
        examples = "~~~text\n::: pagebreak\n~~~\n\n`::: pagebreak`\n\n> ::: pagebreak"
        self.assertNotIn("#pagebreak(", convert_markdown_body(examples))
