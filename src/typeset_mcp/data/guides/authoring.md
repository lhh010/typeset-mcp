<!-- description: Markdown habits that typeset well: headings, tables, code, images, mermaid, CJK. -->
# Authoring for typesetting

These are the habits behind `validate_document`, `measure_document`, and
`audit_document`.

## Structure

- One `#` heading per document; it becomes the title. With frontmatter
  `title` set the title is covered; with neither, the filename is used
  (`H1_MISSING` advises, and report/beamer covers need the frontmatter
  title anyway).
- Sections may start at `##`: minimal and report promote the top level
  one step automatically, so numbering starts at 1 instead of 0.1. In
  beamer `##` stays the slide boundary by design.
- Never skip heading levels; jumping from `##` to `####` breaks the outline.
- Section titles stay distinct; duplicates confuse navigation.

## Frontmatter keys

`title` (str), `subtitle` (str), `author` (str or list), `date`
(string or unquoted ISO date, both fine), `lang` (str, default zh),
`theme` (minimal | report | homework | beamer | academic), `numbering` (bool, page numbers,
default true), `headingNumbering` (bool, section numbers, default true — set false when
titles carry manual numbers; when most headings already start with a number
and you do not set this key, numbering switches off by itself so numbers
are not doubled), `style` (classic | modern | editorial | mono),
`fontFamily` (sans | serif for styled documents), `keywords` (list of str),
`stylesheet` (.typ path or list), `buildDir` (relative directory),
`cjkSpacing` (bool, gap between CJK and Latin text, default true — set false
to keep such text exactly as written).
`runningHeader` (bool, default false — see below).
Unknown keys are advisory findings; wrong types are errors with the
expected type in the message.

## Clickable page index

Use `pageIndex: true` for one linked entry per physical PDF page, including
the cover and chapter outline. The extra index sheets follow the document.
The default is off. This setting is independent of `outline` and works in
frontmatter, `typeset.yaml` and chapter manifests.

With the index on, `indexSummaries` and `indexBacklinks` default to true.
Turn off the former for a compact title list or the latter to hide the
return link in the top left margin. Click any row to jump to its page.

Automatic entries use the current heading and a local text excerpt.
For a precise summary, inspect the final page first, then supply a short
plain-text override. Page numbers start at 1. Recheck after repagination.

```yaml
pageIndex: true
pageSummaries:
  2: "本页按章节列出架构、测试与部署说明。"
  5: "时序图展示渲染队列如何合并同类绘制命令。"
```

## Running header

A report or book longer than a few pages gives no sign of which chapter a page
belongs to. Set `runningHeader: true` to put the current top-level heading in
the top margin, right-aligned and grey. It is off by default because it changes
every body page.

- The name is looked up at layout time, so a chapter that spans several pages
  keeps its name on each of them; nothing is counted.
- A document that only uses `##` falls back to the level-2 heading.
- The cover, the contents page and page one carry no header. Slides and the
  homework info block ignore the key.
- A book takes the key from its manifest, so every chapter is named.

## Image size and pagination

The default `imageLayout: adaptive` limits ordinary diagrams on single-column
pages to 55–65% of the page body, depending on neighbouring text. A figure
can shrink a further 15% near a page boundary. In `measure_document`, use
`pageFitMinScale` as the lower bound relative to the planned dimensions.

For a standalone raster diagram with small labels, adaptive layout may
raise that limit to 78% and keep the resulting size at the page boundary.
Explicit dimensions and shared-caption grids retain their own rules.
Look for `images[].contentKind` (`diagram`, `text`, `continuous-tone`,
`icon`, or `unknown`). These are local visual estimates. A continuous-tone
image may be a photograph or a screenshot of a scene.
`estimatedInkHeightPt` estimates the visible height of repeated letter-like
shapes at the smallest planned scale. The estimate is omitted when there
is too little evidence. An `IMAGE_TEXT_SMALL` warning below 5pt suggests
checking the diagram at print size or adding a separate enlarged view.
If the layout is already full, use `create_detail_views` on the built PDF
to make an optional screen-reading supplement without repaginating the text.

To present a set of two to four related images under one caption, leave
the first alt texts empty, then put the common caption and label on the
last one, e.g. `![Model outputs](last.png){#fig-results}`. Keep them in
consecutive paragraphs. Large sets of two to four anonymous images can
also form a grid. Use a separate label per image for independent figures.
Keep explicit dimensions for exceptions. Slides and academic columns
retain their specialised layouts.

In adaptive layout, compatible landscape screenshots in one section share
a pixel scale even with separate figure labels. For example, 800 × 400
and 1200 × 500 crops from the same terminal keep a 2:3 width ratio.
When `pageFitMinScale` is 1, a matched figure moves to the next page
instead of shrinking independently. A new heading starts a fresh scale.
Explicit dimensions, tall diagrams and shared-caption grids are independent.

