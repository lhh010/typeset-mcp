"""Cover pages with several layouts.

The Typst for each layout lives in data/covers/*.typ as a template with
@@NAME@@ placeholders, so this module only chooses a template and fills it
in. `cover: plain | course | titlepage | minimal` selects one explicitly;
when omitted, the layout is inferred from the frontmatter present.

  plain     title, subtitle, author and date centred (the original look)
  course    title, then a label/value table for course, student and date
  titlepage full title page: title block up top, details at the bottom
  minimal   title and one subtitle line only, for sheets and handouts
"""

from __future__ import annotations

from pathlib import Path

COVER_LAYOUTS = ("plain", "course", "titlepage", "minimal")

# Keys that only make sense on a course-style cover.
COURSE_KEYS = ("course", "institution", "department", "studentId", "instructor")

_TEMPLATE_DIR = Path(__file__).parent / "data" / "covers"


def _text(value) -> str:
    from .mdconvert import _escape

    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return _escape(", ".join(str(v).strip() for v in value if str(v).strip()))
    return _escape(str(value).strip())


def _first(settings: dict, *keys: str) -> str:
    for key in keys:
        value = _text(settings.get(key))
        if value:
            return value
    return ""


def choose_layout(settings: dict) -> str:
    """Pick the layout named by `cover`, or infer one from the metadata.

    Inference only chooses between plain and course: both are full cover
    pages followed by an outline, so the document keeps its structure either
    way. The minimal and titlepage layouts change that structure and must
    be requested explicitly.
    """
    requested = settings.get("cover")
    if isinstance(requested, str) and requested in COVER_LAYOUTS:
        return requested
    if any(_text(settings.get(key)) for key in COURSE_KEYS):
        return "course"
    return "plain"


def _line(markup: str, prefix: str = "") -> str:
    """Indent one Typst line for use inside an align block."""
    return ("  " + markup) if markup else ""


def _subtitle_block(subtitle: str) -> str:
    if not subtitle:
        return ""
    return "  #v(0.7em)" + chr(10) + "  #text(size: 15pt, fill: luma(90))[" + subtitle + "]"


def _fill(template: str, values: dict) -> str:
    for name, value in values.items():
        template = template.replace("@@" + name + "@@", value)
    return template


def _course(settings: dict) -> str:
    pairs = [
        ("课程", _first(settings, "course")),
        ("开课院系", _first(settings, "department", "institution")),
        ("姓名", _first(settings, "author")),
        ("学号", _first(settings, "studentId")),
        ("任课教师", _first(settings, "instructor")),
        ("日期", _first(settings, "date")),
    ]
    rows = [
        "    [" + label + "], [" + value + "], "
        for label, value in pairs
        if value
    ]
    template = (_TEMPLATE_DIR / "course.typ").read_text(encoding="utf-8")
    return _fill(template, {"TITLE": _text(settings.get("title")), "SUBTITLE": _subtitle_block(_text(settings.get("subtitle"))), "ROWS": chr(10).join(rows)})


def _titlepage(settings: dict) -> str:
    from .mdconvert import _author_markup

    author = _author_markup(settings)
    institution = _first(settings, "institution", "department")
    date = _first(settings, "date")
    report_no = _text(settings.get("reportNo"))
    parts = []
    if author:
        parts.append("  #text(size: 14pt)[" + author + "]")
    if institution:
        parts.append("  #v(0.3em)" + chr(10) + "  #text(size: 11pt, fill: luma(70))[" + institution + "]")
    if date:
        parts.append("  #v(0.9em)" + chr(10) + "  #text(size: 11pt, fill: luma(90))[" + date + "]")
    if report_no:
        parts.append("  #v(0.3em)" + chr(10) + "  #text(size: 9pt, fill: luma(130))[" + report_no + "]")
    template = (_TEMPLATE_DIR / "titlepage.typ").read_text(encoding="utf-8")
    values = {
        "TITLE": _text(settings.get("title")),
        "SUBTITLE": _subtitle_block(_text(settings.get("subtitle"))),
        "AUTHOR": chr(10).join(parts),
        "INSTITUTION": "",
        "DATE": "",
        "REPORTNO": "",
    }
    return _fill(template, values)


def _minimal(settings: dict) -> str:
    subtitle = _text(settings.get("subtitle"))
    sub_line = (chr(10) + "#v(0.4em)" + chr(10) + "#text(size: 12pt, fill: luma(90))[" + subtitle + "]") if subtitle else ""
    template = (_TEMPLATE_DIR / "minimal.typ").read_text(encoding="utf-8")
    return _fill(template, {"TITLE": _text(settings.get("title")), "SUBTITLE": sub_line})


def _plain(settings: dict) -> str:
    from .mdconvert import _cover_block

    return _cover_block(
        _text(settings.get("title")),
        _text(settings.get("subtitle")) or None,
        settings.get("author"),
        _text(settings.get("date")),
        author_notes=settings.get("authorNotes"),
    )


def modern_cover(settings: dict, title: str, *, slide: bool = False) -> str:
    """Use the report number as a small running label when supplied."""
    from .mdconvert import _author_markup

    zh = settings.get("lang", "zh") == "zh"
    default = ("演示文稿" if slide else "报告") if zh else ("PRESENTATION" if slide else "REPORT")
    label = _first(settings, "reportNo") or default
    template = (_TEMPLATE_DIR / "modern.typ").read_text(encoding="utf-8")
    args = [_text(title), _first(settings, "subtitle"), _author_markup(settings),
            _first(settings, "date"), label]
    fields = ", ".join(f"[{value}]" for value in args)
    return template + f"\n#ts-cover({fields}, slide: {str(slide).lower()})\n"


BUILDERS = {"plain": _plain, "course": _course, "titlepage": _titlepage, "minimal": _minimal}


def build_cover(settings: dict, title: str | None = None) -> str:
    """Return Typst source for the cover page, or an empty string."""
    data = dict(settings)
    if title and not _text(data.get("title")):
        data["title"] = title
    if not _text(data.get("title")):
        return ""
    if data.get("style") == "modern" and not data.get("cover") and choose_layout(data) == "plain":
        return modern_cover(data, str(data["title"]))
    return BUILDERS[choose_layout(data)](data)
