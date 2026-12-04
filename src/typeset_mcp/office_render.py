"""Render editable Office sources using their native Windows desktop applications."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .errors import TypesetError
from .office import open_office
from .render import MAX_PAGES
from .workspace import resolve

_WORKER = Path(__file__).parent / "data" / "render_office.ps1"


def _is_low_integrity() -> bool:
    """Detect whether this process runs at Low Mandatory Integrity (sandboxed).

    Office COM automation cannot create lock files or temp files from
    Low Integrity processes; PowerPoint fails with 0x80070570 and Word
    reports it cannot create work files.
    """
    try:
        import ctypes

        token = ctypes.wintypes.HANDLE()
        if not ctypes.windll.advapi32.OpenProcessToken(
            ctypes.windll.kernel32.GetCurrentProcess(),
            0x0008,  # TOKEN_QUERY
            ctypes.byref(token),
        ):
            return False
        try:
            return_length = ctypes.wintypes.DWORD()
            # GetTokenInformation with TokenIntegrityLevel (class 25)
            ctypes.windll.advapi32.GetTokenInformation(
                token, 25, None, 0, ctypes.byref(return_length)
            )
            buffer = ctypes.create_string_buffer(return_length.value or 0)
            if ctypes.windll.advapi32.GetTokenInformation(
                token, 25, buffer, return_length.value, ctypes.byref(return_length)
            ):
                # The integrity level is the last SID sub-authority
                data = buffer.raw[: return_length.value]
                # TOKEN_MANDATORY_LABEL struct: SID pointer + DWORD count
                sid_offset = ctypes.sizeof(ctypes.c_void_p)
                count = int.from_bytes(
                    data[sid_offset : sid_offset + 4], "little"
                )
                if count >= 3:
                    # SubAuthority[count-1] is the integrity level
                    offset = sid_offset + 4 + (count - 1) * 4
                    level = int.from_bytes(data[offset : offset + 4], "little")
                    return level < 0x2000  # < SECURITY_MANDATORY_MEDIUM_RID
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(token)
    except Exception:
        return False


def render_office(path: Path, pages: list[int] | None, dpi: int) -> dict:
    if not path.is_file():
        raise TypesetError("FILE_NOT_FOUND", f"{path} does not exist")
    if not 24 <= dpi <= 400:
        raise TypesetError("INVALID_DPI", "dpi must be between 24 and 400")
    with open_office(path):
        pass  # Reject mismatched and macro-enabled package types before starting Office.
    if os.name != "nt":
        raise TypesetError("OFFICE_RENDERER_UNAVAILABLE", "Native previews require Windows desktop Word or PowerPoint.")
    if _is_low_integrity():
        raise TypesetError(
            "OFFICE_SANDBOX_BLOCKED",
            "Office COM cannot run from a Low Integrity sandbox process. "
            "Run the MCP server outside the sandbox, or convert to PDF first.",
        )

    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    output_dir = resolve(str(path.with_name(path.name + ".pages")))
    # Keep each preview batch distinct. Concurrent calls and different DPIs may coexist.
    try:
        output_dir.mkdir(exist_ok=True)
        batch = Path(tempfile.mkdtemp(dir=output_dir, prefix="preview-"))
    except OSError as exc:
        raise TypesetError("OFFICE_RENDER_FAILED", f"Cannot create preview directory: {exc}") from exc
    requested = sorted(set(pages or []))
    try:
        config = dict(source=str(path.resolve()), directory=str(batch.resolve()),
                      pages=requested, dpi=dpi, limit=MAX_PAGES)
        try:
            process = subprocess.run(
                [str(shell), "-NoProfile", "-NonInteractive", "-STA",
                 "-ExecutionPolicy", "Bypass", "-File", str(_WORKER)],
                input=json.dumps(config), capture_output=True, encoding="utf-8", errors="replace",
                timeout=120, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as exc:
            raise TypesetError("OFFICE_RENDER_TIMEOUT", "Desktop Office did not finish within 120 seconds.") from exc
        except OSError as exc:
            raise TypesetError("OFFICE_RENDERER_UNAVAILABLE", f"Cannot start Windows PowerShell: {exc}") from exc
        if process.returncode:
            # PowerShell may emit localized errors in the system codepage (GBK on zh-CN).
            # Try UTF-8 first, then fall back to the ANSI codepage for readable messages.
            stderr_text = process.stderr.strip()
            if stderr_text and any(ord(c) > 0xFFFD for c in stderr_text):
                try:
                    stderr_text = stderr_text.encode("utf-8", "replace").decode("gbk", "replace")
                except (UnicodeDecodeError, LookupError):
                    pass
            raise TypesetError("OFFICE_RENDER_FAILED", stderr_text[:600] or "Office worker failed.")
        result = json.loads(process.stdout)
        if "error" in result:
            raise TypesetError(result["error"], result["message"])
        total = result["totalPages"]
        requested = requested or list(range(1, total + 1))
        entries = []
        for number in requested[:MAX_PAGES]:
            target = batch / f"page-{number}.png"
            with Image.open(target) as image:
                entries.append(dict(page=number, file=str(target), width=image.width,
                                    height=image.height, bytes=target.stat().st_size))
        return dict(source=str(path), format=path.suffix.lower()[1:], totalPages=total, dpi=dpi,
                    pages=entries, requested=len(requested), omitted=len(requested) - len(entries),
                    unrenderedPages=requested[MAX_PAGES:])
    except (OSError, KeyError, ValueError) as exc:
        shutil.rmtree(batch, ignore_errors=True)
        raise TypesetError("OFFICE_RENDER_FAILED", f"Invalid native preview: {exc}") from exc
    except TypesetError:
        shutil.rmtree(batch, ignore_errors=True)
        raise