With `imageLayout: single` (the previous default), unsized standalone raster images in
one heading section share the same points per pixel. Prose and captions
can separate the screenshots. A new heading resets the scale. At 96 dpi,
400 × 200 px and 600 × 250 px print at 300 × 150 pt and 450 × 187.5 pt
when space permits. If a larger crop needs shrinking, its peers shrink
with it. This preserves matching font sizes when the original screenshots
use the same pixel density and zoom. Explicit dimensions take precedence.

`imageLayout: auto` considers adjacent image-only paragraphs, including
images separated by blank lines. A prose paragraph starts a new group.
Large landscape screenshots usually get their own row. A tall image
gets a height limit. Small images stop at their natural 96 dpi size.
Grouped images share a scale and use their alt text as numbered captions.

Use `imageLayout: pairs` to request two per row. Panoramas and tall captures
with a long side at least four times their short side get a separate row.
If the scale needed to fit two images differs by more than a factor of
two, they fit separately. Images up to 64 × 64 px keep their natural size.
Inspect `measure_document.images` for `fitWidthPt`, `fitHeightPt` and
`pointsPerPixel`. An `IMAGE_DETAIL_RISK` suggests checking legibility
or splitting a long screenshot at a meaningful boundary. Explicit
dimensions, images mixed with text and table cells stay outside automatic
groups. Keep captions short on slides. Preview tall images and
text-heavy screenshots at the delivery size.

```markdown
![Original image](original.png)
![Segmentation mask](mask.png)
```

### Scrolling captures

Set `longImages: split` for scrolling captures of terminals or web pages.
It applies to a standalone, unsized PNG, JPEG or WebP at least twice as
tall as it is wide when the fitted image would exceed 96% of the usable
height. Slides, inline images, tables and explicit dimensions keep their
usual sizing. The default `longImages: fit` fits the original on one page.

`measure_document` reports `images[].parts` for a planned split. The fitted
height is the sum before seam overlap. Measuring creates no images.
During compilation the engine looks for quiet rows near each cut. If no
gap is available, adjacent pieces overlap by up to 32 source pixels.
Review seams at full size. The original stays intact. Numbered PNG pieces
are cached in `.typeset-assets/`. One capture is limited to 80 megapixels
and 24 pieces. Longer captures scale down to the piece limit.

### Manual page breaks

Put `::: pagebreak` in a standalone paragraph with a blank line on either
side. A break at a page boundary is harmless. Repeated breaks do not
force empty pages. Fenced code and inline examples stay literal.

```markdown
![Test run](terminal.png)

::: pagebreak

## Appendix
```

`pagination: balanced` compares normal, compact and open paragraph spacing.
If a styled single-column layout still has short interior pages, an optional
fourth pass restores the usual paragraph gaps in compact text and allows
more line spacing in long tables with short continuations. Explicit page
breaks remain in place. The extra pass cannot increase the winning page count.
It never changes the font size or an author's specified image dimensions.
The default is `normal`. Slides retain their section breaks. Short styled
tables up to 180pt high move together, while longer tables may span pages.
For regular rows averaging at most 25pt, a styled single-column table up
to 48% of the usable height also stays together if at most 65pt would
spill to the next page. Tables with images and tall wrapped cells can
still flow. The estimator reports `tables[].keepTogether` for body tables.

## Academic papers

Set `theme: academic` for A4, 10pt serif text and a 16pt gutter. Supply
`title`, `author`, optional `authorNotes`, `affiliation`, `abstract` and
`keywords` as frontmatter. Use plain text for the abstract. Start sections
with `##`. No extra title or contents page is inserted. Keep the header
short enough to fit on page one.

With grouping enabled, a single diagram wider than one column and at
least 1.8 times as wide as tall can float across both columns. Follow it
with a separate paragraph beginning with the exact alt text and a colon.
This keeps the caption attached to the diagram.

```markdown
![Figure 1](pipeline.png)

*Figure 1: Processing stages and their outputs.*
```

## Visual style

`style: editorial` uses a serif body with warm accents. `style: mono`
removes table shading and uses outlined code blocks for printing. Embedded
images and syntax highlights may retain colour.

Try `style: modern` with `accent: teal`. A4 reports use 22pt chapter
headings and 15pt accent-coloured sections. Slides use 29pt section titles,
20pt body text and a progress bar. Single images and Mermaid diagrams are
centred. Tables have a tinted header and alternating row shading.

