import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from typeset_mcp.office import NS
from typeset_mcp.server import audit_document, render_pages

SCRATCH = Path(__file__).resolve().parents[1] / ".tmp"
NAMESPACES = " ".join(f'xmlns:{prefix}="{uri}"' for prefix, uri in NS.items())


def write_package(path, main, kind, parts):
    with ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            f'<Override PartName="/{main}" ContentType="application/vnd.openxmlformats-officedocument.'
            f'{kind}.main+xml"/></Types>'
        ))
        for name, xml in parts.items():
            archive.writestr(name, xml)


class OfficeReviewTest(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_word_findings_name_the_source_paragraph(self):
        path = self.root / "review.DOCX"
        main = "word/document.xml"
        xml = f"""<w:document {NAMESPACES}><w:body><w:p/><w:p><w:r><w:drawing>
          <wp:inline><wp:extent cx="7000000" cy="40000"/><wp:docPr id="1" name="Figure"/>
          <a:graphic><a:blip r:embed="missing"/></a:graphic></wp:inline>
          </w:drawing></w:r></w:p><w:sectPr><w:pgSz w:w="10000"/>
          <w:pgMar w:left="1000" w:right="1000"/></w:sectPr></w:body></w:document>"""
        write_package(path, main, "wordprocessingml.document", {main: xml})
        report = json.loads(audit_document(str(path)))
        self.assertEqual(report["errorCount"], 1)
        self.assertEqual(report["counts"], {
            "MISSING_EMBEDDED_IMAGE": 1, "DRAWING_WITHOUT_ALT_TEXT": 1, "INLINE_DRAWING_TOO_WIDE": 1,
        })
        self.assertEqual({entry["paragraph"] for entry in report["findings"]}, {2})

    def test_powerpoint_reports_presentation_order(self):
        path = self.root / "slides.pptx"
        main = "ppt/presentation.xml"
        presentation = f"""<p:presentation {NAMESPACES}><p:sldIdLst>
          <p:sldId r:id="b"/><p:sldId r:id="a"/></p:sldIdLst>
          <p:sldSz cx="1000000" cy="800000"/></p:presentation>"""
        rels = """<Relationships><Relationship Id="a" Target="slides/slide1.xml"/>
          <Relationship Id="b" Target="slides/slide2.xml"/></Relationships>"""
        shape = """<p:pic><p:spPr><a:xfrm><a:off x="950000" y="0"/>
          <a:ext cx="200000" cy="50000"/></a:xfrm></p:spPr></p:pic>"""
        slide = f'<p:sld {NAMESPACES}><p:cSld><p:spTree>{{}}</p:spTree></p:cSld></p:sld>'
        write_package(path, main, "presentationml.presentation", {
            main: presentation, "ppt/_rels/presentation.xml.rels": rels,
            "ppt/slides/slide1.xml": slide.format(shape), "ppt/slides/slide2.xml": slide.format(""),
        })
        report = json.loads(audit_document(str(path)))
        self.assertEqual(report["metrics"]["slides"], 2)
        self.assertEqual(report["counts"], {"SHAPE_OUTSIDE_SLIDE": 1})
        self.assertEqual(report["findings"][0]["page"], 2)

    def test_invalid_package_rejected_before_rendering(self):
        for ext in ("docx", "pptx"):
            with self.subTest(ext=ext):
                path = self.root / f"broken.{ext}"
                path.write_bytes(b"wrong format")
                audit = json.loads(audit_document(str(path)))
                render = json.loads(render_pages(str(path))[0])
                self.assertEqual(audit["error"]["code"], "INVALID_OFFICE_DOCUMENT")
                self.assertEqual(render["error"]["code"], "INVALID_OFFICE_DOCUMENT")
                self.assertEqual(render["pages"], [])
