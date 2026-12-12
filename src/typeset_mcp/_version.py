"""Compare the server's startup snapshot to the same installation on disk."""

from __future__ import annotations

import hashlib
import tomllib
from importlib import metadata
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent


def _release() -> str:
    # Editable installs can have stale dist-info immediately after a git pull.
    project = PACKAGE.parent.parent / "pyproject.toml"
    if PACKAGE.parent.name == "src" and project.is_file():
        with project.open("rb") as stream:
            release = tomllib.load(stream)["project"]["version"]
        if not isinstance(release, str) or not release.strip():
            return "unknown"
        return release
    return metadata.version("typeset-mcp")


def _snapshot() -> tuple[str, str | None]:
    try:
        version = _release()
    except (OSError, ValueError, KeyError, TypeError, metadata.PackageNotFoundError):
        version = "unknown"
    digest = hashlib.sha256()
    try:
        # Include names, additions and deletions. Ignore timestamps and bytecode.
        files = sorted(PACKAGE.rglob("*.py"))
        if not files:
            return version, None
        for path in files:
            digest.update(path.relative_to(PACKAGE).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    except OSError:
        return version, None
    return version, digest.hexdigest()[:16]


LOADED_VERSION, LOADED_CODE = _snapshot()


def server_status() -> dict:
    """A failed or partial check must never turn a successful build into an error."""
    version, code = _snapshot()
    release_known = "unknown" not in (version, LOADED_VERSION)
    code_known = None not in (code, LOADED_CODE)
    stale = (release_known and version != LOADED_VERSION) or (code_known and code != LOADED_CODE)
    result = {
        "loadedVersion": LOADED_VERSION,
        "diskVersion": version,
        "loadedCode": LOADED_CODE,
        "diskCode": code,
        "stale": stale,
    }
    if stale:
        result["warning"] = "服务器运行的是旧代码，请重启 typeset-mcp。"
    elif not (release_known and code_known):
        result["stale"] = None
        result["warning"] = "无法完整核对 typeset-mcp 的磁盘版本，请检查安装目录。"
    return result