The same keys work in `typeset.yaml` and in a multi-chapter manifest.
Choose an accent from `blue`, `teal`, `green`, `orange`, `purple`, `gray`
or `dark`. A modern report or slide footer uses the title by default.
Set `footer` to supply a shorter label. `numbering: false` hides the
page counter and slide progress bar.

- `fontFamily: sans` (default) uses Noto Sans SC with PingFang SC and
  Microsoft YaHei as fallbacks, so inline English, digits and identifiers
  match the Chinese text around them.
- `fontFamily: serif` uses Noto Serif SC for a book-like feel. Screens show
  it less crisply at body size, and machines without the font fall back to
  a system serif.
- Outside the academic theme, omitting `style` keeps the original look, so existing documents do not
  change when the server is upgraded.

### Alerts

In modern documents, begin a block quote with `[!NOTE]`, `[!TIP]`,
`[!IMPORTANT]`, `[!WARNING]` or `[!CAUTION]`. The label follows `lang`.
The contents can include strong text, code and lists.

```markdown
> [!TIP]
> Check **every** page that contains a wide table.
```

## Covers

`cover` selects a cover layout for the `report` theme:

| Layout | Look | Use it for |
|---|---|---|
| `A` / `formal` (default) | Centred title, double rule and aligned metadata | Printed reports |
| `B` / `technical` | Left-aligned title, optional diagram and metadata grid | Engineering reports |
| `C` / `bold` | Dark blue background, large ivory title | Digital editions |
| `plain` | Title, subtitle, author and date, centred | Short reports |
| `course` | Title, then a label/value block for course, student and date | Homework and lab reports |
| `titlepage` | Title at the top, author/institution/date at the bottom | Theses and long reports |
| `minimal` | Title and one subtitle line, no page of its own | Cheatsheets and handouts |

Omitting `cover` always selects A, including for modern and editorial
reports and chapter manifests. Set `reportNo` for a custom label.
`institution`, `department` and `course` form the running header.
`environment`, `author`, `studentId`, `instructor` and `date` are optional.
Quote student IDs to preserve leading zeros. On B, set `coverImage` to
a local image path relative to the Markdown file, or use `track` for
the built-in line-following robot schematic. Omit it for a text-only B.

- `outline: false` skips the contents page while keeping a full report cover.
- `minimal` takes no page and no outline, so a one-page sheet stays one page.
- `titlepage` also shows `reportNo` when present.
- `cover` only applies to `theme: report`; beamer and homework ignore it.

## Tables

- Every body row must match the header's column count.
- Under `style: modern` the header row is tinted and bold automatically;
  do not hand-format header cells with bold markers.
- A short label is never broken across lines: a column is given at least the
  width of its shortest unbreakable cell before the rest is shared out.
- Chinese next to a digit or a Latin letter gets a quarter-em gap by
  convention, so `第2组` is set as `第 2 组`. In a short label you may want
  the text as written: set `cjkSpacing: false` in the frontmatter.
- In modern tables with a long identifier, short columns keep their
  natural widths and long fields share the remaining space. Leave
  underscores and long numeric IDs intact. The renderer adds wrap
  opportunities without inserting spaces into the identifier.
- A4 portrait with 2.2 cm margins fits roughly 470pt of table; that is
  comfortable at 4-5 columns. `measure_document` estimates each table's
  width (`estWidthPt`) before you compile.

## Code

- Close every fence; an unclosed fence swallows the rest of the file.
- Keep code lines under ~90 characters. Code blocks do not wrap; long
  lines overflow the block and trip `TEXT_OVERFLOW_RISK`.

## Images

- Reference images by path relative to the Markdown file;
  `validate_document` checks they exist before anything is built.
- Supported formats: png, jpg, gif, webp, svg.
- Carry the intended display width into Markdown, e.g.
  `![Project icon](icon.png){width=15%}`. A 1024 px icon and a 1024 px
  screenshot can need very different sizes. During LaTeX conversion,
  multiply the local image width by its enclosing minipage fraction.
  Keep images on the same Markdown line to lay them out side by side.
- Unsized raster images use a 96 dpi natural size within the theme's
  text width and height. Tall diagrams keep their aspect ratio and
  move to a new page when needed.
- Remote `https://` images work: the build localizes them into
  `.typeset-assets/` on the next `typeset_document` call (network
  needed once, then cached). Private, loopback, and link-local
  addresses (including cloud metadata) are refused by the egress
  guard and the reference is dropped with a manifest entry; start
  the server with `--allow-private-images` for trusted intranet
  sources.

## Diagrams (mermaid)

