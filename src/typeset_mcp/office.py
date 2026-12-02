"""Structural review of Word and PowerPoint Open XML packages."""

from __future__ import annotations

import posixpath
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from .audit import MAX_PER_CODE
from .errors import TypesetError

OFFICE_FORMATS = {".docx", ".pptx"}
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
REL_ID = "{%s}id" % NS["r"]
W = "{%s}" % NS["w"]
MAIN_PARTS = {
    ".docx": ("word/document.xml", "wordprocessingml.document"),
    ".pptx": ("ppt/presentation.xml", "presentationml.presentation"),
}


def _xml(package: ZipFile, name: str) -> ET.Element:
    if package.getinfo(name).file_size > 64 * 1024 * 1024:
        raise TypesetError("OFFICE_PART_TOO_LARGE", f"{name} exceeds the 64 MiB review limit")
    with package.open(name) as stream:
        return ET.parse(stream).getroot()


def _relationships(package: ZipFile, part: str) -> dict[str, str]:
    folder, name = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", name + ".rels")
    if rels not in package.NameToInfo:
        return {}
    targets = {}
    for rel in _xml(package, rels):
        if rel.get("TargetMode") != "External":
            target = posixpath.join(folder, unquote(rel.attrib["Target"]))
            targets[rel.attrib["Id"]] = posixpath.normpath(target).lstrip("/")
    return targets


@contextmanager
def open_office(path: Path):
    """Check the package type before inspecting it or opening a desktop app."""
    if not path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist")
    try:
        with ZipFile(path) as package:
            part, kind = MAIN_PARTS[path.suffix.lower()]
            content_type = f"application/vnd.openxmlformats-officedocument.{kind}.main+xml"
            types = _xml(package, "[Content_Types].xml")
            if part not in package.NameToInfo or not any(
                entry.get("PartName") == "/" + part and entry.get("ContentType") == content_type
                for entry in types
            ):
                raise ValueError("extension and Office package type do not match")
            yield package
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError, RuntimeError) as exc:
        raise TypesetError("INVALID_OFFICE_DOCUMENT", f"Cannot read {path.name}: {exc}") from exc


def _text_width(section):
    """Explicit section text width in EMUs (one twip is 635 EMUs)."""
    if section is None:
        return None
    size = section.find("w:pgSz", NS)
    margins = section.find("w:pgMar", NS)
    if size is None or margins is None or W + "w" not in size.attrib:
        return None
    left, right = margins.get(W + "left"), margins.get(W + "right")
    if left is None or right is None:
        return None
    return 635 * (int(size.get(W + "w")) - int(left) - int(right))


def audit_office(path: Path) -> dict:
    """Audit explicit source properties. Word locations use body paragraph order."""
    counts = Counter()
    findings = []
    errors = 0
    metrics = {}

    def report(code, level, location, message, hint):
        nonlocal errors
        counts[code] += 1
        errors += level == "error"
        if counts[code] <= MAX_PER_CODE:
            findings.append(dict(code=code, level=level, **location, message=message, hint=hint))

    def check_images(root, location, rels, package):
        for blip in root.iter("{%s}blip" % NS["a"]):
            rid = blip.get("{%s}embed" % NS["r"])
            if rid and rels.get(rid) not in package.NameToInfo:
                report("MISSING_EMBEDDED_IMAGE", "error", location,
                       f"Embedded image {rid} has no package part.", "Reinsert the image.")

    with open_office(path) as package:
        if path.suffix.lower() == ".docx":
            part = "word/document.xml"
            body = _xml(package, part).find("w:body", NS)
            if body is None:
                raise ValueError("missing Word document body")
            rels = _relationships(package, part)
            paragraphs = list(body.iter("{%s}p" % NS["w"]))
            metrics["bodyParagraphs"] = len(paragraphs)
            # Word stores section settings at the end of the section.
            width = _text_width(body.find("w:sectPr", NS))
            widths = {}
            for paragraph in reversed(paragraphs):
                section = paragraph.find("w:pPr/w:sectPr", NS)
                if section is not None:
                    width = _text_width(section)
                widths[paragraph] = width
            for i, paragraph in enumerate(paragraphs, 1):
                location = {"paragraph": i}
                check_images(paragraph, location, rels, package)
                for extent in paragraph.findall(".//wp:inline/wp:extent", NS):
                    width = widths[paragraph]
                    if width and int(extent.attrib["cx"]) > width + 12700:
                        report("INLINE_DRAWING_TOO_WIDE", "advisory", location,
                               "Inline drawing exceeds the section text width.", "Review this paragraph in Word.")
                for prop in paragraph.findall(".//wp:docPr", NS):
                    if not (prop.get("descr") or prop.get("title") or "").strip():
                        report("DRAWING_WITHOUT_ALT_TEXT", "advisory", location,
                               "Drawing has no description.", "Check whether it needs alternative text.")
        else:
            part = "ppt/presentation.xml"
            root = _xml(package, part)
            size = root.find("p:sldSz", NS)
            if size is None:
                raise ValueError("missing slide size")
            width, height = int(size.attrib["cx"]), int(size.attrib["cy"])
            order = root.findall("p:sldIdLst/p:sldId", NS)
            metrics["slides"] = len(order)
            targets = _relationships(package, part)
            for i, slide_id in enumerate(order, 1):
                slide_part = targets[slide_id.attrib[REL_ID]]
                slide = _xml(package, slide_part)
                location = {"page": i}
                check_images(slide, location, _relationships(package, slide_part), package)
                for shape in slide.findall("p:cSld/p:spTree/*", NS):
                    # Only explicit unrotated top-level transforms use slide coordinates.
                    xfrm = shape.find("p:spPr/a:xfrm", NS)
                    if xfrm is None or int(xfrm.get("rot", "0")):
                        continue
                    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
                    if off is None or ext is None:
                        continue
                    x, y = int(off.attrib["x"]), int(off.attrib["y"])
                    right, bottom = x + int(ext.attrib["cx"]), y + int(ext.attrib["cy"])
                    if min(x, y) < -12700 or right > width + 12700 or bottom > height + 12700:
                        prop = shape.find(".//p:cNvPr", NS)
                        name = prop.get("name", "Shape") if prop is not None else "Shape"
                        report("SHAPE_OUTSIDE_SLIDE", "advisory", location,
                               f"{name} extends beyond the slide.", "Check the slide preview for clipping.")
    total = sum(counts.values())
    return {"ok": errors == 0, "source": str(path), "format": path.suffix.lower()[1:],
            "errorCount": errors, "advisoryCount": total - errors, "counts": dict(counts),
            "findingsTruncated": total - len(findings), "findings": findings, "metrics": metrics}
