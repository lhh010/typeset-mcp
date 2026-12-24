"""Rebuild the redacted benchmark used to calibrate the page estimate.

The benchmark is sixteen real documents from a local corpus, copied with two
kinds of content replaced:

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

DOCS = [
    ("command-index", "font-samples/materials/PROCESS_COMMAND_INDEX.md"),
    ("oop-book-ch1", "round7/oop-book/chapter1.md"),
    ("long-capture", "round13-newfeatures/B-longimage/split.md"),
    ("acl-academic", "codex/paper/acl-academic.md"),
    ("acl-single", "codex/paper/acl-paper.md"),
    ("paper-one", "round4/paper1/paper.md"),
    ("exam", "round6/exam/exam.md"),
    ("cheatsheet", "round6/cheatsheet/sheet.md"),
    ("slides", "round7/oop-slides/slides.md"),
    ("bomb-report", "round8/bomb-report/bomb.md"),
    ("image-sample", "codex/page-estimates/case-04/sample.md"),
    ("annual-report", "report/annual-report.md"),
    ("homework", "round5/homework5.md"),
    ("review-guide", "round6/guide/review.md"),
    ("experiment-report", "round2/lab/experiment-report-final.md"),
    ("process-record", "font-samples/materials/PROCESS_RECORD.md"),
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

def build(corpus: Path, out: Path, replace) -> list[dict]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    manifest = []
    for name, rel in DOCS:
        src = corpus / rel
        work = out / name
        work.mkdir()
        text = src.read_text(encoding="utf-8")
        counts = {}
        for pattern, replacement in replace:
            n = text.count(pattern)
            if n:
                counts[pattern[:24]] = n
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
        hits = [probe for probe in probes if probe in text]
        if hits:
            dirty += 1
            print("  %s still contains %s" % (entry["name"], hits))
    return dirty


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--redactions", required=True, type=Path,
                        help="JSON with the strings to replace and to scan for")
    args = parser.parse_args()
    rules = json.loads(args.redactions.read_text(encoding="utf-8"))
    manifest = build(args.corpus, args.out, [tuple(pair) for pair in rules["replace"]])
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
