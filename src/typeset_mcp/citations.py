"""Citations and bibliographies.

Markdown syntax (Pandoc-compatible):

    citekey in square brackets [@knuth1984], or several [@a; @b]

    ::: bibliography refs.bib
    :::

Either form compiles to Typst #bibliography, so citations render as
clickable numbers (or author-year) and the list is generated in one place.
"""

from __future__ import annotations

import re
from pathlib import Path

# md2typst may escape @ and brackets; accept both raw and escaped forms.
_AT = r"(?:@|\\@)"
_KEY = r"[A-Za-z0-9_.:+/-]+"
CITE_RE = re.compile(
    r"\[\s*(?:\\?\[)?\s*" + _AT + _KEY + r"\s*(?:;\s*" + _AT + _KEY + r"\s*)*\]"
)
BIB_BLOCK_RE = re.compile(r"(?m)^:::+\s*bibliography\s+(\S+)\s*(?:::+)?\s*$")
# The styles Typst 0.15 has built in, each compiled here to confirm the name.
# A name Typst does not know fails the whole document with "unknown style", so
# nothing belongs on this list that has not been built. "numeric", "author-date"
# and "chicago" were listed before and are not names Typst accepts.
BIB_STYLES = (
    "gb-7714-2015-numeric",
    "gb-7714-2015-author-date",
    "ieee",
    "apa",
    "american-psychological-association",
    "modern-language-association",
    "chicago-author-date",
    "chicago-notes",
    "american-medical-association",
    "american-chemical-society",
    "elsevier-harvard",
)

BIB_PLACEHOLDER = "TYPESETMCPBIBPLACEHOLDER"


def has_citations(markdown: str) -> bool:
    """True when the document contains a citation or a bibliography block."""
    if CITE_RE.search(markdown):
        return True
    return bool(BIB_BLOCK_RE.search(markdown))


def bib_style(lang: str, style) -> str:
    """Pick a sensible default; an explicit setting always wins."""
    if style in BIB_STYLES:
        return style
    return "gb-7714-2015-numeric" if lang == "zh" else "ieee"


def resolve_bibliography(markdown: str, base_dir: Path):
    """Replace the ::: bibliography block with a placeholder.

    Returns (markdown, bib_path). bib_path is None when the block names a
    file that does not exist, which validation reports separately.
    """
    match = BIB_BLOCK_RE.search(markdown)
    if not match:
        return markdown, None
    raw = match.group(1).strip().strip("\"'")
    candidate = Path(raw.replace("\\", "/"))
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    if not candidate.is_file() and candidate.with_suffix(".bib").is_file():
        candidate = candidate.with_suffix(".bib")
    exists = candidate.is_file()
    # Typst rejects absolute paths inside #bibliography (a drive letter is
    # an invalid path component for it), so hand it a root-relative path.
    if exists:
        try:
            candidate = candidate.resolve().relative_to(base_dir.resolve())
        except ValueError:
            pass  # outside the root: leave as is and let validation report it
    # A marker with no special characters: "@" would be escaped by md2typst
    # and the placeholder could then never be found again after conversion.
    placeholder = BIB_PLACEHOLDER
    markdown = markdown[: match.start()] + placeholder + markdown[match.end() :]
    # `exists` was checked before the path became root-relative; a relative
    # path cannot be tested with is_file() from the process working directory.
    return markdown, (candidate if exists else None)


# Post-conversion forms: md2typst escapes "[@key]" to "\[\@key\]".
_BS = chr(92)
_ESC = re.escape(_BS)
# A single key inside an escaped bracket group.
_KEY_GROUP = r"((?:\s*" + _ESC + r"?@" + _KEY + r"\s*;?\s*)+)"
CITE_ESCAPED_RE = re.compile(
    r"" + _ESC + r"\[\s*" + _KEY_GROUP + r"\s*" + _ESC + r"\]"
)
CITE_PLAIN_RE = re.compile(r"\[\s*" + _KEY_GROUP + r"\s*\]")
# "[见 @x, 第 3 页]" carries a prefix and/or locator around the key.
CITE_LOCATOR_RE = re.compile(
    r"" + _ESC + r"\[\s*([^@\]\[]*?)\s*" + _ESC + r"?@(" + _KEY + r")\s*(?:,\s*([^@\]\[]*?))?\s*" + _ESC + r"\]"
)


def _keys(group: str) -> list[str]:
    return re.findall(r"@(" + _KEY + r")", group)


def _cite_call(keys, prefix="", suffix="") -> str:
    """Build a Typst #cite call.

    Typst 0.15's cite takes exactly one label; neither arrays of labels nor
    prefix/suffix parameters are accepted. Several keys therefore become
    adjacent cites, and the words around Pandoc's "[见 @x, 第 3 页]" are
    emitted as plain text next to the cite.

    The locator words are not passed as Typst's supplement argument on
    purpose. Whether a supplement is printed depends on the bibliography
    style, and GB/T 7714, the default for Chinese documents, drops it: the
    page number would vanish without any error. As plain text it always shows.
    """
    if not keys:
        return ""  # an empty cite would fail to compile
    cites = ", ".join("#cite(<" + k + ">)" for k in keys)
    before = prefix.strip() + " " if prefix.strip() else ""
    after = ", " + suffix.strip() if suffix.strip() else ""
    return before + cites + after


def convert_citations(body: str) -> str:
    """Rewrite escaped Pandoc citations to Typst #cite calls.

    Runs after md2typst, which escapes brackets and @.
    """
    # Locator form first: the words around the key become plain text, because
    # Typst 0.15 accepts no prefix or suffix on a cite. "[见 @x, 第 3 页]"
    # therefore becomes the text "见 " before the cite and ", 第 3 页" after it.
    def _loc(m):
        return _cite_call([m.group(2)], m.group(1), m.group(3) or "")

    body = CITE_LOCATOR_RE.sub(_loc, body)

    # Multi-key form: "[@a; @b]" becomes two adjacent cites, #cite(<a>) and
    # #cite(<b>), because one cite takes one label. They read as [1], [2]
    # rather than a merged [1, 2].
    def _multi(m):
        return _cite_call(_keys(m.group(1)))

    body = CITE_ESCAPED_RE.sub(_multi, body)
    body = CITE_PLAIN_RE.sub(_multi, body)
    return body


def bibliography_block(bib_path, lang: str, style, title=None) -> str:
    """Typst source for the bibliography call placed at the placeholder."""
    if bib_path is None:
        return ""
    from .mdconvert import _escape

    heading = title if title is not None else ("参考文献" if lang == "zh" else "References")
    path_text = _escape(str(bib_path).replace(chr(92), "/"))
    return "\n".join(
        [
            "#bibliography(",
            f'  "{path_text}",',
            f"  title: [{heading}],",
            f'  style: "{bib_style(lang, style)}",',
            ")",
        ]
    )
