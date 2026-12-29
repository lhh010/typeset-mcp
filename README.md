# typeset-mcp

A [Model Context Protocol](https://modelcontextprotocol.io) server that typesets Markdown documents into production-quality PDFs. Powered by the [Typst](https://typst.app) engine, with first-class CJK (Chinese, Japanese, Korean) support.

```
Markdown → validate → measure → typeset → audit → render → publish → PDF
```

## Why

LLM agents can write Markdown, but \"make it look professional\" is where they fail: fonts don't embed, tables split awkwardly, math breaks, page numbers vanish. typeset-mcp gives agents (and you) a **structured pipeline** instead of a one-shot converter:

- **Validate before compiling** — catch broken links, unbalanced code fences, oversized images, and setext heading traps before wasting a compile
- **Measure before writing** — table widths, code line lengths, and image sizes compared against the text area, with a rough page count
- **Audit after building** — read the actual PDF content stream: embedded fonts (error), text layer (error), WCAG AA contrast, orphan headings, split tables, page-edge text
- **Render for visual review** — page PNGs returned inline so the agent (or a vision model) can inspect the output
- **Publish with fingerprint verification** — sha256-checked copy that fails loudly if the draft changed

## Quick Start

```bash
pip install typeset-mcp
```

Add to your MCP client config (Claude Code, Cursor, Codex, etc.):

```json
{
  "mcpServers": {
    "typeset": {
      "command": "typeset-mcp",
      "args": ["--root", "/path/to/your/workspace"]
    }
  }
}
```

Or with uv:

```json
{
  "mcpServers": {
    "typeset": {
      "command": "uv",
      "args": ["run", "--with", "typeset-mcp", "typeset-mcp", "--root", "."]
    }
  }
}
```

## Tools

| Tool | What it does |
|---|---|
| `validate_document` | Lint Markdown: frontmatter, headings, code fences, tables, images, links |
| `measure_document` | Estimate pages in reading order and flag wide tables, code and images before compiling |
| `typeset_document` | Compile one .md to a draft PDF (`.build.pdf`) |
| `typeset_project` | Build multi-chapter projects from a YAML manifest |
| `audit_document` | Check PDF typography or inspect DOCX/PPTX source structure |
| `create_detail_views` | Make a separate PDF of enlarged raster images with small labels |
| `render_pages` | Render PDF pages, Word pages or PowerPoint slides directly to PNG |
| `publish_document` | Copy draft to final destination with fingerprint check |
| `inspect_document` | Report pages, fonts, metadata |
| `convert_figures` | Batch-convert PDF vector figures to PNG |
| `create_project` | Scaffold a project from a template (report / homework / slides) |
| `list_guides` / `read_guide` | Methodology guides for agents |

### Checking the running server

Call `list_guides` after an update. Every JSON receipt includes `server`,
even when a tool reports an error. `loadedVersion` and `diskVersion` compare
the release at startup with the current installation. `loadedCode` and
`diskCode` compare short SHA-256 fingerprints of the package's Python files,
so local edits are detectable even when the release number stays the same.

If `server.stale` is `true`, read `server.warning`, restart the stdio server
in your MCP client and retry the tool. A value of `null` means the check
was incomplete. A process started before this feature was installed needs
one restart to begin reporting its status. This check only covers the
installation the server started from. It does not poll Git or reload code.

## Review Word and PowerPoint files

Pass the original file to both tools, for example:

```text
audit_document(path="proposal.docx")
render_pages(path="proposal.docx", pages=[1, 3], dpi=110)
audit_document(path="talk.pptx")
render_pages(path="talk.pptx", pages=[2], dpi=144)
```

Structural review works on Windows, macOS and Linux. For DOCX it checks embedded
image references, drawing descriptions and inline drawings wider than the
section's explicit text area in body paragraphs. For PPTX it
checks embedded image references and explicit bounds on unrotated top-level
shapes against the slide canvas. Intentional bleeds can produce advisories.
Use page previews to judge clipping, wrapping, master layouts and grouped shapes.

Native previews require a Windows desktop session with Microsoft Word or
PowerPoint installed for the corresponding format. Use trusted local files.
Word supplies its paginated page image and PowerPoint exports individual slides
to PNG. The tool opens the source read-only and saves PNGs under
`<filename>.pages/preview-*/`. It generates no intermediate PDF. The
receipt includes the actual page count and dimensions of each rendered image.

## Themes

Choose a page layout with `theme` and a visual treatment with `style`.

| Theme | Use case | Layout |
|---|---|---|
| `minimal` | Simple documents | A4, no cover |
| `report` | Reports, papers | Cover + outline + body |
| `homework` | Problem sets | Compact info header, no cover |
| `beamer` | Presentations | 16:9 slides, one `##` per slide |
| `academic` | Research papers | Full-width title, abstract and keywords above two A4 columns |

```yaml
---
title: My Document
author: Your Name
theme: report
lang: zh
style: modern
accent: teal
footer: Internal Draft
---
```

See [the one-page Markdown example](examples/modern.md) for a complete
document. `style: modern` adds a vector title slide to presentations,
a page count, a slide progress bar, centred standalone images, and alternating
table rows. Use `outline: false` to skip a report's contents page or
`cover: minimal` to keep the title on the first body page.
Set `runningHeader: true` to print the current chapter in the top margin of
each body page, which a report longer than a few pages otherwise lacks. It is
off by default, and the cover and contents page carry none.

Reports default to `cover: A` (`formal`) regardless of body style.
Select `B` (`technical`) for a diagram and metadata grid or `C` (`bold`)
for a dark title page. B accepts `coverImage: images/diagram.png` or
`coverImage: track` for a line-following robot schematic. The previous
`plain`, `course`, `titlepage` and `minimal` layouts remain selectable.

Use `blue`, `teal`, `green`, `orange`, `purple`, `gray` or `dark` for
`accent`. Put shared visual settings in `typeset.yaml` for single-file builds
or in the chapter manifest for `typeset_project`. New report and slide
templates use modern teal. Omitting `style` keeps the classic appearance.

Modern documents support GitHub-style alerts. The five labels are
`NOTE`, `TIP`, `IMPORTANT`, `WARNING` and `CAUTION`.

```markdown
> [!TIP]
> Review the rendered pages before publishing.
```

### A clickable index for every page

Try [the page index example](examples/page-index.md) to compare automatic
excerpts with author-written summaries.

Set `pageIndex: true` in Markdown frontmatter, `typeset.yaml` or a book
manifest. The default is off. The index follows the document, so existing
page numbers stay in place. Click any row to open that page. The small
**Page index** link at the top left returns to the right index sheet.
The PDF bookmarks include the start of the index.

```yaml
pageIndex: true
indexSummaries: true
indexBacklinks: true
pageSummaries:
  3: "The timing diagram shows which steps run once per frame."
```

- Set `indexSummaries: false` for a compact list of page numbers and titles.
- Set `indexBacklinks: false` to keep the original page margins clear.
- Both switches default to true when the index is on. The chapter
  `outline` remains independent. Set `pageIndex: false` to disable the entire feature.

Entries use local text extraction and PDF headings. The tool sends no
text to a summarization service and does no OCR. Automatic excerpts can
miss the main point on pages with tables, code, or many figures. Use
`pageSummaries` to supply concise plain text for any of those pages.
Number physical PDF pages from one, including the cover and outline.
Check overrides again after reflow. Text that exceeds two lines is shortened.

The index needs one extra compile after layout selection. The build
receipt includes `pageIndex.sourcePages`, `firstPage`, `pages`, `links`
and `returnLinks`. The final `pages` and `estimatedPages` totals include
the appendix. A custom page foreground may hide return links. The build
checks the PDF destinations and reports a missing link before publication.

### Planning a paper or image-rich report

For a paper, try [the Markdown example](examples/academic.md) or run
`create_project(path="my-paper", template="academic")`. This is a general
two-column design. Check the venue's requirements before a submission.

| Setting | Effect |
|---|---|
| `style: editorial` | Serif body, warm accents, muted code and table backgrounds |
| `style: mono` | Low-ink print layout, unshaded tables and outlined code. Figures retain their original colours. |
| `imageLayout: adaptive` | Default. Size diagrams to surrounding prose and keep small groups of illustrations together. |
| `imageLayout: single` | Keep the previous section-based scale without adaptive grouping or page-end shrinking. |
| `imageLayout: auto` | Size standalone images from their aspect ratios. Keep large screenshots legible and pair compatible neighbours. |
| `imageLayout: pairs` | Place two consecutive unsized images per row, with numbered alt text. |
| `pagination: balanced` | Compare normal, compact and open spacing. A styled single-column document with a sparse interior page may get one extra pass. |

On single-column pages, adaptive sizing reserves **55–65% of the body
height** as the upper limit for ordinary diagrams. Each adjacent paragraph
reduces that limit by five percentage points. Near the bottom of a page,
a diagram or grid can shrink by up to 15% to stay with the text. If that
would be insufficient, the figure moves as a unit. Explicit dimensions,
slides, academic columns and split captures keep their own sizing rules.

If an unsized standalone line diagram has small labels, the adaptive
layout may use up to 78% of the body height. It respects the page width
and the natural pixel size. A protected diagram moves instead of shrinking
at a page break. For regular rows in styled single-column documents,
a table up to 48% of the body height can move intact to avoid a short
continuation of about three rows. Larger tables can still span pages.

For a shared caption, put two to four images in consecutive paragraphs.
Leave the earlier alt texts empty and label the last image.

```markdown
![](before.png)

![Comparison of the two layouts](after.png){#fig-layouts}
```

Unsized standalone screenshots normally share a scale by section. At equal capture zoom, text in
400 px and 600 px wide crops stays the same size. Both crops shrink
together when needed. Galleries share that scale within each group.
Very different resolutions, panoramas and long captures fit separately.

For mixed documents, `measure_document` estimates page use in reading order.
It accounts for page furniture, column breaks, gallery rows, split captures,
code blocks and tables with wrapped text or embedded images. Each table
reports `rows` (including the header) and `estHeightPt` before any repeated
headers. The estimate requires no compilation. Fonts, floating figures,
custom styles and final pagination can change the result. Use the compiled
PDF's page count for a hard page limit.

Set explicit dimensions for individual exceptions. `measure_document`
reports fitted sizes in `images` and gallery geometry in `imageRows`.
Look for `contentKind`, `estimatedInkHeightPt` and `IMAGE_TEXT_SMALL`.
Local pixel analysis estimates the height of printed letter strokes from
repeated bands of edges. It cannot read the words or recover font sizes.
`recommendations` lists optional frontmatter keys, suggested values and
reasons. It leaves existing choices and the Markdown file untouched.

### Reducing gaps before page breaks

With `pagination: balanced`, look at `pagination.candidates`. The values
in `sparseDepths` correspond to `sparsePages` in order. A depth of 0.45
means the lowest measured content reaches 45% of the usable height.
If the best draft still has a short interior page, the optional `relaxed`
pass restores paragraph spacing in compact layouts and increases leading
in long tables with a short continuation. It keeps explicit page breaks
and cannot add a page to the draft named by `refinedFrom`. The default
`pagination: normal` still uses one pass.

### Enlarged diagrams for screen reading

When a diagram already fills the available width and `audit_document`
reports `IMAGE_TEXT_SMALL`, call `create_detail_views(path="report.pdf",
pages=[11, 16], lang="en")`. Omit `pages` to check the entire PDF. The
default language is `zh`. The original file and pagination stay intact.

Each sheet shows one visible figure region, its physical source page and
the zoom factor. The target ink height is 8 pt, with a 1500 pt limit on
the longer image edge. Enlargement cannot restore missing pixels. Review
the result on screen, especially for overlapping objects and masked areas.
Vector figures, rotated pages and nested PDF form objects need manual review.

Check `skipped` and `nextBatch` even when `output` is null. Each call
allows 24 views, 16 megapixels per source image and 120 megapixels of
analysis. If `nextBatch` is non-null, reuse its `pages` and `start_image`
with the same source and language. Each batch has its own draft PDF.
Audit, render and publish it using the returned `fingerprint`.

### Long screenshots and page review

- Add `longImages: split` to the frontmatter to break a tall screenshot
  into numbered, readable pieces. Keep the image alone in its paragraph
  and omit width and height. The default `fit` keeps every image intact.
- Put `::: pagebreak` on a line with blank lines above and below it to
  start a new page. Repeated breaks collapse without adding blank pages.
- Call `render_pages(path="report.build.pdf", contact_sheet=True)` to see
  a single numbered overview of the batch. Open individual page PNGs
  from the same receipt to check fine details.

`audit_document` returns `quality.score` (0–100) for PDFs. The
`deductions` array gives reason codes, affected page counts, up to twelve
example pages and points per category. Document-level issues use page 0.
The `layout-v2` score flags small raster labels, short table continuations,
possible detached figure captions and unusually empty endings. These
are review prompts. Inspect the pages before changing the document.

## Features

- **CJK-first**: Chinese/Japanese/Korean text renders correctly out of the box (Microsoft YaHei + Times fallback)
- **Math**: LaTeX math via mitex — `$\sum_{i=1}^n x_i$`, `$$E = mc^2$$`, \boxed, align, matrices
- **Images**: PNG/JPG/GIF/WebP, absolute or relative paths, remote URLs (with SSRF sandbox), auto-constrained to page, auto-optimized (downsampled + JPEG when oversized)
- **Footnotes**: `[^label]` renders as page-bottom notes
- **Citations**: Pandoc's `[@key]` syntax with a `.bib` file, numbered by Typst so inserting a reference never breaks later ones. GB/T 7714 for Chinese documents and IEEE for English, or choose another built-in style
- **Author notes**: `authorNotes` frontmatter key renders \\thanks-style footnotes on the cover
- **Mermaid diagrams**: rendered via the mmdr package
- **Multi-chapter books**: `typeset_project` joins chapters with one cover and outline
- **Stylesheets**: custom `.typ` files injected after the theme
- **Project config**: `typeset.yaml` for workspace-wide defaults
- **SSRF protection**: remote image fetching runs through a network sandbox (scheme allowlist, private IP blocking, connection pinning, redirect validation)

### Citations

Cite with Pandoc's bracket syntax and point at a BibTeX file:

```markdown
TCP is specified in [@postel1981]; see also [@langley2004].

::: bibliography refs.bib
:::
```

The bibliography is generated where the block stands, titled "参考文献" in
Chinese documents and "References" in English ones; `bibTitle` renames it.
The default style is GB/T 7714 for `lang: zh` and IEEE otherwise. Set
`bibStyle` to one of Typst's built-in styles to change it: `gb-7714-2015-numeric`,
`gb-7714-2015-author-date`, `ieee`, `apa`, `chicago-author-date`, `chicago-notes`,
`american-medical-association`, `american-chemical-society`,
`american-psychological-association`, `modern-language-association` or
`elsevier-harvard`. A name outside that list is a lint error, because Typst
would reject the document.

Several keys in one bracket, `[@a; @b]`, are printed as two numbers, `[1], [2]`.
Typst 0.15 cites one work per call and cannot merge them.

## Guides

The server ships two methodology guides that MCP agents read before typesetting:

- **workflow** — the calibration philosophy: validate → measure → typeset → audit → render → publish, when to fix vs accept advisories
- **authoring** — writing habits: frontmatter keys, footnote syntax, image path rules, heading numbering, common pitfalls

## Requirements

- Python ≥ 3.12
- Windows / macOS / Linux
- Fonts: Microsoft YaHei or any CJK font (for Chinese), Times New Roman (Latin)
- Typst packages for math (mitex) and Mermaid diagrams (mmdr) ship inside the wheel, so compiles need no network

## Development

```bash
git clone https://github.com/lhh010/typeset-mcp
cd typeset-mcp
uv sync
uv run python -X utf8 -m unittest discover -s tests
```

The test suite needs no network: the Typst packages it uses ship with the package.

## License

MIT — see [LICENSE](LICENSE).
