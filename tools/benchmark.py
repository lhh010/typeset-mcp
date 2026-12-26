"""Rebuild the redacted benchmark used to calibrate the page estimate.

The benchmark is real documents from local corpora, copied with two kinds of
content replaced:

  * text that identifies a person or a place: a Windows user name, a
    corresponding-author address, the author lists, and a university name that
    appears hundreds of times inside file paths;
  * every referenced image, by a plain picture of the same pixel size. Layout
    follows the dimensions, so each document keeps the page count it had before
    redaction, while the screenshots themselves never leave the machine they
    came from. All fourteen documents that had a recorded page count still
    matched it exactly after this substitution.

The corpus and the result stay outside the repository: they are real work, and
1.4 MB of fixtures would slow every test run without adding coverage that the
block-shape test in tests/test_page_estimate_bias.py does not already give.

Usage:

    python tools/benchmark.py --corpus PATH/field-test --out PATH/benchmark

The documents come from more than one corpus: the sixteen the page estimate was
calibrated on, seven sets of course notes, and eight that a later round found
by kind (a lab report with screenshots, a list-only syllabus, a humanities
paper, an essay). --corpus may be given several times, once per named corpus,
and each document says which one it is read from:

    python tools/benchmark.py \
        --corpus field-test=PATH/field-test \
        --corpus courses=PATH/to/courses \
        --out PATH/benchmark --redactions PATH/redactions.json

A corpus given as a bare path is named "field-test", so the original invocation
still works.

Then measure with typeset_mcp.measure.measure_document on each doc.md and
compare with the page count of the built PDF. The values this produced for the
classic style, before and after calibration, are in the commit that changed
LINE_PITCH and PAR_GAP to 1.556 and 1.0: sixteen pages long between them before,
two pages after, with no document more than two pages out.
"""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.parse import unquote

from PIL import Image, ImageDraw

NL = chr(10)

# (name, corpus, path under it). The first sixteen name the corpus the page
# estimate was calibrated on; the rest come from course folders, by kind.
DOCS = [
    ("command-index", "field-test", "font-samples/materials/PROCESS_COMMAND_INDEX.md"),
    ("oop-book-ch1", "field-test", "round7/oop-book/chapter1.md"),
    ("long-capture", "field-test", "round13-newfeatures/B-longimage/split.md"),
    ("acl-academic", "field-test", "codex/paper/acl-academic.md"),
    ("acl-single", "field-test", "codex/paper/acl-paper.md"),
    ("paper-one", "field-test", "round4/paper1/paper.md"),
    ("exam", "field-test", "round6/exam/exam.md"),
    ("cheatsheet", "field-test", "round6/cheatsheet/sheet.md"),
    ("slides", "field-test", "round7/oop-slides/slides.md"),
    ("bomb-report", "field-test", "round8/bomb-report/bomb.md"),
    ("image-sample", "field-test", "codex/page-estimates/case-04/sample.md"),
    ("annual-report", "field-test", "report/annual-report.md"),
    ("homework", "field-test", "round5/homework5.md"),
    ("review-guide", "field-test", "round6/guide/review.md"),
    ("experiment-report", "field-test", "round2/lab/experiment-report-final.md"),
    ("process-record", "field-test", "font-samples/materials/PROCESS_RECORD.md"),
    # Seven sets of course notes: operating systems, algorithms, Kubernetes.
    ("os-cheatsheet", "courses", "操作系统/考前复习手册.md"),
    ("os-exercise", "courses", "操作系统/练习卷详解.md"),
    ("os-notes", "courses", "操作系统/操作系统期末复习重点.md"),
    ("algo-guide", "courses", "算法设计与分析/期末复习指南.md"),
    ("algo-contest", "courses", "算法设计与分析/算法竞赛纸质资料.md"),
    ("k8s-cheatsheet", "courses", "云计算与虚拟化技术/Docker与K8s上机考试速查.md"),
    ("k8s-talk", "courses", "云计算与虚拟化技术/汇报讲稿.md"),
    # Eight found by kind: a lab report with screenshots, a list-only syllabus,
    # two mock papers, a long review dense with math, a humanities paper, an
    # essay, and art-history notes.
    ("hci-lab-report", "courses", "人机交互/forStudent-Lab1/Lab1-Report.md"),
    ("oop-review", "courses", "OOP面向对象的程序设计/期末复习.md"),
    ("oop-mock", "courses", "OOP面向对象的程序设计/期末考试-模拟.md"),
    ("ai-final", "courses", "人工智能/期末准备/final_preparation.md"),
    ("ai-mock-7", "courses", "人工智能/期末准备/模拟考题7.md"),
    ("ir-paper-16", "courses", "人工智能时代的国际关系/doc-人工智能时代的国际关系/论文修改版16.md"),
    ("ethics-essay", "courses", "思修/期末论文.md"),
    ("art-prep", "courses", "中西美术/期末准备.md"),
]

# The strings to replace and the strings that must not survive live in a file
# outside the repository, passed with --redactions. They identify real people and
# places, so they cannot be written here: this file is published, and a list of
# the very strings to remove would defeat the removal. The file is a JSON object
# with "replace": [[find, replacement], ...] and "probes": [string, ...].

