"""An optional linked appendix, derived from the winning PDF's physical pages."""

from collections import defaultdict
import json
from math import ceil
from pathlib import Path
import re
from unicodedata import east_asian_width

import pypdfium2 as pdfium
from pypdf import PdfReader

from .errors import TypesetError


def index_capacity(settings):
    rows = 4 if settings.get("theme") == "beamer" else 9
    return rows if settings.get("indexSummaries", True) else 2 * rows


def index_settings_error(settings):
    for key in ("pageIndex", "indexSummaries", "indexBacklinks"):
        if key in settings and not isinstance(settings[key], bool):
            return f"{key} must be true or false"
    overrides = settings.get("pageSummaries", {})
    if not isinstance(overrides, dict) or any(
        not re.fullmatch(r"[1-9][0-9]{0,8}", str(page))
        or not isinstance(text, str) or not text.strip()
        for page, text in overrides.items()
    ):
        return "pageSummaries must map positive physical page numbers to nonempty strings"
    if len({int(p) for p in overrides}) != len(overrides):
        return "pageSummaries contains duplicate page numbers"
    return None


def _short(text, limit):
    """Bound a title or excerpt in half-em units, keeping Latin words intact."""
    text = " ".join(text.split())
    used = 0
    for pos, char in enumerate(text):
        used += 2 if east_asian_width(char) in ("W", "F") else 1
        if used > limit:
            end = text[:pos]
            if char.isascii() and char.isalnum() and " " in end[-16:]:
                end = end.rsplit(" ", 1)[0]
            return end.rstrip("，、,。 .；;") + "…"
    return text


def _prose_fragments(lines):
    """Keep wrapped prose together without merging commands, logs or captions."""
    paragraph = ""
    for line in lines:
        bullet = re.match(r"^(?:[•●]|\d+[.)]\s)\s*", line)
        if bullet:
            line = line[bullet.end():]
        line = re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])", "", line)
        # A code line or a transcript must not inherit the following
        # sentence's punctuation and look like a complete sentence itself.
        separate = (re.search(r"\s+#\s|^[$>#]|^\w+\s*=\s*|\.\.\.", line)
                    or re.search(r"\.(?:mp4|mov|avi)\b", line, re.I))
        if paragraph and (bullet or separate):
            yield paragraph
            paragraph = ""
        if separate:
            continue
        gap = " " if paragraph and paragraph[-1].isascii() and line[:1].isascii() else ""
        paragraph += gap + line
        # Short lines typically end a block, even without a period.
        if re.search(r"[。！？.!?:：）)]$", line) or len(line) < 32:
            yield paragraph
            paragraph = ""
    if paragraph:
        yield paragraph


def _excerpt(lines, headings):
    # Prefer the material under a new heading over a fragment from the
    # preceding section. Do not join an illustration caption to the prose.
    names = {re.sub(r"\s+", "", h) for h in headings}
    sections = [[]]
    for line in lines:
        if re.sub(r"\s+", "", line) in names:
            sections.append([])
        else:
            sections[-1].append(line)
    lines = [s for group in sections[1:] + sections[:1] for s in group]
    if not lines:
        return ""
    fragments = (s for group in sections[1:] + sections[:1] for s in _prose_fragments(group))
    candidates = []
    for fragment in fragments:
        for sentence in re.split(r"(?<=[。！？])|(?<=[.!?])\s+", fragment):
            sentence = sentence.strip()
            if len(sentence) < 12 or re.match(r"^(.{0,3}[，、；,;]|[-#])", sentence):
                continue
            if _short(sentence, 128) != sentence:
                # Prefer a complete sequence or clause to a cut-off word.
                for clause in re.split(r"[：；]|——", sentence):
                    if "→" in clause:
                        flow = clause.split("，", 1)[0]
                        if "→" in flow and _short(flow, 128) == flow:
                            return flow
                prefix = _short(sentence, 128)
                cuts = [m.start() for m in re.finditer(r"[；，]|——", prefix)]
                if cuts and cuts[-1] >= 20:
                    sentence = prefix[:cuts[-1]] + "…"
            complete = sentence.endswith(("。", "！", "？", ".", "!", "?"))
            if (complete or sentence.endswith("…")) and len(sentence) >= 22:
                return sentence
            candidates.append((complete, sentence))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1].rstrip("：:")
    return " · ".join(lines[:4])


def _titles(reader):
    titles = defaultdict(list)

    def visit(items):
        for item in items:
            if isinstance(item, list):
                visit(item)
            else:
                page = reader.get_destination_page_number(item)
                if page is not None and page >= 0:
                    titles[page + 1].append(str(item.title))

    visit(reader.outline)
    return titles


