"""Cross-reference support: {#label} in headings and {{@ref}} inline.

Markdown syntax (Pandoc-compatible):

    ## Introduction {#intro}

    As discussed in {{@intro}}, the method...

Converts to Typst:

    = Introduction <intro>
    As discussed in @intro, the method...

Typst automatically resolves labels and renders numbered references
(requires headingNumbering: true, which is the default).
"""

from __future__ import annotations

import re

HEADING_LABEL_RE = re.compile(r"^(=+ .+?)\s*\{#([a-zA-Z0-9_-]+)\}\s*$", re.MULTILINE)
INLINE_REF_RE = re.compile(r"\{\{@([a-zA-Z0-9_-]+)\}\}")


def convert_references(body: str) -> str:
    """Convert Markdown cross-reference syntax to Typst labels/refs."""
    body = HEADING_LABEL_RE.sub(lambda m: f"{m.group(1)} <{m.group(2)}>", body)
    body = INLINE_REF_RE.sub(r"@\1", body)
    return body