- Fence a mermaid diagram with ```mermaid. It renders at Typst-compile
  time through the mmdr package: no browser, no extra binary.
- mmdr ships with typeset-mcp, so diagrams compile offline.
- Keep diagrams modest (a dozen nodes); huge graphs shrink to fit and
  lose detail.

## Themes

- `theme: minimal` (default): running text, numbered pages.
- `theme: report`: centered cover (title, subtitle, author, date from
  frontmatter) plus a generated table of contents; the body starts on
  page 3. A report needs a title (frontmatter `title` or one `#`
  heading) — validation enforces this.
- `theme: beamer`: 16:9 landscape slides at 18pt; every `##` heading
  opens a new slide, the cover becomes a title slide. Keep slide bodies
  to a handful of lines and one idea per slide. Needs a title like
  report.
- frontmatter `title`, `author`, and `keywords` are written into the
  PDF metadata (visible in readers and search).

## Custom styles, build directory, project config

- `stylesheet: my-style.typ` (or a list) inlines your Typst rules after
  the theme, overriding fonts, sizes, and colors for the whole document.
  Paths are relative to the Markdown file and must end in `.typ`;
  validation fails early when the file is missing.
- `buildDir: build` moves the draft pair `<stem>.build.typ/pdf` into
  that subdirectory; image references are rewritten automatically, so
  assets stay where they are.
- A `typeset.yaml` in the document's directory or any ancestor up to the
  workspace root supplies defaults for every key above; frontmatter still
  wins. One file can theme a whole document tree.

## CJK

- Non-ASCII image filenames work as-is (the engine undoes the markdown
  parser's percent-encoding before compiling).
- A literal `~` in body text survives (`~/lab5_ws` renders as written);
  prefer inline code for paths anyway for monospace.
- Do not insert manual spaces between Chinese and Latin; the engine
  handles spacing, and manual spaces double it.
- Punctuation is kept off line starts automatically; no workaround
  needed.

## Cross-references

Add a label after a heading with `{#label}` syntax:

```markdown
## Method Overview {#method}

As described in {{@method}}, we use...
```

References render as "Section 2" style (requires `headingNumbering: true`, the default).

## Figures and tables

Give a figure a label and it is numbered automatically; the alt text
becomes its caption. Put a caption line starting with `:` under a table to
number the table. Refer to either with the same `{{@label}}` syntax.

```markdown
![System architecture](arch.png){#fig-arch}

As {{@fig-arch}} shows, the system has two layers.

| Method | Accuracy |
|---|---|
| Baseline | 0.81 |

: Accuracy of each method {#tbl-acc}

Results are listed in {{@tbl-acc}}.
```

- Numbers ("图 1", "表 1") come from Typst, so inserting a figure never
  breaks later references. Captions in English documents read "Figure 1".
- A figure without a label is not numbered and keeps no caption.
- Do not hand-write "图 1" in the text; use `{{@label}}` so it stays correct.

## Citations

Cite with Pandoc's bracket syntax and point at a `.bib` file:

```markdown
TCP is specified in [@postel1981]; see also [@langley2004].

Both works [@postel1981; @langley2004] motivate this design.

::: bibliography refs.bib
:::
```

The bibliography is generated where the block stands, titled "参考文献"
in Chinese documents and "References" in English ones. Set
`bibStyle` in frontmatter to one of Typst's built-in styles to override the
default (GB/T 7714 for zh, IEEE for en), and `bibTitle` to rename it.
`numeric`, `author-date` and `chicago` are not style names Typst knows, so
they fail validation; the alternatives are `gb-7714-2015-numeric`,
`gb-7714-2015-author-date`, `ieee`, `apa`, `chicago-author-date`,
`chicago-notes`, `american-medical-association`, `american-chemical-society`,
`american-psychological-association`, `modern-language-association` and
`elsevier-harvard`.

- `[@a; @b]` prints as `[1], [2]`. Typst 0.15 cites one work per call, so
  the numbers are not merged; write what you want the reader to see.
- In `[见 @x, 第 3 页]` the words around the key are set as ordinary text,
  before and after the number. That is deliberate: Typst's `supplement`
  argument drops the page number under GB/T 7714, the default for Chinese.

- `[text][1]` is a reference-style link, not a citation; only `@key` inside
  brackets cites.
- Keep the `.bib` file inside the document's directory: the path is resolved
  relative to the Markdown file.

## Two-column layouts

Use container syntax for side-by-side content:

```markdown
::: columns
Left content (bullets, text, small images)
::: column-break
Right content
:::
```

In beamer slides this creates a fixed 50/50 grid; in other themes it creates
flowing two-column text.

## Footnotes

- Standard Markdown syntax: `[^label]` in the body and a `[^label]: note text` definition anywhere in the document.
- They render as real page-bottom footnotes; prefer them over inline parentheses for author notes, source remarks, and side evidence.

## Math

- Inline math `$...$`, block math `$$...$$`. mitex ships with typeset-mcp,
  so math compiles offline.