def _entries(pdf, settings, zh):
    reader = PdfReader(pdf)
    titles = _titles(reader)
    overrides = {int(k): v for k, v in settings.get("pageSummaries", {}).items()}
    summaries = settings.get("indexSummaries", True)
    current = ""
    with pdfium.PdfDocument(pdf) as doc:
        if summaries and overrides and max(overrides) > len(doc):
            raise TypesetError("INVALID_PAGE", f"pageSummaries page {max(overrides)} exceeds {len(doc)} source pages")
        for number, page in enumerate(doc, 1):
            try:
                width, height = page.get_size()
                text = page.get_textpage()
                try:
                    body = text.get_text_bounded(0, .07 * height, width, .93 * height)
                finally:
                    text.close()
                lines = [s.strip() for s in body.splitlines() if s.strip()]
                headings = titles[number]
                first = lines[0] if lines else ""
                if first.lower() in ("目录", "contents", "table of contents"):
                    title = first
                    excerpt = " · ".join(re.sub(r"\s+\d+$", "", s) for s in lines[1:6])
                elif number == 1 and settings.get("title") and not headings:
                    title = str(settings["title"])
                    excerpt = str(settings.get("subtitle") or _excerpt(lines, [title]))
                else:
                    title = headings[0] if headings else current
                    if not title:
                        title = first if first and len(first) < 40 else ("正文" if zh else "Text")
                    excerpt = _excerpt(lines, headings + [title])
                    if not excerpt:
                        excerpt = " · ".join(headings[1:]) or ("章节标题" if zh else "Section heading")
                if headings:
                    current = headings[-1]
                if not lines:
                    image = any(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]))
                    excerpt = (("图片页" if zh else "Image page") if image else
                               ("无可提取正文" if zh else "No extractable body text"))
                excerpt = overrides.get(number, excerpt)
                yield _short(title, 55), _short(excerpt, 128) if summaries else ""
            finally:
                page.close()


def _literal(text):
    # PDF text and overrides must never be interpreted as Typst markup.
    return json.dumps(re.sub(r"[\x00-\x1f]", " ", text), ensure_ascii=False)


def verify_index(pdf, info):
    """Check actual PDF destinations, including non-uniform final batches."""
    reader = PdfReader(pdf)
    count, sheets = info["sourcePages"], info["pages"]
    if len(reader.pages) != count + sheets:
        raise TypesetError("PAGE_INDEX_REFLOW", "The index changed pagination. Check page styles and summary lengths.")
    numbers = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages, 1)}

    def targets(number):
        for annot in reader.pages[number - 1].get("/Annots", []):
            dest = annot.get_object().get("/Dest")
            if dest is not None:
                dest = dest.get_object()
                if isinstance(dest, list) and dest:
                    yield numbers.get(getattr(dest[0], "idnum", None))

    first = 1
    for i in range(1, sheets + 1):
        end = ceil(count * i / sheets)
        linked = set(targets(count + i))
        for n in range(first, end + 1):
            if n not in linked:
                raise TypesetError("PAGE_INDEX_LINK", f"Missing index link to page {n}.")
            if info["backlinks"] and count + i not in targets(n):
                raise TypesetError("PAGE_INDEX_LINK", f"Page {n} lacks its return link. Check the page foreground or disable indexBacklinks.")
        first = end + 1
    info.update(links=count, returnLinks=count if info["backlinks"] else 0)


def indexed_source(source, pdf, settings):
    zh = settings.get("lang", "zh") == "zh"
    entries = list(_entries(pdf, settings, zh))
    count = len(entries)
    sheets = ceil(count / index_capacity(settings))
    summaries = settings.get("indexSummaries", True)
    backlinks = settings.get("indexBacklinks", True)
    # Distribute rows across the sheets so the last one isn't a single item.
    ends = [ceil(count * n / sheets) for n in range(1, sheets + 1)]
    label = "逐页索引" if zh else "Page index"
    wide = settings.get("theme") == "beamer"
    prefix = ""
    if backlinks:
        prefix = f"""#set page(foreground: context {{
  let p = here().page()
  if p <= {count} {{
    let target = {count + 1} + calc.floor((p - 1) * {sheets} / {count})
    place(top + left, dx: {51 if wide else 62}pt, dy: {14 if wide else 27}pt,
      link((page: target, x: 0pt, y: 0pt), box(
        inset: (x: 6pt, y: 3pt), radius: 3pt, fill: rgb("#eaf3f4"),
        text(font: ("Arial", "Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC"),
          size: 8.5pt, fill: rgb("#155a65"), weight: 600)[{label}])))
  }}
}})
"""
    parts = [prefix, source, "\n", (Path(__file__).parent / "data/pageindex.typ").read_text(encoding="utf-8")]
    start = 0
    for sheet, end in enumerate(ends, 1):
        rows = [f"({n}, {_literal(title)}, {_literal(excerpt)})"
                for n, (title, excerpt) in enumerate(entries[start:end], start + 1)]
        parts.append(f'\n#ts-page-index("{label}", {sheet}, {sheets}, {str(wide).lower()}, '
                     f'{str(summaries).lower()}, ({",".join(rows)},))\n')
        start = end
    return "".join(parts), dict(sourcePages=count, firstPage=count + 1, pages=sheets,
                                summaries=summaries, backlinks=backlinks,
                                customPages=sorted(map(int, settings.get("pageSummaries", {}))) if summaries else [])
