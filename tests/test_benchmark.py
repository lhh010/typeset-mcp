"""The local benchmark should not expose redaction strings or replace its input."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

# CI runs tests/_suite.py, so sys.path[0] is tests/ rather than the repository
# root. The benchmark tool is not installed as a package; load it from the
# checkout just as the command-line invocation does.
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools import benchmark


@patch.object(benchmark, "DOCS", [("sample", "demo", "docs/input.md")])
class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1] / ".tmp"
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "input" / "docs" / "input.md"
        self.source.parent.mkdir(parents=True)
        self.corpora = {"demo": self.root / "input"}

    def test_rules_and_failed_probes_are_identified_by_number_only(self):
        self.source.write_text("private-id private-id test-probe", encoding="utf-8")
        out = self.root / "out"
        log = io.StringIO()
        with redirect_stdout(log):
            manifest = benchmark.build(self.corpora, out, [("unused", ""), ("private-id", "user")])
            dirty = benchmark.scan(out, manifest, ["unused", "test-probe"])
        self.assertEqual(manifest[0]["redactions"], {"rule-2": 2})
        self.assertEqual(dirty, 1)
        self.assertIn("[2]", log.getvalue())
        diagnostics = log.getvalue() + (out / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn("private-id", diagnostics)
        self.assertNotIn("test-probe", diagnostics)

    def test_reject_output_that_would_remove_input(self):
        self.source.write_text("preserve", encoding="utf-8")
        with patch.object(benchmark.shutil, "rmtree") as remove:
            for out in (self.root, self.corpora["demo"], self.source.parent):
                with self.subTest(out=out), self.assertRaises(ValueError):
                    benchmark.build(self.corpora, out, [])
            remove.assert_not_called()
