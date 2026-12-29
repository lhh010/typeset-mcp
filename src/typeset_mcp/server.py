"""MCP tool registration. Tools return compact JSON text."""

from __future__ import annotations

from functools import wraps
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.types import ToolAnnotations

from . import __version__
from ._version import server_status
from .audit import audit_pdf, inspect_pdf
from .details import create_detail_views as _create_detail_views
from .engine import typeset_markdown
from .errors import TypesetError
from .guides import list_guides as _list_guides, read_guide as _read_guide
from .jsonio import json_text
from .measure import measure_document as _measure_document
from .office import OFFICE_FORMATS, audit_office
from .office_render import render_office
from .mdlint import validate_markdown
from .convertfigs import convert_figures as _convert_figures
from .project import typeset_project as _typeset_project
from .template import create_project as _create_project
from .publish import publish
from .render import add_contact_sheet, render_pages as _render_pages
from .workspace import resolve

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, open_world_hint=False)

mcp = MCPServer(
    name="typeset-mcp",
    title="Typeset MCP",
    version=__version__,
    description="Typeset Markdown to PDF and review PDF, DOCX and PPTX documents.",
    instructions=(
        "Turn one Markdown file into a final PDF. Order: validate_document, "
        "typeset_document, audit_document, render_pages, publish_document; "
        "measure_document estimates layout risks before compiling. Fix error "
        "findings; treat advisory findings as judgment calls. Read guide "
        "'workflow' before first use and 'authoring' before writing. For DOCX or PPTX, "
        "call audit_document and render_pages directly on the original file."
    ),
)


def _receipt(payload: dict) -> str:
    return json_text({"server": server_status(), **payload})


def _tool(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return _receipt({"ok": True, **function(*args, **kwargs)})
        except TypesetError as error:
            payload = {"ok": False, "error": {"code": error.code, "message": error.message}}
            if error.details:
                payload["error"]["details"] = error.details
            return _receipt(payload)
        except Exception as error:  # surface details instead of a silent MCP failure
            return _receipt(
                {
                    "ok": False,
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": f"{type(error).__name__}: {error}"[:400],
                    },
                }
            )

    return wrapped


@mcp.tool(title="Validate a Markdown document", annotations=READ_ONLY, structured_output=False)
@_tool
def validate_document(path: str) -> dict:
    """Lint a Markdown document before typesetting.

    Checks YAML frontmatter, heading hierarchy, code fences, table
    columns, and local image or link targets. Fix every *error* finding;
    treat *advisory* findings as judgment calls. Read guide 'authoring'
    for the habits behind these checks.
    """
    return {"document": str(resolve(path)), **validate_markdown(resolve(path))}


@mcp.tool(title="Typeset a Markdown document to PDF", annotations=WRITES, structured_output=False)
@_tool
def typeset_document(path: str) -> dict:
    """Convert a Markdown document to PDF via the Typst engine.

    Default imageLayout: adaptive fits diagrams to surrounding prose and
    groups adjacent illustrations with a shared caption. Use single to
    opt out, auto or pairs for individual gallery captions. Use theme:
    academic for papers and pagination: balanced to compare layouts.
    Reports default to cover A (formal). B accepts a technical coverImage,
    C uses a dark background. Unsized screenshots share a scale by section.
    Use longImages: split to paginate scrolling captures or put ::: pagebreak
    in its own paragraph to start a new page.
    Set pageIndex: true to append linked entries for each physical page.
    indexSummaries and indexBacklinks default to true. Use pageSummaries
    to replace automatic excerpts with author-written text by page number.

    Runs validation first and refuses to build while error findings
    exist (re-run validate_document for the list). Writes the draft pair
    <stem>.build.typ and <stem>.build.pdf beside the document; the
    receipt carries pages, compile time, and the sha256 fingerprint that
    publish_document's expected_fingerprint expects. Read guide
    'workflow' before first use.
    """
    return typeset_markdown(resolve(path))


@mcp.tool(title="Measure a Markdown document", annotations=READ_ONLY, structured_output=False)
@_tool
def measure_document(path: str) -> dict:
    """Estimate layout risks before compiling.

    estimatedPages models reading order, columns, images and table rows.
    Tables include rows (header included) and estHeightPt. Check the
    compiled page count for strict limits. Run this read-only tool when
    planning a long or dense document; risks name TABLE_TOO_WIDE,
    CODE_LINE_TOO_LONG, and IMAGE_TOO_WIDE with line numbers. imageRows
    gives planned point sizes. Adaptive panels may shrink at the page
    boundary down to images[].pageFitMinScale of those sizes. See images[].parts
    for split captures and manualBreaks for explicit page breaks. contentKind
    and estimatedInkHeightPt estimate raster legibility without OCR. Check
    IMAGE_TEXT_SMALL at print size. recommendations suggests optional
    frontmatter keys with reasons; no settings are changed. estimatedPages
    includes estimatedIndexPages when pageIndex is enabled.
    """
    return _measure_document(resolve(path))


@mcp.tool(title="Inspect a built PDF", annotations=READ_ONLY, structured_output=False)
@_tool
def inspect_document(path: str) -> dict:
    """Report pages, fonts, metadata, and a bounded text sample of a PDF."""
    return inspect_pdf(resolve(path))


@mcp.tool(title="Audit PDF, Word or PowerPoint", annotations=READ_ONLY, structured_output=False)
@_tool
def audit_document(path: str) -> dict:
    """Audit a PDF for typography defects or review the structure of DOCX/PPTX.

    Word findings locate body paragraphs. PowerPoint findings locate slides.
    Review Office layout visually using render_pages on the same source.

    Findings come from the rendered output: unembedded fonts (error),
    missing text layer (error), text near page edges, orphan headings,
    and blank pages (advisories). Fix errors; weigh advisories against
    what the reader feels. PDF quality.score is a heuristic out of 100 with
    per-page deductions. Inspect rendered images before publishing.
    """
    source = resolve(path)
    return audit_office(source) if source.suffix.lower() in OFFICE_FORMATS else audit_pdf(source)


