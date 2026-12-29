"""Physical PDF destinations and the opt-in page index."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from pypdf import PdfReader

from typeset_mcp.audit import audit_pdf
from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown
from typeset_mcp.errors import TypesetError
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.pageindex import _excerpt
from typeset_mcp.measure import measure_document
from typeset_mcp.project import typeset_project
from typeset_mcp.quality import page_geometry


def targets(reader, number):
    pages = {page.indirect_reference.idnum: i for i, page in enumerate(reader.pages, 1)}
    return [pages[ref.get_object()["/Dest"][0].idnum]
            for ref in reader.pages[number - 1].get("/Annots", [])
            if "/Dest" in ref.get_object()]


class PageIndexTest(unittest.TestCase):
    def setUp(self):
        repo = Path(__file__).resolve().parents[1]
        set_cache_dir(repo / ".typst/cache")
        (repo / ".tmp").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=repo / ".tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.md = self.root / "doc.md"

    def write(self, config, body="## Start\n\nA complete sentence for the introduction."):
        self.md.write_text(f"---\nlang: en\n{config}\n---\n\n{body}\n", encoding="utf-8")

    def test_default_off_and_document_overrides_project_switch(self):
        for config in ("", "pageIndex: false"):
            if config:
                (self.root / "typeset.yaml").write_text("pageIndex: true\n", encoding="utf-8")
            self.write(config)
            self.assertNotIn("estimatedIndexPages", measure_document(self.md))
            r = typeset_markdown(self.md)
            self.assertNotIn("pageIndex", r)
            self.assertEqual(r["pages"], 1)
            self.assertNotIn("ts-page-index", Path(r["typstSource"]).read_text(encoding="utf-8"))

    def test_excerpts_prefer_observations_over_commands_and_timestamps(self):
        result = "The monitor met the sampling requirement at 30 Hz."
        self.assertEqual(_excerpt(["Capture", "tool --list # List every camera",
                                   "tool --capture --duration 5 # Start recording", result],
                                  ["Capture"]), result)
        self.assertEqual(_excerpt(["Elapsed... 0.0s / 3.2s / 5.4s / ... / 7.2s", result], []), result)

    def test_excerpts_keep_complete_sequences_in_long_paragraphs(self):
        flow = "测量等待十秒 → 确认无响应 → 终止本次测量"
        lines = ["正常情况下设备会立即确认请求，不能直接测试长时间未响应的情况；"
                 "因此额外进行离线测试，过程如下：" + flow + "，具体结果如下："]
        self.assertEqual(_excerpt(lines, []), flow)

    def test_every_row_and_return_link_resolves_after_pagination(self):
        pages = [f"## Unit {i}\n\nThe current physical page contains token{i}."
                 for i in range(1, 12)]
        self.write("pageIndex: true\npagination: balanced\nstyle: modern\nrunningHeader: true",
                   "\n\n::: pagebreak\n\n".join(pages))
        plan = measure_document(self.md)
        self.assertEqual(plan["estimatedIndexPages"], 2)
        r = typeset_markdown(self.md)
        pdf = Path(r["output"])
        reader = PdfReader(pdf)
        self.assertEqual(r["pageIndex"]["sourcePages"], 11)
        self.assertEqual(r["pageIndex"]["returnLinks"], 11)
        self.assertEqual(r["pagination"]["selectedPages"], 11)
        self.assertEqual(r["pages"], 13)
        self.assertEqual(r["bytes"], pdf.stat().st_size)
        self.assertEqual(r["fingerprint"], hashlib.sha256(pdf.read_bytes()).hexdigest())
        self.assertEqual(targets(reader, 12), list(range(1, 7)))
        self.assertEqual(targets(reader, 13), list(range(7, 12)))
        for n in range(1, 12):
            index = 12 if n <= 6 else 13
            self.assertEqual(targets(reader, n), [index])
            self.assertIn(f"token{n}.", reader.pages[index - 1].extract_text())
        self.assertEqual(audit_pdf(pdf)["metrics"]["linksInternal"], 22)
        other = self.root / "rebuilt.pdf"
        compile_pdf(Path(r["typstSource"]), other)
        self.assertEqual(targets(PdfReader(other), 13), list(range(7, 12)))

    def test_compact_and_no_backlinks_are_independent(self):
        self.write("theme: report\ntitle: Book\noutline: false\npageIndex: true\n"
                   "indexSummaries: false\nindexBacklinks: false")
        r = typeset_markdown(self.md)
        reader = PdfReader(r["output"])
        self.assertEqual(r["pages"], 3)
        self.assertEqual(targets(reader, 2), [])
        self.assertEqual(targets(reader, 3), [1, 2])
        self.assertNotIn("complete sentence", reader.pages[-1].extract_text())
        self.assertEqual(audit_pdf(Path(r["output"]))["quality"]["score"], 100)

    def test_book_override_is_plain_text(self):
        (self.root / "one.md").write_text("# Alpha\n\nOriginal chapter prose.", encoding="utf-8")
        manifest = self.root / "book.yaml"
        manifest.write_text("theme: report\ntitle: Manual\nlang: en\noutline: false\n"
                            "chapters: [one.md]\npageIndex: true\npageSummaries:\n"
                            "  '2': 'Literal #pagebreak() $ @ \"quote\"'\n", encoding="utf-8")
        r = typeset_project(manifest)
        reader = PdfReader(r["output"])
        self.assertEqual(r["pageIndex"]["customPages"], [2])
        self.assertEqual(len(reader.pages), 3)
        text = reader.pages[-1].extract_text()
        self.assertIn("Literal #pagebreak()", text)
        self.assertNotIn("Original chapter prose", text)

    def test_images_without_text_and_short_slides(self):
        Image.new("RGB", (200, 100), "green").save(self.root / "shot.png")
        self.write("pageIndex: true", "![](shot.png)")
        r = typeset_markdown(self.md)
        self.assertIn("Image page", PdfReader(r["output"]).pages[-1].extract_text())
        self.write("theme: beamer\ntitle: Talk\npageIndex: true",
                   "\n\n".join(f"## Part {i}\n\nSlide content." for i in range(5)))
        r = typeset_markdown(self.md)
        reader = PdfReader(r["output"])
        self.assertEqual(r["pageIndex"]["pages"], 2)
        self.assertEqual(reader.pages[0].mediabox, reader.pages[-1].mediabox)
        self.assertEqual(targets(reader, 7) + targets(reader, 8), list(range(1, 7)))

    def test_invalid_settings_and_out_of_range_override(self):
        for bad in ("pageIndex: 'false'", "pageSummaries: {0: bad}", "pageSummaries: {2: 5}"):
            self.write(bad)
            self.assertFalse(validate_markdown(self.md)["ok"])
        self.write("pageIndex: true\npageSummaries: {2: Wrong}")
        with self.assertRaises(TypesetError) as error:
            typeset_markdown(self.md)
        self.assertEqual(error.exception.code, "INVALID_PAGE")

    def test_long_identifier_respects_the_index_column(self):
        self.write("pageIndex: true\npageSummaries:\n  1: " + "W" * 270)
        r = typeset_markdown(self.md)
        last = page_geometry(Path(r["output"]))[-1]
        self.assertFalse(last["overflow"])
        self.assertLess(last["rightmost"], 535)

    def test_failure_keeps_the_unindexed_draft_pair(self):
        (self.root / "custom.typ").write_text("#set page(foreground: none)", encoding="utf-8")
        self.write("pageIndex: true\nstylesheet: custom.typ")
        with self.assertRaises(TypesetError) as error:
            typeset_markdown(self.md)
        self.assertEqual(error.exception.code, "PAGE_INDEX_LINK")
        self.assertEqual(len(PdfReader(self.root / "doc.build.pdf").pages), 1)
        self.assertNotIn("ts-page-index", (self.root / "doc.build.typ").read_text("utf-8"))
