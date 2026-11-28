"""Minimal end-to-end demo: Chinese markdown -> typst -> PDF.

sample.md -> (md2typst) -> sample.body.typ -> (+ CJK preamble) -> sample.typ
          -> (typst-py) -> out/sample.pdf + out/sample-p1.png
"""

from __future__ import annotations

import pathlib
import sys
import time

import typst
from pypdf import PdfReader

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

PREAMBLE = """// ---- typeset-mcp minimal theme (CJK) ----
#set page(paper: "a4", margin: (x: 2.2cm, y: 2.5cm), numbering: "1")
#set text(lang: "zh", region: "cn", size: 10.5pt, font: ("Times New Roman", "Microsoft YaHei"))
#set par(justify: true, leading: 0.8em)
#set heading(numbering: "1.1")
#show raw.where(block: true): set block(fill: luma(245), inset: 8pt, radius: 4pt, width: 100%)
#show raw.where(block: true): set text(font: ("Consolas", "Microsoft YaHei"), size: 9pt)
#show raw.where(block: false): set text(font: ("Consolas", "Microsoft YaHei"))
"""

FONTS = [r"C:\Windows\Fonts"]
PKG_DIR = ROOT / ".typst" / "packages"
PKG_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR = ROOT / ".typst" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def build() -> None:
    body = (ROOT / "sample.body.typ").read_text(encoding="utf-8")
    (ROOT / "sample.typ").write_text(PREAMBLE + "\n" + body, encoding="utf-8")


def main() -> int:
    build()
    t0 = time.perf_counter()
    typst.compile(
        str(ROOT / "sample.typ"),
        output=str(OUT / "sample.pdf"),
        font_paths=FONTS,
        package_path=str(PKG_DIR),
        package_cache_path=str(CACHE_DIR),
    )
    pdf_ms = (time.perf_counter() - t0) * 1000

    typst.compile(
        str(ROOT / "sample.typ"),
        output=str(OUT / "sample-p1.png"),
        format="png",
        ppi=110,
        font_paths=FONTS,
        package_path=str(PKG_DIR),
        package_cache_path=str(CACHE_DIR),
    )

    reader = PdfReader(str(OUT / "sample.pdf"))
    text = reader.pages[0].extract_text() or ""
    pdf = OUT / "sample.pdf"
    print(f"PDF: {pdf}")
    print(f"pages={len(reader.pages)}  compile={pdf_ms:.0f} ms  bytes={pdf.stat().st_size}")
    print("---- page 1 extracted text (first 240 chars) ----")
    print(text[:240].replace("\n", " | "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
