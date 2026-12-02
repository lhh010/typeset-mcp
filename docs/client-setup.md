# Client Configuration Guide

typeset-mcp works with any MCP-compatible client. Configs for popular options:

## Claude Code

Add to `~/.claude/claude_desktop_config.json`:

```json
{"mcpServers": {"typeset": {"command": "typeset-mcp", "args": ["--root", "/path/to/workspace"]}}}
```

Or via CLI: `claude mcp add typeset -- typeset-mcp --root .`

## Cursor

Add to `.cursor/mcp.json` in your project:

```json
{"mcpServers": {"typeset": {"command": "typeset-mcp", "args": ["--root", "."]}}}
```

## Windsurf

Add to `~/.codeium/windsurf/mcp_config.json`:

```json
{"mcpServers": {"typeset": {"command": "typeset-mcp", "args": ["--root", "/path/to/workspace"]}}}
```

## Cline (VS Code)

```json
{"mcpServers": {"typeset": {"command": "typeset-mcp", "args": ["--root", "."]}}}
```

## Codex

Add to `~/.codex/config.toml`:

```toml
[mcp_servers.typeset]
command = "typeset-mcp"
args = ["--root", "/path/to/workspace"]
```

## Obsidian

1. Install the Obsidian MCP plugin or Local REST API plugin
2. Configure it to connect to `typeset-mcp` via stdio
3. Or shell out from Templater scripts

## Common Options

| Flag | Description |
|---|---|
| `--root <path>` | Workspace root for relative paths |
| `--cache-dir <path>` | Typst package cache |
| `--allow-private-images` | Allow private IP image fetch (SSRF bypass) |

## Verification

Ask your AI: *"List the available typeset tools"* — you should see 12 tools.