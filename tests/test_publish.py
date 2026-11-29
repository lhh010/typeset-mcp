import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from typeset_mcp.errors import TypesetError
from typeset_mcp.publish import publish

REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)


class PublishTest(unittest.TestCase):
    def test_conflicting_target_without_replace_raises(self):
        with scratch() as tmp:
            source = tmp / "a.build.pdf"
            source.write_bytes(b"AAAA")
            target = tmp / "final.pdf"
            target.write_bytes(b"BBBB")
            with self.assertRaises(TypesetError) as context:
                publish(source, target)
            self.assertEqual(context.exception.code, "PUBLISH_TARGET_EXISTS")
            self.assertEqual(target.read_bytes(), b"BBBB")

    def test_identical_target_is_idempotent(self):
        with scratch() as tmp:
            source = tmp / "a.build.pdf"
            source.write_bytes(b"AAAA")
            target = tmp / "final.pdf"
            target.write_bytes(b"AAAA")
            receipt = publish(source, target)
            self.assertEqual(receipt["bytes"], 4)
            self.assertEqual(target.read_bytes(), b"AAAA")

    def test_fingerprint_mismatch_raises(self):
        with scratch() as tmp:
            source = tmp / "a.build.pdf"
            source.write_bytes(b"AAAA")
            with self.assertRaises(TypesetError) as context:
                publish(source, tmp / "final.pdf", expected_fingerprint="0" * 64)
            self.assertEqual(context.exception.code, "FINGERPRINT_MISMATCH")
            self.assertFalse((tmp / "final.pdf").exists())

    def test_replace_overwrites_conflicting_target(self):
        with scratch() as tmp:
            source = tmp / "a.build.pdf"
            source.write_bytes(b"AAAA")
            target = tmp / "final.pdf"
            target.write_bytes(b"BBBB")
            receipt = publish(source, target, replace=True)
            self.assertEqual(target.read_bytes(), b"AAAA")
            self.assertEqual(len(receipt["fingerprint"]), 64)

    def test_remove_source_clears_the_draft_pair(self):
        with scratch() as tmp:
            source = tmp / "doc.build.pdf"
            source.write_bytes(b"AAAA")
            draft = tmp / "doc.build.typ"
            draft.write_text("// draft", encoding="utf-8")
            receipt = publish(source, tmp / "final.pdf", remove_source=True)
            self.assertEqual(receipt["removedDrafts"], [str(source), str(draft)])
            self.assertFalse(source.exists())
            self.assertFalse(draft.exists())


if __name__ == "__main__":
    unittest.main()