# The author value may continue on indented lines. Match only that block, so the
# key after it keeps its own line: eating the newline merges the two keys and the
# frontmatter stops being valid YAML.
AUTHOR_LINE = re.compile(r"(?m)^author:[^\n]*(?:\n[ \t]+[^\n]*)*")
IMG = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SHEET = re.compile(r"(?m)^\s*stylesheet:\s*(\S+)\s*$")

def build(corpora: dict, out: Path, replace) -> list[dict]:
    """Copy each document from its corpus; corpora maps a name to its root.

    A document whose corpus is not among the names given on the command line is
    reported and skipped, so one corpus can be rebuilt without the others
    rather than failing the whole run.
    """
    destination = out.resolve()
    for corpus in corpora.values():
        if corpus.resolve().is_relative_to(destination):
            raise ValueError("benchmark output would replace a source corpus")
    for _, corpus, rel in DOCS:
        if corpus in corpora and (corpora[corpus] / rel).resolve().is_relative_to(destination):
            raise ValueError("benchmark output would replace a source document")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    manifest = []
    for name, corpus, rel in DOCS:
        if corpus not in corpora:
            print("  %-18s skipped: corpus %r not given" % (name, corpus))
            continue
        src = corpora[corpus] / rel
        work = out / name
        work.mkdir()
        text = src.read_text(encoding="utf-8")
        counts = {}
        # Rule values can be the very identifiers we are removing. Only
        # emit their positions in the private rules file, even for failures.
        for index, (pattern, replacement) in enumerate(replace, 1):
            n = text.count(pattern)
            if n:
                counts[f"rule-{index}"] = n
                text = text.replace(pattern, replacement)
        if AUTHOR_LINE.search(text):
            counts["author list"] = len(AUTHOR_LINE.findall(text))
            text = AUTHOR_LINE.sub("author: Author", text)

        images = 0
        for target in sorted(set(IMG.findall(text))):
            if re.match(r"https?://", target):
                continue
            asset = (src.parent / unquote(target.split("#")[0])).resolve()
            if not asset.is_file():
                continue
            try:
                with Image.open(asset) as im:
                    size = im.size
                    mode = "RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB"
            except Exception:
                continue
            fill = (236, 238, 240) if mode == "RGB" else (236, 238, 240, 255)
            canvas = Image.new(mode, size, fill)
            draw = ImageDraw.Draw(canvas)
            draw.rectangle((0, 0, size[0] - 1, size[1] - 1), outline=(180, 184, 188),
                           width=max(1, size[0] // 400))
            canvas.save(work / asset.name, format="PNG", optimize=True)
            images += 1
            if target != asset.name:
                text = text.replace(target, asset.name)

        for sheet in SHEET.findall(text):
            asset = src.parent / sheet.strip(chr(34) + chr(39))
            if asset.is_file():
                shutil.copy2(asset, work / asset.name)
                counts["stylesheet"] = counts.get("stylesheet", 0) + 1

        md = work / "doc.md"
        md.write_text(text, encoding="utf-8")
        manifest.append({
            "name": name,
            "corpus": corpus,
            "source": rel,
            "bytes": len(text.encode("utf-8")),
            "images": images,
            "redactions": counts,
            "sha256": hashlib.sha256(md.read_bytes()).hexdigest(),
        })
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def scan(out: Path, manifest: list[dict], probes) -> int:
    """Count documents still carrying a probe; must be zero."""
    dirty = 0
    for entry in manifest:
        text = (out / entry["name"] / "doc.md").read_text(encoding="utf-8")
        hits = [index for index, probe in enumerate(probes, 1) if probe in text]
        if hits:
            dirty += 1
            print("  %s still matches probe numbers %s" % (entry["name"], hits))
    return dirty


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, action="append", type=Path,
                        metavar="[NAME=]PATH",
                        help="root folder of a corpus, named to match the list;"
                             " may be given more than once (default name: field-test)")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--redactions", required=True, type=Path,
                        help="JSON with the strings to replace and to scan for")
    args = parser.parse_args()
    rules = json.loads(args.redactions.read_text(encoding="utf-8"))
    corpora = {}
    for given in args.corpus:
        # "--corpus courses=PATH" names the corpus; a bare path is "field-test".
        name, sep, rest = str(given).partition("=")
        if sep and rest:
            corpora[name] = Path(rest)
        else:
            corpora.setdefault("field-test", Path(given))
    manifest = build(corpora, args.out, [tuple(pair) for pair in rules["replace"]])
    for entry in manifest:
        print("%-18s %6d bytes  %2d images  %s" % (
            entry["name"], entry["bytes"], entry["images"], entry["redactions"] or "nothing to redact"))
    dirty = scan(args.out, manifest, rules["probes"])
    size = sum(f.stat().st_size for f in args.out.rglob("*") if f.is_file())
    print()
    print("documents still carrying a probe: %d" % dirty)
    print("benchmark size: %.1f MB" % (size / 1e6))
    return 1 if dirty else 0


if __name__ == "__main__":
    raise SystemExit(main())
