"""End-to-end regressions for image geometry, page selection and score receipts."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter

from typeset_mcp.audit import audit_pdf
from typeset_mcp.engine import compile_layout, set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import markdown_to_typst
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.measure import measure_document
from typeset_mcp.project import typeset_project
from typeset_mcp.quality import near_empty_pages, page_geometry, pagination_cost, quality_score
from typeset_mcp.template import create_project

REPO = Path(__file__).resolve().parents[1]


class LayoutOptionsTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        scratch = REPO / ".tmp"
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.md = self.root / "sample.md"

    def write(self, options, body):
        self.md.write_text(f"---\ntitle: Sample\nlang: en\n{options}\n---\n\n{body}\n",
                           encoding="utf-8")

    def images(self, *sizes):
        for i, size in enumerate(sizes):
            Image.new("RGB", size, (80, 110+i, 150)).save(self.root / f"{i}.png")
        return "\n\n".join(f"![View {i}]({i}.png)" for i in range(len(sizes)))

    def bounds(self, result):
        boxes = []
        with pdfium.PdfDocument(result["output"]) as doc:
            for number, page in enumerate(doc, 1):
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                    x, y, right, top = obj.get_bounds()
                    boxes.append((number, x, y, right - x, top - y))
                page.close()
        return boxes

    def test_adaptive_grid_keeps_shared_caption_reference_and_icon_sizes(self):
        self.images((1600, 960), (1920, 1024), (1024, 1024), (1024, 1024))
        self.write("style: editorial\nbuildDir: draft",
                   "Visual examples.\n\n![](0.png)\n\n![](1.png)\n\n![](2.png)\n\n"
                   "![Art examples](3.png){#fig-examples}\n\nSee {{@fig-examples}}.")
        plan = measure_document(self.md)
        self.assertEqual([len(row) for row in plan["imageRows"]], [2, 2])
        result = typeset_markdown(self.md)
        self.assertEqual(result["pages"], 1)
        self.assertEqual(plan["estimatedPages"], 1)
        boxes = self.bounds(result)
        self.assertEqual(len(boxes), 4)
        self.assertAlmostEqual(boxes[2][3], boxes[3][3], delta=.01)
        self.assertAlmostEqual(boxes[2][2], boxes[3][2], delta=.01)
        self.assertLess(boxes[2][3], 230)
        self.assertGreater(boxes[0][2], boxes[2][2] + boxes[2][4])
        for box, info in zip(boxes, plan["images"]):
            self.assertAlmostEqual(box[3], info["fitWidthPt"], delta=.02)
        text = " ".join(PdfReader(result["output"]).pages[0].extract_text().split())
        self.assertEqual(text.count("Art examples"), 1)
        self.assertEqual(text.count("Figure 1"), 2)

    def test_adaptive_uses_adjacent_prose_and_honours_manual_dimensions(self):
        self.images((420, 928))
        pic = "![Structure](0.png)"
        for trailer in ("", "{#fig-data}"):
            with self.subTest(trailer=trailer):
                self.write("imageLayout: adaptive", f"Before.\n\n{pic}{trailer}\n\nAfter.")
                info = measure_document(self.md)["images"][0]
                box, = self.bounds(typeset_markdown(self.md))
                self.assertAlmostEqual(box[4], 700 * .55, delta=1)
                self.assertAlmostEqual(box[3] / box[4], 420 / 928, places=4)
                self.assertAlmostEqual(box[4], info["fitHeightPt"], delta=.02)
                self.assertAlmostEqual(box[1] + box[3] / 2, 595.28 / 2, delta=.1)
        self.write("", pic + "{height=515pt}{#fig-data}")
        self.assertAlmostEqual(self.bounds(typeset_markdown(self.md))[0][4], 515, delta=.1)
        self.write("imageLayout: single", pic)
        self.assertGreater(self.bounds(typeset_markdown(self.md))[0][4], 650)

    def test_page_end_fit_has_a_readability_floor(self):
        self.images((420, 928))
        for height in (216, 340):
            self.write("", "# Sample\n\n![Manual](0.png){height=" + str(height) +
                       "pt}\n\n![Details](0.png){#fig-b}")
            planned = measure_document(self.md)["images"][1]["fitHeightPt"]
            first, last = self.bounds(typeset_markdown(self.md))
            self.assertAlmostEqual(first[4], height, delta=.1)
            if height == 216:
                self.assertEqual(last[0], 1)
                self.assertGreaterEqual(last[4], planned * .85)
                self.assertLess(last[4], planned - 1)
            else:
                self.assertEqual(last[0], 2)
                self.assertAlmostEqual(last[4], planned, delta=.02)

    def test_adaptive_respects_independent_labels_and_page_breaks(self):
        self.images((640, 640))
        self.write("", "![First](0.png){#fig-a}\n\n![Second](0.png){#fig-b}\n\n"
                   "::: pagebreak\n\n![](0.png)\n\n::: pagebreak\n\n![](0.png)")
        plan = measure_document(self.md)
        self.assertTrue(all(len(row) == 1 for row in plan["imageRows"]))
        result = typeset_markdown(self.md)
        boxes = self.bounds(result)
        self.assertEqual(len(boxes), 4)
        self.assertLess(boxes[2][0], boxes[3][0])
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(result["output"]).pages).split())
        self.assertIn("Figure 1: First", text)
        self.assertIn("Figure 2: Second", text)

    def test_portraits_share_height_and_preserve_aspect(self):
        self.write("imageLayout: auto\nstyle: modern", self.images((400, 900), (500, 900)))
        rows = measure_document(self.md)["imageRows"]
        self.assertEqual([len(r) for r in rows], [2])
        first, second = self.bounds(typeset_markdown(self.md))
        self.assertAlmostEqual(first[2], second[2], delta=.1)
        self.assertAlmostEqual(first[4], second[4], delta=.1)
        self.assertAlmostEqual(first[3] / first[4], 4/9, places=3)
        self.assertAlmostEqual(second[3], rows[0][1]["widthPt"], delta=.1)
        self.assertGreater(second[1], first[1] + first[3] + 11)

    def test_auto_keeps_wide_screenshots_large_pairs_can_override(self):
        body = self.images((900, 450), (960, 540))
        self.write("imageLayout: auto", body)
        self.assertEqual(len(measure_document(self.md)["imageRows"]), 2)
        first, second = self.bounds(typeset_markdown(self.md))
        self.assertGreater(second[3], 460)
        self.assertAlmostEqual(first[3] / second[3], 900 / 960, places=3)
        self.write("imageLayout: pairs", body)
        first, second = self.bounds(typeset_markdown(self.md))
        self.assertAlmostEqual(first[3] + second[3], 470.56-12, delta=.1)

    def test_terminal_crops_use_one_pixel_scale(self):
        for layout, factor in (("", 1), ("", 2), ("imageLayout: auto", 2), ("imageLayout: pairs", 1)):
            with self.subTest(layout=layout, factor=factor):
                sizes = ((400 * factor, 200 * factor), (600 * factor, 250 * factor))
                self.write(layout, self.images(*sizes))
                plan = measure_document(self.md)["images"]
                a, b = self.bounds(typeset_markdown(self.md))
                self.assertAlmostEqual(a[3] / b[3], 2 / 3, places=4)
                self.assertAlmostEqual(a[4] / b[4], 4 / 5, places=4)
                self.assertAlmostEqual(plan[0]["pointsPerPixel"], plan[1]["pointsPerPixel"], places=4)
                for box, item in zip((a, b), plan):
                    self.assertAlmostEqual(box[3], item["fitWidthPt"], delta=.02)
                    self.assertAlmostEqual(box[4], item["fitHeightPt"], delta=.02)
                if not layout and factor == 1:
                    self.assertAlmostEqual(a[3], 300, delta=.01)

    def test_independent_captions_preserve_terminal_scale_and_references(self):
        self.images((800, 400), (1200, 500))
        self.write("style: editorial", "![Before](0.png){#fig-before}\n\nStatus.\n\n"
                   "![After](1.png){#fig-after}\n\nSee {{@fig-before}} and {{@fig-after}}.")
        plan = measure_document(self.md)
        result = typeset_markdown(self.md)
        a, b = self.bounds(result)
        self.assertAlmostEqual(a[3] / b[3], 2 / 3, places=4)
        self.assertEqual(plan["images"][0]["pointsPerPixel"], plan["images"][1]["pointsPerPixel"])
        for box, info in zip((a, b), plan["images"]):
            self.assertAlmostEqual(box[3], info["fitWidthPt"], delta=.02)
            self.assertEqual(info["pageFitMinScale"], 1)
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(result["output"]).pages).split())
        self.assertEqual(text.count("Figure 1"), 2)
        self.assertEqual(text.count("Figure 2"), 2)

    def test_labelled_crop_shares_scale_with_unlabelled_peer_only_in_its_section(self):
        self.images((800, 400), (1200, 500))
        self.write("", "![Before](0.png){#fig-before}\n\n![After](1.png)\n\n"
                   "## Other session\n\n![Another](0.png){#fig-other}")
        plan = measure_document(self.md)
        a, b, c = self.bounds(typeset_markdown(self.md))
        self.assertAlmostEqual(a[3] / b[3], 2 / 3, places=4)
        self.assertGreater(c[3], 460)
        self.assertEqual(plan["images"][2]["pageFitMinScale"], .85)

    def test_adaptive_rows_follow_source_order_across_layout_types(self):
        self.images((800, 400), (420, 928), (1200, 500))
        self.write("", "![First](0.png){#fig-a}\n\n![Tall](1.png){#fig-b}\n\n"
                   "![Last](2.png){#fig-c}")
        rows = measure_document(self.md)["imageRows"]
        self.assertEqual([row[0]["path"] for row in rows], ["0.png", "1.png", "2.png"])

    def test_encoded_and_literal_percent_image_paths(self):
        from urllib.parse import quote

        for filename, target in [("终端 截图.png", quote("终端 截图.png")),
                                 ("literal%20name.png", "literal%20name.png")]:
            with self.subTest(filename=filename):
                Image.new("RGB", (400, 200)).save(self.root / filename)
                self.write("", f"![Terminal]({target})")
                plan = measure_document(self.md)
                self.assertTrue(plan["validationOk"])
                self.assertEqual(plan["images"][0]["fitWidthPt"], 300)
                box, = self.bounds(typeset_markdown(self.md))
                self.assertAlmostEqual(box[3], 300, delta=.02)

    def test_section_scale_handles_captions_and_manual_exceptions(self):
        self.images((800, 400), (1200, 500))
        self.write("", "![Step](0.png)\n\nCaption.\n\n![Next](1.png)\n\n"
                   "![Manual](1.png){height=60pt}\n\n## New section\n\n![Step](0.png)")
        first, second, manual, independent = self.bounds(typeset_markdown(self.md))
        self.assertAlmostEqual(first[3] / second[3], 2/3, places=4)
        self.assertAlmostEqual(manual[4], 60, delta=.1)
        self.assertGreater(independent[3], 470)
        plan = measure_document(self.md)["images"]
        self.assertTrue(plan[2]["explicitSize"])
        self.assertAlmostEqual(plan[0]["fitWidthPt"], first[3], delta=.02)
        self.assertAlmostEqual(plan[3]["fitWidthPt"], independent[3], delta=.02)

    def test_default_screenshots_share_slide_scale(self):
        self.write("theme: beamer\nstyle: modern", "## Logs\n\n" + self.images((400, 200), (600, 250)))
        a, b = self.bounds(typeset_markdown(self.md))
        self.assertEqual((a[0], b[0]), (2, 2))
        self.assertAlmostEqual(a[3] / b[3], 2 / 3, places=4)
        self.assertGreater(b[2], 40)

    def test_extremes_never_shrink_normal_screenshots_or_overflow(self):
        sizes = ((400, 200), (4800, 100), (320, 6400), (3200, 2000), (600, 250))
        body = self.images(*sizes)
        for layout in ("", "imageLayout: auto"):
            with self.subTest(layout=layout):
                self.write(layout, body)
                plan = measure_document(self.md)
                self.assertEqual(sum(r["code"] == "IMAGE_DETAIL_RISK" for r in plan["risks"]), 3)
                boxes = self.bounds(typeset_markdown(self.md))
                self.assertEqual(len(boxes), len(sizes))
                self.assertAlmostEqual(boxes[0][3], 300, delta=.1)
                self.assertAlmostEqual(boxes[-1][3], 450, delta=.1)
                for (_, x, y, w, h), (px, py) in zip(boxes, sizes):
                    self.assertGreaterEqual(y, 70)
                    self.assertLessEqual(y+h, 772)
                    self.assertLessEqual(x+w, 534)
                    self.assertAlmostEqual(w / h, px / py, delta=.01)

    def test_custom_technical_cover_image_with_build_dir(self):
        self.images((1200, 300))
        self.write("theme: report\ncover: technical\ncoverImage: 0.png\nbuildDir: drafts", "## First\n\nText")
        box, = self.bounds(typeset_markdown(self.md))
        self.assertEqual(box[0], 1)
        self.assertAlmostEqual(box[3] / box[4], 4, delta=.01)
        self.write("theme: report\ncover: B\ncoverImage: missing.png", "## First")
        self.assertFalse(validate_markdown(self.md)["ok"])

    def test_icon_is_not_magnified_and_manual_sizing_wins(self):
        body = self.images((24, 24), (900, 450))
        self.write("imageLayout: pairs", body + "\n\n![Manual](0.png){width=64pt}")
        icon, wide, manual = self.bounds(typeset_markdown(self.md))
        self.assertAlmostEqual(icon[3], 18, delta=.1)
        self.assertGreater(wide[3], 430)
        self.assertAlmostEqual(manual[3], 64, delta=.1)

    def test_slide_group_fits_below_heading(self):
        self.write("theme: beamer\nstyle: modern\nimageLayout: pairs",
                   "## Overview\n\n" + self.images(*[(680, 360)] * 4))
        result = typeset_markdown(self.md)
        self.assertEqual(result["pages"], 2)
        boxes = self.bounds(result)
        self.assertEqual(len(boxes), 4)
        for page, x, y, w, h in boxes:
            self.assertEqual(page, 2)
            self.assertGreater(y, 40)
            self.assertLess(y + h, 400)

    def test_academic_full_width_diagram_and_byline(self):
        body = self.images((1000, 300)) + "\n\n*View 0: Results for all teams.*\n\n"
        self.write("theme: academic\nstyle: mono\nimageLayout: auto\nauthor: Li\n"
                   "authorNotes:\n  Li: Contact person\naffiliation: Lab\n"
                   "abstract: Example abstract\nkeywords: [one, two]",
                   "## Introduction\n\n" + body + "Example body. " * 400)
        estimate = measure_document(self.md)
        self.assertAlmostEqual(estimate["textWidthPt"], 227.28)
        self.assertTrue(estimate["imageRows"][0][0]["spansColumns"])
        result = typeset_markdown(self.md)
        pages = PdfReader(result["output"]).pages
        first = pages[0].extract_text()
        for part in ["Contact person", "Lab", "Example abstract", "Keywords", "Introduction"]:
            self.assertIn(part, first)
        boxes = self.bounds(result)
        self.assertEqual(len(boxes), 1)
        self.assertGreater(boxes[0][3], 460)
        self.assertIn("View 0", pages[boxes[0][0]-1].extract_text())

    def test_math_in_floating_caption_is_scanned(self):
        body = self.images((900, 300)) + "\n\n*View 0: $x+1$.*"
        source = markdown_to_typst(body, {"theme": "academic", "title": "Paper",
                                          "imageLayout": "auto"}, self.root)
        self.assertIn('#import "@preview/mitex:', source)

    def test_balanced_compiles_a_consistent_winner(self):
        self.write("pagination: balanced\nstyle: editorial\nbuildDir: drafts",
                   "# Sample\n\n" + "Example text for the page. " * 720)
        result = typeset_markdown(self.md)
        info = result["pagination"]
        self.assertEqual(info["attempts"], 3)
        candidates = {c["name"]: c for c in info["candidates"]}
        self.assertEqual(set(candidates), {"normal", "compact", "open"})
        self.assertEqual(candidates[info["selected"]]["pages"], result["pages"])
        self.assertEqual(candidates[info["selected"]]["sparsePages"], info["afterSparse"])
        self.assertLessEqual(result["pages"], info["beforePages"])
        pdf = Path(result["output"])
        self.assertEqual(result["fingerprint"], hashlib.sha256(pdf.read_bytes()).hexdigest())
        self.assertEqual(result["bytes"], pdf.stat().st_size)
        self.assertEqual(len(PdfReader(pdf).pages), result["pages"])
        source = Path(result["typstSource"]).read_text("utf-8")
        self.assertIn("Noto Serif SC", source)
        self.assertEqual("pagination slot" in source, info["selected"] == "normal")

    def test_balanced_avoids_nearly_empty_interior_and_breaks_ties_on_tail(self):
        def pages(*depths):
            return [dict(page=i, depth=d, landscape=False, contents=False, overflow=False)
                    for i, d in enumerate(depths, 1)]

        normal = pages(.1, .9, .8, .9, .4, .6)
        compact = pages(.1, .9, .057, .98, .044)
        self.assertEqual(near_empty_pages(compact), [3, 5])
        self.assertLess(pagination_cost(normal), pagination_cost(compact))
        # A short ending does not outweigh a real page saving.
        short = pages(.1, .9, .9, .9, .044)
        self.assertLess(pagination_cost(short), pagination_cost(normal))
        self.assertLess(pagination_cost(pages(.1, .9, .9, .5, .6)), pagination_cost(short))
        compact[2]["contents"] = True
        compact[4]["landscape"] = True
        self.assertEqual(near_empty_pages(compact), [])
        normal[1]["overflow"] = True
        self.assertGreater(pagination_cost(normal), pagination_cost(short))

    def test_relaxed_table_keeps_header_rows_and_manual_break(self):
        settings = {"lang": "en", "style": "modern", "pagination": "balanced"}
        front = markdown_to_typst("Introduction.", settings, self.root)
        rows = "".join(f"[Item {i}], [Action {i} #linebreak() Note]," for i in range(27))
        source = (front + "\n#pagebreak()\n#table(columns: (160pt, 260pt),"
                  "table.header([Key],[Description])," + rows +
                  ")\n#pagebreak(weak: true)\nClosing.")
        typ, pdf = self.root / "book.typ", self.root / "book.pdf"
        info = compile_layout(source, typ, pdf, self.root, settings)["pagination"]
        self.assertEqual(info["selected"], "relaxed")
        self.assertEqual(info["selectedPages"], 4)
        self.assertEqual(info["attempts"], 4)
        self.assertLess(info["candidates"][0]["sparseDepths"][0],
                        page_geometry(pdf)[2]["depth"])
        self.assertIn("let ts-relax-tables = true", typ.read_text("utf-8"))
        pages = [p.extract_text() for p in PdfReader(pdf).pages]
        self.assertEqual(len(pages), 4)
        self.assertEqual(sum(p.count("Action") for p in pages), 27)
        for page in pages[1:3]:
            self.assertIn("Description", page)
        self.assertIn("Closing", pages[-1])
        self.assertNotIn("Action", pages[-1])

    def test_refinement_does_not_spend_a_saved_page(self):
        def pages(*depths):
            return [dict(page=i, depth=d, contents=False, landscape=False, overflow=False)
                    for i, d in enumerate(depths, 1)]

        self.write("style: modern\npagination: balanced", "Introduction.\n\n::: pagebreak\n\nEnd.")
        # An extra sheet would win the ordinary cost comparison by removing
        # a near-empty interior. The optional refinement cannot add a sheet.
        ordinary = pages(.9, .1, .1, .8)
        compact = pages(.9, .1, .8)
        relaxed = pages(.9, .8, .8, .8)
        self.assertLess(pagination_cost(relaxed), pagination_cost(compact))
        with patch("typeset_mcp.engine.page_geometry",
                   side_effect=[ordinary, compact, ordinary, relaxed]):
            result = typeset_markdown(self.md)
        info = result["pagination"]
        self.assertEqual(info["refinedFrom"], "compact")
        self.assertEqual(info["selected"], "compact")
        self.assertEqual(info["selectedPages"], 3)
        self.assertEqual(info["candidates"][-1]["name"], "relaxed")
        typ = Path(result["typstSource"]).read_text("utf-8")
        self.assertIn("spacing: 0.56em", typ)
        self.assertIn("let ts-relax-tables = false", typ)

    def test_academic_manifest_compiles(self):
        dest = self.root / "project"
        data = create_project(dest, "academic")
        result = typeset_project(dest / data["manifest"])
        self.assertEqual(result["pages"], 1)
        source = Path(result["typstSource"]).read_text("utf-8")
        self.assertIn("#set page(columns: 2)", source)
        self.assertIn("Low-ink", source)

    def test_bad_options_are_reported(self):
        self.write("pagination: shrink\nimageLayout: typo", "# Sample")
        self.assertEqual(validate_markdown(self.md)["errorCount"], 2)

    def test_score_cannot_mask_error_and_counts_all_pages(self):
        pdf = self.root / "empty.pdf"
        writer = PdfWriter()
        for _ in range(10):
            writer.add_blank_page(width=600, height=800)
        writer.write(pdf)
        report = audit_pdf(pdf)
        self.assertFalse(report["ok"])
        quality = report["quality"]
        self.assertLess(quality["score"], 50)
        self.assertGreaterEqual(quality["score"], 0)
        blank = next(d for d in quality["deductions"] if d["reason"] == "BLANK_PAGE")
        self.assertEqual(blank["count"], 10)

    def test_one_page_document_is_exempt_from_short_page_penalty(self):
        self.write("style: modern", "# Sample\n\nExample text.")
        self.assertEqual(audit_pdf(Path(typeset_markdown(self.md)["output"]))["quality"]["score"], 100)

    def test_short_page_score_ignores_running_footer(self):
        dest = self.root / "book"
        info = create_project(dest, "report")
        book = dest / info["manifest"]
        book.write_text(book.read_text("utf-8").replace("lang: zh", "lang: en"), encoding="utf-8")
        pdf = Path(typeset_project(book)["output"])
        geometry = page_geometry(pdf)
        self.assertLess(geometry[2]["depth"], .6)
        self.assertTrue(geometry[1]["contents"])
        impact = quality_score(geometry, [])["deductions"]
        self.assertEqual(impact[0]["pages"], [3])
        self.assertEqual(impact[0]["reason"], "SHORT_INTERIOR_PAGE")

    def test_paired_image_caption_and_unicode_paths_in_measurement(self):
        self.images((450, 400), (400, 360))
        (self.root / "0.png").rename(self.root / "图.png")
        self.write("imageLayout: pairs", "![First](图.png)\n![Second](1.png)")
        self.assertEqual(measure_document(self.md)["imageRows"][0][0]["path"], "图.png")
        page = PdfReader(typeset_markdown(self.md)["output"]).pages[0]
        self.assertIn("(1) First", page.extract_text())
        self.assertIn("(2) Second", page.extract_text())

    def test_short_table_moves_together(self):
        (self.root / "small.typ").write_text(
            "#set page(width: 280pt, height: 240pt, margin: 20pt)\n", encoding="utf-8")
        body = ("Paragraph.\n\n" * 6 + "| Group | Item |\n|---|---|\n"
                + "| FIRST | One |\n| NEXT | Two |\n| LAST | Three |")
        self.write("stylesheet: small.typ\nstyle: modern", body)
        pages = PdfReader(typeset_markdown(self.md)["output"]).pages
        self.assertGreater(len(pages), 1)
        self.assertTrue(any("FIRST" in p.extract_text() and "LAST" in p.extract_text() for p in pages))
