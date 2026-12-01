"""convert_figures: batch-convert PDF vector figures to PNG for embedding.

LaTeX papers typically use PDF vector figures that typeset-mcp cannot
embed. This tool converts them via pypdfium2 at a configurable DPI so
agents can run it before typesetting and reference the PNG files.
"""

from __future__ import annotations

import re
from pathlib import Path

import pypdfium2 as pdfium

from .errors import TypesetError

DEFAULT_DPI = 200


def convert_figures(directory: Path, dpi: int = DEFAULT_DPI) -> dict:
    """Convert all PDF files in a directory to PNG siblings.

    Returns a manifest with converted files and their dimensions.
    Non-PDF files are ignored. Existing .png files are not overwritten.
    """
    if not directory.is_dir():
        raise TypesetError("FILE_NOT_FOUND", f"{directory} is not a directory")
    if dpi < 24 or dpi > 600:
        raise TypesetError("INVALID_DPI", "dpi must be between 24 and 600")

    manifest: list[dict] = []
    for pdf_path in sorted(directory.glob("*.pdf")):
        png_path = pdf_path.with_suffix(".png")
        if png_path.exists():
            continue
        try:
            document = pdfium.PdfDocument(str(pdf_path))
            page = document[0]
            image = page.render(scale=dpi / 72.0).to_pil()
            image.save(str(png_path))
            page.close()
            document.close()
            manifest.append(
                {
                    "source": pdf_path.name,
                    "output": png_path.name,
                    "width": image.width,
                    "height": image.height,
                    "bytes": png_path.stat().st_size,
                }
            )
        except Exception as error:
            manifest.append(
                {"source": pdf_path.name, "output": None, "error": str(error)[:200]}
            )

    # also rewrite .tex/.md references from .pdf to .png
    rewrites: list[dict] = []
    for doc_path in sorted(directory.glob("*.md")):
        text = doc_path.read_text(encoding="utf-8")
        changed = False
        for item in manifest:
            if item.get("output"):
                old = item["source"]
                new = item["output"]
                if old in text:
                    text = text.replace(old, new)
                    changed = True
        if changed:
            doc_path.write_text(text, encoding="utf-8")
            rewrites.append({"file": doc_path.name, "rewritten": True})

    return {
        "directory": str(directory),
        "dpi": dpi,
        "converted": len([m for m in manifest if m.get("output")]),
        "failed": len([m for m in manifest if not m.get("output")]),
        "manifest": manifest,
        "rewrites": rewrites,
    }
