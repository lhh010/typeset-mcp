"""Tables with unbreakable cells must not run past the text area."""

import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]

# Long identifiers with no spaces give Typst nowhere to break the line,
# which is what actually makes a column too wide. Prose with spaces wraps
# on its own and would not exercise this path.
UNBREAKABLE = "quic.connection.number=0_http3.frame_type=1,1_tcp.stream=0_http2.streamid=1,1"


def _worst_rightmost(pdf_path: str) -> tuple[float, int]:
    """(rightmost glyph edge over all pages, page number)."""
    document = pdfium.PdfDocument(pdf_path)
    try:
        worst, page_no = 0.0, 0
        for index in range(len(document)):
            page = document[index]
            text_page = page.get_textpage()
            for char in range(text_page.count_chars()):
                try:
                    _l, _b, r, _t = text_page.get_charbox(char)
                except Exception:
                    continue
                if r > worst:
                    worst, page_no = r, index + 1
        return worst, page_no
    finally:
        document.close()


class UnbreakableTableTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")

    def _build(self, style: str) -> str:
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        rows = chr(10).join("| %d | %s | %s |" % (i, UNBREAKABLE, UNBREAKABLE) for i in range(3))
        md = Path(tmp.name) / "doc.md"
        md.write_text(
            "---" + chr(10) + "title: t" + chr(10) + "theme: minimal" + chr(10)
            + "style: " + style + chr(10) + "---" + chr(10) + chr(10)
            + "| No. | Field A | Field B |" + chr(10) + "|---|---|---|" + chr(10)
            + rows + chr(10),
            encoding="utf-8",
        )
        # Keep the PDF: the temporary directory is removed by the cleanup.
        receipt = typeset_markdown(md)
        kept = Path(tmp.name).parent / (Path(tmp.name).name + "-kept.pdf")
        kept.write_bytes(Path(receipt["output"]).read_bytes())
        self.addCleanup(kept.unlink, missing_ok=True)
        return str(kept)

    def test_unbreakable_table_stays_inside_the_page(self):
        # A4 is 595.3pt; the page number reaches about 538pt. Anything near
        # 700pt means a column ran off the page.
        rightmost, _page = _worst_rightmost(self._build("modern"))
        self.assertLess(rightmost, 600, f"text reaches {rightmost:.1f}pt")

    def test_content_is_not_lost(self):
        from pypdf import PdfReader

        text = " ".join(p.extract_text() or "" for p in PdfReader(self._build("modern")).pages)
        self.assertIn("quic.connection.number", text)


if __name__ == "__main__":
    unittest.main()

