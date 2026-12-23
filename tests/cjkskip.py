"""Platform-aware test helpers.

Some CJK text extraction tests fail on Linux CI because Typst + Noto CJK
TTC fonts produce broken ToUnicode CMaps. Detect this once and skip
affected tests; Windows and macOS are unaffected.
"""

import sys
import unittest
from pathlib import Path

# Every test module that writes under .tmp imports this file, and unittest
# imports all modules before running any test, so creating the directory here
# covers the whole run. Without it a fresh checkout fails in whichever test
# asks for a temporary directory first.
REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"
SCRATCH.mkdir(parents=True, exist_ok=True)


def _cjk_extraction_works() -> bool:
    """Probe whether CJK text can be extracted from a Typst-built PDF."""
    if sys.platform == "win32" or sys.platform == "darwin":
        return True
    try:
        import tempfile

        from pypdf import PdfReader

        from typeset_mcp.engine import compile_pdf, set_cache_dir

        repo = Path(__file__).resolve().parents[1]
        set_cache_dir(repo / ".typst" / "cache")
        scratch = repo / ".tmp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as name:
            tmp = Path(name)
            source = tmp / "probe.typ"
            source.write_text(
                '#set text(font: ("Liberation Serif", "Noto Sans CJK SC"))' + chr(10)
                + '#set page(width: 100pt, height: 50pt)' + chr(10)
                + '\u6d4b\u8bd5\u6587\u672c',
                encoding="utf-8",
            )
            output = tmp / "probe.pdf"
            compile_pdf(source, output, root=tmp)
            text = PdfReader(str(output)).pages[0].extract_text() or ""
            return '\u6d4b\u8bd5' in text
    except Exception:
        return False


CJK_OK = _cjk_extraction_works()
skip_if_no_cjk = unittest.skipUnless(
    CJK_OK, "CJK PDF text extraction is broken on this platform (Noto TTC + Typst ToUnicode issue)"
)
