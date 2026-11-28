"""Localize remote image references: download once, rewrite to local paths.

Downloads land in .typeset-assets/<sha16>.<ext> next to the document so the
build is reproducible offline afterwards. Failed downloads keep the remote
reference: Typst fetches URLs itself at compile time as a fallback.
"""

from __future__ import annotations

import hashlib
import re
import urllib.request
from pathlib import Path

from .imageinfo import SUPPORTED_FORMATS

REMOTE_IMAGE_RE = re.compile(
    r"(!\[[^\]]*\]\()\s*(https?://[^)\s]+)((?:\s[^)]*)?\))"
)
TIMEOUT_SECONDS = 30
MAX_BYTES = 20 * 1024 * 1024
USER_AGENT = "typeset-mcp (markdown to PDF typesetting)"


def _extension(url: str, data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    head = data[:600].lstrip()
    if head.startswith(b"<?xml") or head.startswith(b"<svg") or head.startswith(b"<!DOCTYPE"):
        if b"<svg" in data[:2048]:
            return ".svg"
    suffix = Path(url.split("?")[0]).suffix.lower().lstrip(".")
    if suffix in SUPPORTED_FORMATS:
        return "." + suffix
    return None


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"image larger than {MAX_BYTES} bytes")
    if not data:
        raise ValueError("empty response")
    return data


def localize_images(markdown: str, base_dir: Path) -> tuple[str, list[dict]]:
    """Download remote images and rewrite references to local paths."""
    assets_dir = base_dir / ".typeset-assets"
    manifest: list[dict] = []

    def replace(match: re.Match) -> str:
        prefix, url, suffix = match.group(1), match.group(2), match.group(3)
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        try:
            data = _fetch(url)
        except Exception as error:  # network, TLS, size: keep the remote ref
            manifest.append(
                {"url": url, "file": None, "error": f"{type(error).__name__}: {error}"[:160]}
            )
            return match.group(0)
        extension = _extension(url, data)
        if extension is None:
            manifest.append(
                {"url": url, "file": None, "error": "unsupported image content"}
            )
            return match.group(0)
        assets_dir.mkdir(exist_ok=True)
        name = digest + extension
        (assets_dir / name).write_bytes(data)
        manifest.append({"url": url, "file": name, "bytes": len(data)})
        return f"{prefix}.typeset-assets/{name}{suffix}"

    rewritten = REMOTE_IMAGE_RE.sub(replace, markdown)
    return rewritten, manifest
