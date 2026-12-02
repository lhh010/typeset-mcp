"""Cross-reference support: {#label} in headings and {{@ref}} inline.

md2typst escapes special chars during conversion, so this module
matches the POST-conversion escaped forms and rewrites them to Typst
label/reference syntax.
"""

from __future__ import annotations

import re


def convert_references(body: str) -> str:
    """Convert escaped cross-reference syntax to Typst labels/refs."""
    bs = chr(92)  # backslash character

    # heading labels: "= Title {BS#label}" -> "= Title <label>"
    # md2typst escapes # to BS# (backslash + #)
    escaped_label = re.compile(
        r"^(=+ .+?)\s*\{" + re.escape(bs + "#") + r"([a-zA-Z0-9_-]+)\}\s*$",
        re.MULTILINE,
    )
    body = escaped_label.sub(lambda m: m.group(1) + " <" + m.group(2) + ">", body)

    # un-escaped form (fallback)
    plain_label = re.compile(
        r"^(=+ .+?)\s*\{#([a-zA-Z0-9_-]+)\}\s*$",
        re.MULTILINE,
    )
    body = plain_label.sub(lambda m: m.group(1) + " <" + m.group(2) + ">", body)

    # inline references: "{{BS@ref}}" -> "#ref(<ref>)"
    # use function form to avoid CJK chars merging into the label name
    escaped_ref = re.compile(
        r"\{\{" + re.escape(bs + "@") + r"([a-zA-Z0-9_-]+)\}\}"
    )
    body = escaped_ref.sub(lambda m: "#ref(<" + m.group(1) + ">)", body)

    # un-escaped form (fallback)
    plain_ref = re.compile(r"\{\{@([a-zA-Z0-9_-]+)\}\}")
    body = plain_ref.sub(lambda m: "#ref(<" + m.group(1) + ">)", body)
    return body