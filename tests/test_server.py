import json
import shutil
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
    "create_detail_views",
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
    async def test_server_detects_changes_until_restart(self):
        with scratch() as root:
            package = root / "src" / "typeset_mcp"
            shutil.copytree(REPO / "src" / "typeset_mcp", package,
                            ignore=shutil.ignore_patterns("__pycache__"))
            project = root / "pyproject.toml"
            project.write_text('[project]\nversion = "9.1.0"\n', encoding="utf-8")
            params = _server(root)
            params.cwd = str(package.parent)
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    initial = json.loads(_text(await session.call_tool("list_guides", {})))["server"]
                    self.assertEqual(initial["loadedVersion"], "9.1.0")
                    self.assertIs(initial["stale"], False)
                    self.assertNotIn("warning", initial)

                    module = package / "tablewidth.py"
                    original = module.read_bytes()
                    module.write_bytes(original + b"\n# edited\n")
                    error = json.loads(_text(await session.call_tool(
                        "render_pages", {"path": str(root / "missing.pdf")}
                    )))
                    self.assertEqual(error["error"]["code"], "FILE_NOT_FOUND")
                    status = error["server"]
                    self.assertIs(status["stale"], True)
                    self.assertIn("服务器运行的是旧代码，请重启", status["warning"])
                    self.assertEqual(status["loadedVersion"], status["diskVersion"])
                    self.assertEqual(status["loadedCode"], initial["loadedCode"])
                    self.assertNotEqual(status["loadedCode"], status["diskCode"])

                    module.write_bytes(original)
                    project.write_text("[project]\nversion = ", encoding="utf-8")
                    incomplete = json.loads(_text(await session.call_tool("list_guides", {})))
                    self.assertTrue(incomplete["ok"])
                    self.assertIsNone(incomplete["server"]["stale"])
                    self.assertIn("warning", incomplete["server"])

                    project.write_text('[project]\nversion = "9.2.0"\n', encoding="utf-8")
                    status = json.loads(_text(await session.call_tool("list_guides", {})))["server"]
                    self.assertEqual(status["loadedCode"], status["diskCode"])
                    self.assertEqual(status["loadedVersion"], "9.1.0")
                    self.assertEqual(status["diskVersion"], "9.2.0")
                    self.assertIs(status["stale"], True)

            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    status = json.loads(_text(await session.call_tool("list_guides", {})))["server"]
                    self.assertEqual(status["loadedVersion"], "9.2.0")
                    self.assertIs(status["stale"], False)
                    self.assertNotIn("warning", status)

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
                    self.assertEqual(render_payload["server"], payload["server"])
                    self.assertEqual(len(render_payload["pages"]), 1)
                    self.assertTrue(
                        Path(render_payload["pages"][0]["file"]).is_file()
                    )
                    self.assertLessEqual(
                        len([b for b in rendered.content if b.type == "image"]), 3
                    )
                    overview = await session.call_tool(
                        "render_pages", {"path": str(pdf), "contact_sheet": True, "dpi": 60}
                    )
                    sheet = json.loads(_text(overview))["contactSheet"]
                    self.assertEqual(sheet["pages"], list(range(1, info["pages"] + 1)))
                    self.assertTrue(Path(sheet["file"]).is_file())
                    self.assertEqual(sum(b.type == "image" for b in overview.content), 1)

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
