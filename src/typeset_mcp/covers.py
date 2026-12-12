"""Report covers are independent of the body style and slide title pages."""

from __future__ import annotations

import json
import re
from pathlib import Path

COVER_ALIASES = {"A": "formal", "B": "technical", "C": "bold"}
COVER_LAYOUTS = (*COVER_ALIASES.values(), "plain", "course", "titlepage", "minimal")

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
    """Use the printable cover unless the author selected another layout."""
    requested = str(settings.get("cover", "")).strip()
    if requested.lower() in COVER_LAYOUTS:
        return requested.lower()
    return COVER_ALIASES.get(requested.upper(), "formal")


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


def _report_cover(data: dict, layout: str) -> str:
    from .mdconvert import _author_markup

    zh = data.get("lang", "zh") == "zh"
    title = _text(data["title"])
    label = _first(data, "reportNo")
    if not label:
        prefix = re.match(r"^(实验报告|Lab Report)[:：]\s*(.+)$", title, re.I)
        if prefix:
            label, title = prefix.groups()
        else:
            label = "报告" if zh else "REPORT"
    course = _first(data, "course")
    header = " · ".join(filter(None, [_first(data, "institution"), _first(data, "department"), course]))
    if layout == "bold" and re.fullmatch(r"[\u3400-\u9fff]{4}", title):
        title = title[:2] + "#linebreak()" + title[2:]
    details = [
        ("实验环境", "Environment", _first(data, "environment")),
        ("姓名" if course else "作者", "Author", _author_markup(data)),
        ("学号", "Student ID", _first(data, "studentId")),
        ("指导教师", "Instructor", _first(data, "instructor")),
        ("日期", "Date", _first(data, "date")),
    ]
    rows = "".join(f"([{cn if zh else en}], [{value}]), " for cn, en, value in details if value)
    graphic = ""
    image = data.get("coverImage")
    if layout == "technical" and image:
        if image == "track":
            graphic = (_TEMPLATE_DIR / "track.typ").read_text(encoding="utf-8")
            if not zh:
                graphic = graphic.replace("巡线小车", "Robot").replace("相机视野", "Camera view").replace("闭合黄线", "Track")
        else:
            path = json.dumps(str(image).replace("\\", "/"), ensure_ascii=False)
            graphic = f'#image({path}, width: 100%, height: 244pt, fit: "contain")'
    template = (_TEMPLATE_DIR / "report.typ").read_text(encoding="utf-8")
    return (template + f'\n#ts-cover("{layout}", [{header}], [{label}], [{title}], '
            f'[{_first(data, "subtitle")}], ({rows}), [{graphic}])\n')


def build_cover(settings: dict, title: str | None = None) -> str:
    """Return Typst source for the cover page, or an empty string."""
    data = dict(settings)
    if title and not _text(data.get("title")):
        data["title"] = title
    if not _text(data.get("title")):
        return ""
    layout = choose_layout(data)
    if layout in BUILDERS:
        return BUILDERS[layout](data)
    return _report_cover(data, layout)
