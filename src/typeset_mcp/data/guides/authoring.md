<!-- description: Markdown habits that typeset well: headings, tables, code, CJK. -->
# Authoring for typesetting

These are the habits behind `validate_document` and `audit_document`.

## Structure

- One `#` heading per document; it becomes the title. No `#` is legal
  (frontmatter `title` or the filename is used), but a real title reads
  better.
- Never skip heading levels; jump from `##` to `####` breaks the outline.
- Section titles stay distinct; duplicates confuse navigation.

## Tables

- Every body row must match the header's column count.
- A4 portrait with 2.2 cm margins is comfortable at 4-5 columns; more
  columns force tiny type.

## Code

- Close every fence; an unclosed fence swallows the rest of the file.
- Keep code lines under ~90 characters. Code blocks do not wrap; long
  lines overflow the block and trip `TEXT_OVERFLOW_RISK`.

## CJK

- Do not insert manual spaces between Chinese and Latin; the engine
  handles spacing, and manual spaces double it.
- Punctuation is kept off line starts automatically; no workaround
  needed.

## Math and images

- Inline math `$...$`, block math `$$...$$`. First math compile
  downloads the mitex package (network) and caches it.
- Image paths are relative to the Markdown file; `validate_document`
  checks they exist before anything is built.
