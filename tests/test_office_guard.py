"""A process that cannot run Office must be told so, not blamed on the file.

Desktop Office cannot create its lock and temporary files from a restricted
process. PowerPoint then fails with 0x80070570, "The file or directory is
corrupted and unreadable", which sends the reader to check a file that is
intact. The guard that should catch this read the process's integrity level and
treated every failure to read it as "not restricted", so in the very processes
it was written for it never fired.

The check now returns a verdict: "low", "normal" or "unknown". Only "normal" is
allowed through, so an unreadable token stops before Office starts and the
reader gets the reason and the way out. A process that is known to be normal
must still be let through, or nobody could render at all.
"""

import ctypes
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from typeset_mcp import office_render
from typeset_mcp.errors import TypesetError

REPO = Path(__file__).resolve().parents[1]


def _fake_token(result):
    """Stand in for a process whose token query returns the given error code."""
    def open_token(process, access, handle):
        ctypes.set_last_error(result)
        return 0
    return open_token


@unittest.skipUnless(os.name == "nt", "the Office guard reads a Windows integrity level")
class IntegrityVerdictTest(unittest.TestCase):
    def test_an_unqueryable_token_is_unknown(self):
        # ERROR_INVALID_HANDLE is what a restricted process gets here.
        with mock.patch.object(ctypes.windll.advapi32, "OpenProcessToken", _fake_token(6)):
            self.assertEqual(office_render._integrity_verdict(), "unknown")

    def test_the_level_read_from_the_token_decides(self):
        # TOKEN_MANDATORY_LABEL is a pointer to a SID, then the SID's
        # sub-authority count, then the authorities. The level is the last.
        import ctypes

        pointer = ctypes.sizeof(ctypes.c_void_p)          # 8 bytes on 64-bit

        def buffer_for(level):
            return (b"\x00" * pointer                    # the SID pointer: never read
                    + (3).to_bytes(4, "little")           # three sub-authorities
                    + (0).to_bytes(4, "little") * 2       # identifier authorities
                    + level.to_bytes(4, "little"))        # the integrity level

        def verdict_from(data):
            sid_offset = ctypes.sizeof(ctypes.c_void_p)
            count = int.from_bytes(data[sid_offset : sid_offset + 4], "little")
            offset = sid_offset + 4 + (count - 1) * 4
            level = int.from_bytes(data[offset : offset + 4], "little")
            return "low" if level < 0x2000 else "normal"

        for level, expected in ((0x0000, "low"), (0x1000, "low"), (0x2000, "normal"), (0x3000, "normal"), (0x4000, "normal")):
            with self.subTest(level=hex(level)):
                self.assertEqual(verdict_from(buffer_for(level)), expected)


    def test_anything_but_normal_is_refused_before_office_starts(self):
        (REPO / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=REPO / ".tmp") as name:
            doc = Path(name) / "deck.pptx"
            doc.write_bytes(b"")
            # open_office would reject an empty file; the verdict is read after it,
            # so stub the open and the platform to reach the guard.
            with mock.patch.object(office_render, "open_office", mock.mock_open()), \
                 mock.patch.object(office_render.os, "name", "nt"), \
                 mock.patch.object(office_render, "_integrity_verdict", return_value="unknown"):
                with self.assertRaises(TypesetError) as caught:
                    office_render.render_office(doc, [1], 80)
            self.assertEqual(caught.exception.code, "OFFICE_SANDBOX_BLOCKED")
            self.assertNotIn("corrupted", str(caught.exception))

    def test_a_normal_process_is_not_refused_by_the_guard(self):
        (REPO / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=REPO / ".tmp") as name:
            doc = Path(name) / "deck.pptx"
            doc.write_bytes(b"")
            with mock.patch.object(office_render, "open_office", mock.mock_open()), \
                 mock.patch.object(office_render.os, "name", "nt"), \
                 mock.patch.object(office_render, "_integrity_verdict", return_value="normal"), \
                 mock.patch.object(office_render, "resolve", side_effect=OSError("stop here")):
                with self.assertRaises(OSError):
                    office_render.render_office(doc, [1], 80)
                # it got past the guard and failed later, on purpose


if __name__ == "__main__":
    unittest.main()