@mcp.tool(title="Create enlarged PDF detail views", annotations=WRITES, structured_output=False)
@_tool
def create_detail_views(path: str, pages: list[int] | None = None, lang: str = "zh",
                        start_image: int = 1) -> dict:
    """Create a separate draft PDF for raster images flagged IMAGE_TEXT_SMALL.

    Select physical PDF pages starting at 1, or omit pages for all. Labels
    use zh or en. Each sheet shows its source page and enlargement. Review
    skipped. If nextBatch is present, repeat with its pages and start_image
    (first image on the first selected page). No matches returns output=null. Otherwise
    audit, render and publish the returned PDF using its own fingerprint.
    """
    return _create_detail_views(resolve(path), pages, lang, start_image)


@mcp.tool(title="Render PDF, Word or PowerPoint pages as images", annotations=WRITES, structured_output=False)
def render_pages(path: str, pages: list[int] | None = None, dpi: int = 110,
                 contact_sheet: bool = False) -> list:
    """Render PDF pages, Word pages or PowerPoint slides directly to PNG.

    DOCX/PPTX previews use local Windows desktop Office and are stored in a
    preview batch under <filename>.pages. Page numbers start at one.

    Set contact_sheet=true for one numbered overview of the batch inline
    and a contactSheet entry. Individual PNGs are still saved. By default
    returns the first three page images inline plus a JSON receipt listing
    every rendered file (page, file, width, height). At most 24 pages
    are rendered per call. Pass unrenderedPages as pages to continue
    when nonempty. PDF batches include the last requested page. Files land in
    <stem>.pages/page-N.png next to the PDF. Render the changed pages after
    edits and inspect them before publishing; keep dpi between 24 and 400.
    """
    try:
        source = resolve(path)
        renderer = render_office if source.suffix.lower() in OFFICE_FORMATS else _render_pages
        receipt = renderer(source, pages, dpi)
        if contact_sheet:
            add_contact_sheet(receipt)
    except TypesetError as error:
        return [
            _receipt(
                {
                    "ok": False,
                    "pages": [],
                    "error": {"code": error.code, "message": error.message},
                }
            )
        ]
    previews = [receipt["contactSheet"]] if "contactSheet" in receipt else receipt["pages"][:3]
    inline = [Image(path=entry["file"]) for entry in previews]
    return [_receipt({"ok": True, **receipt}), *inline]


@mcp.tool(title="Create a project from a template", annotations=WRITES, structured_output=False)
@_tool
def create_project(path: str, template: str = "report") -> dict:
    """Scaffold a new project from a named template.

    Available templates: academic (two-column paper), report (multi-chapter book with cover and outline),
    homework (compact answer sheet with student info header, no cover page),
    slides (beamer presentation). Creates a manifest (book.yaml/project.yaml)
    plus chapter files; call typeset_project on the manifest after editing.
    """
    return _create_project(resolve(path), template)


@mcp.tool(title="Convert PDF figures to PNG", annotations=WRITES, structured_output=False)
@_tool
def convert_figures(path: str, dpi: int = 200) -> dict:
    """Batch-convert PDF vector figures in a directory to PNG siblings.

    LaTeX papers typically reference PDF vector figures that cannot be
    embedded directly. Run this on the figure directory before typesetting;
    the output PNGs land beside the originals and markdown image references
    are rewritten from .pdf to .png automatically.
    """
    return _convert_figures(resolve(path), dpi)


@mcp.tool(title="Build a multi-chapter project into one PDF", annotations=WRITES, structured_output=False)
@_tool
def typeset_project(path: str) -> dict:
    """Build multiple Markdown chapters into a single PDF book.

    Reads a YAML manifest (path) with a chapters list, title, author, and
    theme settings. Each chapter is a separate .md file; frontmatter and
    H1 are stripped to avoid duplication. Produces one PDF with cover,
    outline, and all chapters. Chapters are joined in manifest order.
    """
    return _typeset_project(resolve(path))


@mcp.tool(title="Publish a built PDF", annotations=WRITES, structured_output=False)
@_tool
def publish_document(
    path: str,
    output: str,
    replace: bool = False,
    expected_fingerprint: str | None = None,
    remove_source: bool = False,
) -> dict:
    """Copy a built draft PDF to its final destination.

    Parameters: path (the draft .build.pdf), output (the final file),
    replace (overwrite a differing target), expected_fingerprint (the
    64-hex sha256 fingerprint from the typeset_document receipt),
    remove_source (delete the draft pair after copying). Passing
    expected_fingerprint fails loudly if the draft changed since it was
    built; remove_source leaves exactly one final file.
    """
    source = resolve(path)
    return publish(
        source,
        resolve(output),
        replace=replace,
        expected_fingerprint=expected_fingerprint,
        remove_source=remove_source,
    )


@mcp.tool(title="List bundled guides", annotations=READ_ONLY, structured_output=False)
@_tool
def list_guides() -> dict:
    """List the methodology guides. Read 'workflow' before first use."""
    return {"guides": _list_guides()}


@mcp.tool(title="Read one bundled guide", annotations=READ_ONLY, structured_output=False)
@_tool
def read_guide(name: str) -> dict:
    """Read one bundled guide by name (from list_guides)."""
    return {"name": name, "content": _read_guide(name)}
