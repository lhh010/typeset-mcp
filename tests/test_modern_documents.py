"""Exercise the modern design through Markdown, local defaults and manifests."""

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from typeset_mcp.audit import audit_pdf
from typeset_mcp.engine import compile_pdf, set_cache_dir, typeset_markdown
from typeset_mcp.mdconvert import convert_markdown_body
from typeset_mcp.mdlint import validate_markdown
from typeset_mcp.project import typeset_project
from typeset_mcp.template import create_project

REPO = Path(__file__).resolve().parents[1]


class ModernDocumentsTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        scratch = REPO / ".tmp"
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def build(self, options, body="## Results\n\nBody text."):
        path = self.root / "document.md"
        path.write_text(f"---\ntitle: Field notes\nlang: en\n{options}\n---\n\n{body}\n",
                        encoding="utf-8")
        receipt = typeset_markdown(path)
        source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
        return source, PdfReader(receipt["output"]).pages

    def test_local_defaults_and_outline_override(self):
        (self.root / "typeset.yaml").write_text(
            "theme: report\nstyle: modern\naccent: teal\noutline: true\n", encoding="utf-8")
        source, pages = self.build("outline: false\nreportNo: RN-21\nfooter: Draft")
        self.assertIn("style: modern (sans, accent: teal)", source)
        self.assertEqual(len(pages), 2)
        self.assertIn("RN-21", pages[0].extract_text())
        self.assertNotIn("Draft", pages[0].extract_text())
        self.assertIn("Draft", pages[1].extract_text())
        self.assertIn("2/2", "".join(pages[1].extract_text().split()))

    def test_report_has_linked_contents_and_cover_notes(self):
        _, pages = self.build("theme: report\nstyle: modern\nauthor: Mia\nauthorNotes:\n  Mia: Editor")
        self.assertEqual(len(pages), 3)
        self.assertIn("Editor", pages[0].extract_text())
        self.assertIn("Results", pages[1].extract_text())
        self.assertTrue(pages[1].get("/Annots"))

    def test_explicit_minimal_cover_and_no_numbering(self):
        source, pages = self.build("style: modern\ntheme: report\ncover: minimal\nnumbering: false")
        self.assertEqual(len(pages), 1)
        self.assertNotIn("#ts-cover(", source)
        self.assertNotIn("1/1", "".join(pages[0].extract_text().split()))

    def test_alerts_keep_body_markup_and_lists(self):
        kinds = ["NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"]
        body = "\n\n".join(f"> [!{kind}]\n> **Item** {i} with `code`." for i, kind in enumerate(kinds))
        body += "\n\n> [!TIP] Also try\n>\n> - More text\n\n> A quotation"
        source, pages = self.build("style: modern", body)
        self.assertEqual(source.count("#ts-alert("), 6)
        self.assertIn("#quote(block: true)", source)
        text = " ".join(p.extract_text() for p in pages)
        self.assertIn("More text", text)
        self.assertIn("Also try", text)
        for kind in kinds:
            self.assertIn(kind.title(), text)
            self.assertNotIn("[!" + kind, text)

    def test_examples_and_unknown_alerts_are_literal(self):
        md = "```md\n> [!TIP]\n> inside a fence\n```\n\n> [!OTHER]\n> unknown"
        self.assertNotIn("#ts-alert(", convert_markdown_body(md, modern=True))
        self.assertNotIn("#ts-alert(", convert_markdown_body("> [!TIP]\n> classic"))

    def test_slide_numbers_and_progress(self):
        body = "## Alpha\n\nOne.\n\n## Beta\n\nTwo."
        source, pages = self.build("style: modern\ntheme: beamer", body)
        self.assertEqual(len(pages), 3)
        self.assertIn("counter(page).final()", source)
        for i in (2, 3):
            self.assertIn(f"{i}/3", "".join(pages[i-1].extract_text().split()))
        source, pages = self.build("style: modern\ntheme: beamer\nnumbering: false", body)
        self.assertNotIn("counter(page).final()", source)
        self.assertEqual(len(pages), 3)

    def test_modern_project_templates(self):
        for template, expected in (("report", 4), ("slides", 3)):
            with self.subTest(template=template):
                directory = self.root / template
                info = create_project(directory, template)
                manifest = directory / info["manifest"]
                with manifest.open("a", encoding="utf-8") as stream:
                    stream.write("fontFamily: serif\n")
                receipt = typeset_project(manifest)
                self.assertEqual(receipt["pages"], expected)
                source = Path(receipt["typstSource"]).read_text(encoding="utf-8")
                self.assertIn("style: modern (serif, accent: teal)", source)
                self.assertIn("#ts-cover(", source)

    def test_outline_requires_a_boolean(self):
        md = self.root / "bad.md"
        md.write_text('---\noutline: "false"\n---\n\n# Example\n', encoding="utf-8")
        self.assertFalse(validate_markdown(md)["ok"])

    def test_token_colours_do_not_change_dominant_font_size(self):
        typ = self.root / "colours.typ"
        pdf = typ.with_suffix(".pdf")
        typ.write_text(
            '#set text(size: 10.5pt)\nThis is the main paragraph of the document.\n\n'
            '#set text(size: 9pt)\n' + '#text(fill: red)[x]#text(fill: blue)[y]' * 8,
            encoding="utf-8",
        )
        compile_pdf(typ, pdf)
        self.assertEqual(audit_pdf(pdf)["metrics"]["bodySizePt"], 10.5)

    def test_short_code_stays_together_long_code_can_flow(self):
        (self.root / "small.typ").write_text(
            "#set page(width: 300pt, height: 240pt, margin: 20pt)\n", encoding="utf-8")
        listing = "\n".join(f"sample{i:02}" for i in range(6))
        long = "\n".join(f"line{i:02}" for i in range(55))
        body = "Paragraph.\n\n" * 6 + f"```\n{listing}\n```\n\n```\n{long}\n```"
        _, pages = self.build("style: modern\nstylesheet: small.typ", body)
        text = [page.extract_text() for page in pages]
        self.assertTrue(any("sample00" in p and "sample05" in p for p in text))
        self.assertGreater(sum("line" in p for p in text), 1)
        self.assertIn("line54", text[-1])
