# typeset-mcp

Markdown → PDF 排版 MCP。方法论参考 [oh-my-ppt-skill](https://gitee.com/lc-player/oh-my-ppt-skill)（spec 校验 + 审计闭环 + 显式发布 + 渐进式 guides），引擎选型 Typst，中文优先。

## 状态

Phase 1 MVP 完成：**7 个工具 + 2 篇内置 guides + 10 项测试全绿**（含通过 stdio 的真实 MCP 客户端往返测试）。

```
uv sync
uv run python -X utf8 -m unittest discover -s tests -v
```

## 工具

| 工具 | 作用 |
|---|---|
| `validate_document` | frontmatter schema + Markdown 结构 lint（错误/建议分级，按码聚合防刷屏） |
| `typeset_document` | 校验通过后构建 `<stem>.build.typ` + `<stem>.build.pdf`（草稿对，可自由迭代） |
| `inspect_document` | PDF 结构报告：页数、字体、元数据、文本抽样 |
| `audit_document` | 从渲染产物读取的排版审计：字体未嵌入（错误）、无文本层（错误）、文字超边距/孤行标题/空白页（建议） |
| `publish_document` | 显式发布：sha256 指纹、replace、remove_source 清除草稿 |
| `list_guides` / `read_guide` | 渐进式方法论文档（workflow / authoring） |

## 接入

Claude Code：

```bash
claude mcp add --transport stdio typeset -- uv run --project <本仓库路径> typeset-mcp
```

OpenCode（opencode.json）：

```json
{ "mcp": { "typeset": { "type": "local", "command": ["uv", "run", "--project", "<本仓库路径>", "typeset-mcp"], "enabled": true } } }
```

Codex（~/.codex/config.toml）：

```toml
[mcp_servers.typeset]
command = '<本仓库路径>\.venv\Scripts\python.exe'
args = ["-m", "typeset_mcp"]
```

选项：`--root`（可重复，工作区根）、`--restrict-paths`、`--cache-dir`（Typst 包缓存，默认 `<root>/.typeset-cache`）、`--transport http`（Streamable HTTP，127.0.0.1:8766）。

## 环境

| 组件 | 版本 |
|---|---|
| Python | 3.13（uv 托管，需 ≥3.12） |
| mcp | 2.3.0（2.x：MCPServer API） |
| typst（typst-py） | 0.15.2 |
| md2typst | 0.3.7 |
| pypdf | 7.2.0 |

## 实测数据

- 冷编译（含 math 包下载 + 字体扫描）：3.5 s；热编译：**~420 ms**
- 视觉验证：中文无豆腐块，表格/代码块（语法高亮）/数学公式渲染正常
- 10 项测试 7.9 s，离线可跑（fixtures 不含数学公式）

## 设计要点（为什么这样做）

- **草稿/发布分离**：`*.build.typ/pdf` 是草稿对，`publish_document` 才产出最终文件，`remove_source` 保证"只留一个最终文件、无 -v2/-build 残留"（oh-my-ppt 的验收标准）。
- **审计与渲染同源**：audit 直接读编译出的 PDF（字体嵌入表、文本几何位置），不做第二套口径的估算——上游踩过"审计与渲染脱节导致 Agent 空转"的坑。
- **审计克制**：错误只有客观缺陷（字体未嵌入、无文本层、结构校验失败），其余全部是 advisory 且按码聚合上限，防止 Agent 被"制造焦虑的警告"拖着跑。
- **零系统 TEMP 依赖**：所有中间产物都在项目目录内——Typst 包缓存 `.typeset-cache`、草稿对 `*.build.typ/pdf`、发布时的 `.publishing` 原子改名、测试的 `.tmp/`（已 gitignore）。系统 TEMP 在沙箱/受限账户下可能不可写（本机实测 tempfile 会退回 cwd），因此这条按硬约束执行。
- **进程内转换**：md2typst 以 API 方式调用（字符串进出），绕开其 CLI 在中文 Windows 上用 GBK 读文件的崩溃。
- **包缓存自管**：typst-py 的默认临时包目录在 Windows 上不可写（os error 5），必须显式 `package_cache_path`。

## 踩坑记录

1. md2typst CLI 在中文 Windows 崩溃（`Path.read_text()` 无编码参数）→ 进程内调用规避；测试/服务进程统一 `-X utf8`。
2. typst-py 默认包缓存目录创建被拒 → `package_cache_path` 指向项目内目录。
3. PyPI 大 wheel 超时 → `UV_HTTP_TIMEOUT=600`。
4. `@preview/*` 包首编需联网（如 math 的 mitex）→ 离线场景预置 `.typeset-cache`。

## 下一步（Phase 2 候选）

- 审计规则扩展：对比度、脚注、表格溢出实测、孤行标题的真实度量
- 主题系统（report 封面/目录、beamer 风格）+ frontmatter 主题参数展开
- `measure_text`：写前估算（代码行宽、表格列数）
- 源码摄入：`source-ingestion` guide 与外链图片本地化
