"""Console entry point for the typeset MCP server."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import __version__
from .workspace import configure


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="typeset-mcp",
        description="MCP server that typesets Markdown documents to PDF (Typst engine).",
    )
    root.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="stdio is the default local transport; http serves Streamable HTTP on 127.0.0.1.",
    )
    root.add_argument("--host", default="127.0.0.1", help="HTTP bind address; keep the loopback default.")
    root.add_argument("--port", type=int, default=8766, help="HTTP port.")
    root.add_argument(
        "--root",
        action="append",
        default=[],
        metavar="PATH",
        help="Workspace root for relative paths. Repeatable.",
    )
    root.add_argument(
        "--restrict-paths",
        action="store_true",
        help="Reject paths outside the workspace roots. Always enabled for HTTP.",
    )
    root.add_argument(
        "--cache-dir",
        metavar="PATH",
        default=None,
        help="Typst package cache (default: <first root>/.typeset-cache).",
    )
    root.add_argument(
        "--allow-private-images",
        action="store_true",
        help="Let image localization fetch private/link-local addresses (trusted intranet). Blocked by default.",
    )
    root.add_argument("--version", action="version", version=f"typeset-mcp {__version__}")
    return root


def main(argv: list[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    roots = tuple(
        Path(value).expanduser()
        for value in (
            arguments.root
            or [os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()]
        )
    )
    configure(roots, restrict=arguments.restrict_paths or arguments.transport == "http")

    from .engine import set_cache_dir

    cache = (
        Path(arguments.cache_dir).expanduser()
        if arguments.cache_dir
        else roots[0] / ".typeset-cache"
    )
    set_cache_dir(cache)

    from .imagefetch import configure_fetch

    configure_fetch(arguments.allow_private_images)

    from .server import mcp

    if arguments.transport == "http":
        mcp.run(transport="streamable-http", host=arguments.host, port=arguments.port)
    else:
        mcp.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
