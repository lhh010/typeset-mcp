<!-- description: The loop from Markdown draft to published PDF; read before first use. -->
# Workflow

For a Word (.docx) or PowerPoint (.pptx) file, pass the source directly to
`audit_document` for structural findings and `render_pages` for PNG previews.
Word paragraph numbers locate source findings and may differ from page numbers.
Select physical Word pages or slide numbers starting at one. Native Office
previews require Windows desktop Word or PowerPoint. Use the original editable
file for revisions and repeat the review after saving.

typeset-mcp turns one Markdown file into a print-quality PDF. The draft
and the published file stay separate until you publish deliberately.

Check `server.stale` in tool receipts after an update. If true, restart
the typeset-mcp process and repeat the call before judging the new code.
Use `list_guides` to verify that `server.stale` is false. A null value
means the server could not complete the check.

1. **Author** the Markdown next to its assets; images are referenced by
   path relative to the document. Optional YAML frontmatter keys:
   `title`, `lang` (default `zh`), `theme` (built-in: `minimal`),
   `numbering` (default true).
2. `validate_document` — fix every **error** finding. **Advisory**
   findings are judgment calls: read, decide, move on.
   `measure_document` adds write-time estimates (table/code/image widths,
   rough page count) when you are planning a dense document. It places
   image rows, table rows and text in reading order. Check `tables[].rows`
   (header included) and `estHeightPt` for tall tables. Confirm any page
   limit with the compiled PDF, especially for floats or custom styles.
   Read `recommendations` for optional theme, pagination, running header
   and image layout choices. Each item gives a key, value and reason.
   Values already supplied by frontmatter or project settings are omitted.
3. `typeset_document` — validates again, then builds
   `<stem>.build.typ` and `<stem>.build.pdf` beside the document. The
   generated Typst source is readable; inspect it when a compile fails.
   When `pageIndex: true`, layout selection precedes one extra compile.
   The build verifies links in both directions when backlinks are enabled.
   Compare `pageIndex.sourcePages` with the final `pages` total. The
   appendix starts at `pageIndex.firstPage`. Inspect excerpts on figure,
   code and table pages. Use `pageSummaries` to override individual entries,
   then rebuild. Keep overrides tied to the current physical page numbers.
4. `audit_document` on the built PDF — findings come from the rendered
   output, not guesses. Fix errors; weigh advisories against what the
   reader will actually feel.
   For `IMAGE_TEXT_SMALL`, optionally call `create_detail_views` on the PDF
   with physical `pages` and `lang` (`zh` or `en`). It renders the visible
   figure regions into a separate draft. Check `metrics.imageChecksSkipped`
   in the audit and `skipped` in the draft receipt. If `nextBatch` is
   non-null, repeat with its `pages` and `start_image` on the same PDF.
   Empty batches return `output: null`. Audit and preview each nonempty
   draft, then publish with its own fingerprint. Keep the main PDF intact.
5. `render_pages` — renders pages to PNG (first three come back inline)
   for a visual check before publishing; render only the pages that
   changed. Dense pages and diagrams deserve dpi 200: small text at the
   default 110dpi can mislead a visual review. For a complete review,
   pass a nonempty `unrenderedPages` back as `pages` until none remain.
   Each batch holds at most 24 pages. PDF batches reserve the last slot
   for the final requested page. Pass `contact_sheet=true` for a single
   overview inline. `contactSheet.file` contains the preview and
   `contactSheet.pages` lists the physical page numbers. Individual page
   PNGs remain available under `pages`. Check split captures at full size
   where one numbered section continues into the next.
6. `publish_document` — copies the draft to its final file. Parameters:
   `path` (the draft `.build.pdf`), `output` (the final file),
   `replace` (overwrite a differing target), `expected_fingerprint`
   (the 64-hex sha256 from the typeset receipt), `remove_source` (clear
   the draft pair). One final file remains.

Remote images are localized automatically on the next build: they are
downloaded into `.typeset-assets/` once, and the reference is rewritten,
so later builds are offline. Failed downloads fall back to letting Typst
fetch the URL at compile time.

Shared defaults for a document tree live in `typeset.yaml` (theme,
author, stylesheet, buildDir, ...), discovered upward from each document;
frontmatter overrides it. Read guide 'authoring' for the per-document
keys.

## Calibration

- For `pagination: balanced`, inspect the receipt's `pagination` object.
  A single page needs one pass. Multipage documents try normal, compact
  and open spacing. Styled single-column documents with remaining sparse
  interior pages may try a fourth layout, `relaxed`. When present,
  `refinedFrom` names the previous winner. This extra pass cannot increase
  its page count. A failed trial is listed in `skipped`.
  Compare `pagination.candidates` for the page count, overflow count,
  `sparsePages` and `nearEmptyPages` of each successful pass. The matching
  `sparseDepths` are fractions of the usable height reached on those pages.
  A body ending within the first 15% of the usable height is near-empty.
  After overflow, an interior page like this offsets a one-page saving.
  A near-empty last page only breaks ties. The cover, contents and slides
  are exempt. The selected draft never exceeds the original page count.
- PDF `quality.score` starts at 100. Read `quality.deductions` for error,
  overflow, blank page, contrast, small footnote, orphan heading, wide table
  and short-page penalties. Each category counts a page once. A hard error
  caps the score at 49. A table continuation alone has no penalty.
  Short-page checks skip the first and last pages, landscape layouts and
  recognised contents pages. They use the lowest text or raster image in
  the body. Check `geometryChecked` before relying on these measurements.
  In `layout-v2`, a repeated header with just one to three aligned rows
  and a possible detached caption each cost four points per affected page.
  Small raster labels cost two. A final text-only page below 15% depth in
  a document of at least three pages costs two, excluding blank pages,
  landscape and recognised contents pages. Inspect those pages directly.
  Raster estimates use pixel patterns locally without OCR. Each image is
  limited to 16 megapixels and PDF inspection has a 120 megapixel budget.
  Check rotated images, vector diagrams and uncertain detections by eye.
- An advisory is a risk signal, not a failure. Chasing every advisory
  burns turns; chase the ones that name real reader pain.
- Re-run only what changed: content edits mean `typeset_document` then
   `audit_document` again (audit reads the fresh PDF).
- Warm compiles take well under a second; do not batch edits out of
  fear of recompiling.
- On `COMPILE_FAILED` read the message: it carries Typst's file, line,
  and column. Math (`$...$`) needs the mitex package, which ships with
  typeset-mcp: no download is involved.
