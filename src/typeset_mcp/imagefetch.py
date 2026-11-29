"""Localize remote image references: download once, rewrite to local paths.

Security: every fetch goes through the netguard egress sandbox (SSRF
protection). URLs resolving into guarded ranges (loopback, private,
link-local incl. cloud metadata) are dropped from the document with a
manifest entry instead of fetched; plain network failures keep the remote
reference so Typst can retry at compile time. Downloads land in
.typeset-assets/<sha16>.<ext> next to the document and are reused on
later builds, so each URL is fetched at most once per directory.
"""

from __future__ import annotations

import hashlib
import re
import urllib.request
from pathlib import Path

from .imageinfo import SUPPORTED_FORMATS
from .netguard import BlockedAddressError, assert_url_allowed, build_opener

REMOTE_IMAGE_RE = re.compile(
    r"(!\[([^\]]*)\]\()\s*(https?://[^)\s]+)((?:\s[^)]*)?\))"
)
TIMEOUT_SECONDS = 30
MAX_BYTES = 20 * 1024 * 1024
MAX_REMOTE_IMAGES = 50
USER_AGENT = "typeset-mcp (markdown to PDF typesetting)"

_opener: urllib.request.OpenerDirector | None = None
_allow_private = False


def configure_fetch(allow_private: bool) -> None:
    """Set the egress policy; guarded ranges stay blocked by default."""
    global _allow_private, _opener
    _allow_private = bool(allow_private)
    _opener = build_opener(_allow_private)


def _extension(url: str, data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    head = data[:600].lstrip(b"\xef\xbb\xbf \t\r\n")
    lower_head = head.lower()
    looks_html = lower_head.startswith(b"<!doctype html") or b"<html" in lower_head[:400]
    if looks_html:
        return None  # HTML never masquerades as an image, whatever the URL says
    svg_like = (
        head.startswith(b"<?xml")
        or head.startswith(b"<svg")
        or head.startswith(b"<!DOCTYPE svg")
    )
    if svg_like and b"<svg" in data[:2048]:
        return ".svg"
    suffix = Path(url.split("?")[0]).suffix.lower().lstrip(".")
    if suffix in SUPPORTED_FORMATS:
        return "." + suffix
    return None


def _fetch(url: str) -> bytes:
    if not _allow_private:
        assert_url_allowed(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = _opener or build_opener(_allow_private)
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"image larger than {MAX_BYTES} bytes")
    if not data:
        raise ValueError("empty response")
    return data


def _cached(assets_dir: Path, digest: str) -> Path | None:
    for candidate in assets_dir.glob(digest + ".*"):
        if candidate.suffix.lower().lstrip(".") in SUPPORTED_FORMATS:
            return candidate
    return None


def localize_images(markdown: str, base_dir: Path) -> tuple[str, list[dict]]:
    """Download remote images and rewrite references to local paths."""
    assets_dir = base_dir / ".typeset-assets"
    manifest: list[dict] = []
    seen = 0

    def replace(match: re.Match) -> str:
        nonlocal seen
        prefix, alt, url, suffix = (
            match.group(1),
            match.group(2),
            match.group(3),
            match.group(4),
        )
        seen += 1
        if seen > MAX_REMOTE_IMAGES:
            manifest.append(
                {
                    "url": url,
                    "file": None,
                    "error": f"skipped: more than {MAX_REMOTE_IMAGES} remote images",
                }
            )
            return match.group(0)
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        cached = _cached(assets_dir, digest)
        if cached is not None:
            manifest.append({"url": url, "file": cached.name, "cached": True})
            return f"{prefix}.typeset-assets/{cached.name}{suffix}"
        try:
            data = _fetch(url)
        except BlockedAddressError as error:
            manifest.append(
                {
                    "url": url,
                    "file": None,
                    "error": f"blocked: {error}",
                    "dropped": True,
                }
            )
            # Drop the reference so the compiler never fetches it either.
            return f"*{alt}*" if alt else ""
        except Exception as error:  # network, TLS, size: keep the remote ref
            manifest.append(
                {
                    "url": url,
                    "file": None,
                    "error": f"{type(error).__name__}: {error}"[:160],
                }
            )
            return match.group(0)
        extension = _extension(url, data)
        if extension is None:
            manifest.append(
                {
                    "url": url,
                    "file": None,
                    "error": "unsupported image content",
                }
            )
            return match.group(0)
        assets_dir.mkdir(exist_ok=True)
        name = digest + extension
        (assets_dir / name).write_bytes(data)
        manifest.append({"url": url, "file": name, "bytes": len(data)})
        return f"{prefix}.typeset-assets/{name}{suffix}"

    rewritten = REMOTE_IMAGE_RE.sub(replace, markdown)
    return rewritten, manifest
