"""publish_document: explicit draft-to-final copy with fingerprints."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from .errors import TypesetError


def _fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def publish(
    source: Path,
    output: Path,
    *,
    replace: bool = False,
    expected_fingerprint: str | None = None,
    remove_source: bool = False,
) -> dict:
    """Copy a built draft to its final name; one final file, no residue."""
    if not source.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{source} does not exist")
    fingerprint = _fingerprint(source)
    if expected_fingerprint is not None and expected_fingerprint != fingerprint:
        raise TypesetError(
            "FINGERPRINT_MISMATCH",
            f"source changed since it was read: expected {expected_fingerprint}, found {fingerprint}",
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        identical = output.is_file() and _fingerprint(output) == fingerprint
        if not identical and not replace:
            raise TypesetError(
                "PUBLISH_TARGET_EXISTS",
                f"{output} already exists with different content",
                details={"hint": "Pass replace=true to overwrite it."},
            )
    temporary = output.with_name(output.name + ".publishing")
    shutil.copyfile(source, temporary)
    os.replace(temporary, output)
    removed: list[str] = []
    if remove_source:
        for extra in (source, source.with_name(source.stem + ".typ")):
            if extra.is_file():
                extra.unlink()
                removed.append(str(extra))
    return {
        "published": str(output),
        "bytes": output.stat().st_size,
        "fingerprint": fingerprint,
        "removedDrafts": removed,
    }
