"""Run error-contract checks against the tracked source of an exact Git commit."""
import argparse
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[1]
RULE = Path(__file__).with_name("review.md")


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


async def check(snapshot, scratch):
    # Select the archived implementation even when the venv has an editable install.
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "typeset_mcp", "--root", str(scratch), "--cache-dir", str(scratch / "cache")],
        env={"PYTHONPATH": str(snapshot / "src"), "PYTHONUTF8": "1"},
        cwd=str(scratch),
    )
    cases = [
        ("directory-input", "validate_document", {"path": str(scratch)}, "INTERNAL_ERROR"),
        ("missing-pdf", "render_pages", {"path": str(scratch / "missing.pdf")}, "FILE_NOT_FOUND"),
    ]
    records = []
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for name, tool, arguments, code in cases:
                result = await session.call_tool(tool, arguments)
                texts = [block.text for block in result.content if block.type == "text"]
                body = None
                if len(texts) == 1:
                    try:
                        body = json.loads(texts[0])
                    except ValueError:
                        pass
                error = body.get("error") if isinstance(body, dict) else None
                valid = (
                    not result.is_error and len(result.content) == 1
                    and isinstance(error, dict) and body.get("ok") is False
                    and error.get("code") == code and isinstance(error.get("message"), str)
                    and bool(error["message"].strip())
                    and (tool != "render_pages" or body.get("pages") == [])
                )
                records.append({
                    "case": name, "tool": tool, "expected_code": code,
                    "is_error": result.is_error, "content_types": [b.type for b in result.content],
                    "response_text": texts, "passed": valid,
                })
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    head, base = [git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
                  for ref in (args.head, args.base)]
    report = {"base_sha": base, "head_sha": head, "rule_version": "error-contracts-v1",
              "review_rule_sha256": hashlib.sha256(RULE.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
              "probe_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
              "changed_files": git("diff", "--name-only", base, head).decode().splitlines(),
              "command": ["python", "course/probe.py", "--base", base, "--head", head,
                          "--output", str(args.output)], "ci_run": os.getenv("GITHUB_RUN_ID"),
              "python": sys.version.split()[0], "agent_review": "pending", "human_review": "pending"}
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", head, "src"))) as source:
                source.extractall(root)
            scratch = root / "work"
            scratch.mkdir()
            report["cases"] = asyncio.run(asyncio.wait_for(check(root, scratch), timeout=90))
            fixture = str(scratch)
            spellings = [fixture, repr(fixture)[1:-1]]
            spellings += [json.dumps(value)[1:-1] for value in spellings]
            for case in report["cases"]:
                for index, response in enumerate(case["response_text"]):
                    for value in sorted(set(spellings), key=len, reverse=True):
                        response = response.replace(value, "<fixture>")
                    case["response_text"][index] = response
            report["check"] = "passed" if all(c["passed"] for c in report["cases"]) else "blocked"
    except Exception as exc:
        report.update(check="infrastructure_error", reason=repr(exc))
    report["seconds"] = round(time.monotonic() - start, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(report["check"], head, args.output)
    return 0 if report["check"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
