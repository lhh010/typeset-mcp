import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
CACHE = REPO / ".typst" / "cache"
SCRATCH = REPO / ".tmp"


@contextmanager
def scratch() -> Iterator[Path]:
    """Project-local scratch dir; never the system TEMP (may be unwritable)."""
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as name:
        yield Path(name)

EXPECTED_TOOLS = {
    "validate_document",
    "typeset_document",
    "measure_document",
    "inspect_document",
    "audit_document",
    "render_pages",
    "publish_document",
    "list_guides",
    "read_guide",
}


def _text(result) -> str:
    return "".join(
        block.text for block in result.content if getattr(block, "type", "") == "text"
    )


def _server(root: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "typeset_mcp", "--root", str(root), "--cache-dir", str(CACHE)],
    )


class ServerRoundTripTest(unittest.IsolatedAsyncioTestCase):
    async def test_tools_over_stdio(self):
        with scratch() as root:
            markdown = root / "doc.md"
            markdown.write_text(
                (FIXTURES / "clean.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            async with stdio_client(_server(root)) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    names = {tool.name for tool in listed.tools}
                    self.assertTrue(
                        EXPECTED_TOOLS.issubset(names),
                        f"missing: {EXPECTED_TOOLS - names}",
                    )

                    payload = json.loads(
                        _text(await session.call_tool("validate_document", {"path": str(markdown)}))
                    )
                    self.assertTrue(payload["ok"], payload)

                    estimate = json.loads(
                        _text(
                            await session.call_tool("measure_document", {"path": str(markdown)})
                        )
                    )
                    self.assertTrue(estimate["ok"], estimate)
                    self.assertGreater(estimate["estimatedPages"], 0)

                    payload = json.loads(
                        _text(await session.call_tool("typeset_document", {"path": str(markdown)}))
                    )
                    self.assertTrue(payload["ok"], payload)
                    pdf = Path(payload["output"])
                    self.assertTrue(pdf.is_file())

                    payload = json.loads(
                        _text(await session.call_tool("audit_document", {"path": str(pdf)}))
                    )
                    self.assertTrue(payload["ok"], payload)

                    payload = json.loads(_text(await session.call_tool("list_guides", {})))
                    self.assertIn("workflow", [g["name"] for g in payload["guides"]])

                    guide = _text(await session.call_tool("read_guide", {"name": "workflow"}))
                    self.assertIn("Workflow", guide)

                    info = json.loads(
                        _text(
                            await session.call_tool(
                                "inspect_document", {"path": str(pdf)}
                            )
                        )
                    )
                    self.assertEqual(
                        info["metadata"].get("Title"), "验收测试文档"
                    )

                    rendered = await session.call_tool(
                        "render_pages", {"path": str(pdf), "pages": [1]}
                    )
                    kinds = [block.type for block in rendered.content]
                    self.assertIn("text", kinds)
                    self.assertIn("image", kinds)
                    render_payload = json.loads(
                        next(
                            block.text
                            for block in rendered.content
                            if block.type == "text"
                        )
                    )
                    self.assertTrue(render_payload["ok"], render_payload)
                    self.assertEqual(len(render_payload["pages"]), 1)
                    self.assertTrue(
                        Path(render_payload["pages"][0]["file"]).is_file()
                    )
                    self.assertLessEqual(
                        len([b for b in rendered.content if b.type == "image"]), 3
                    )

                    payload = json.loads(
                        _text(
                            await session.call_tool(
                                "publish_document",
                                {
                                    "path": str(pdf),
                                    "output": str(root / "final.pdf"),
                                    "remove_source": True,
                                },
                            )
                        )
                    )
                    self.assertTrue(payload["ok"], payload)
                    self.assertTrue((root / "final.pdf").is_file())
                    self.assertFalse(pdf.is_file())
                    fingerprint = payload["fingerprint"]
                    self.assertEqual(len(fingerprint), 64)

                    payload = json.loads(
                        _text(
                            await session.call_tool(
                                "publish_document",
                                {
                                    "path": str(root / "final.pdf"),
                                    "output": str(root / "other.pdf"),
                                    "expected_fingerprint": fingerprint,
                                },
                            )
                        )
                    )
                    self.assertTrue(payload["ok"], payload)


if __name__ == "__main__":
    unittest.main()
