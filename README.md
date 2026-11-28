# typeset-mcp

Markdown → PDF 排版 MCP。方法论参考 [oh-my-ppt-skill](https://gitee.com/lc-player/oh-my-ppt-skill)（spec 校验 + 审计闭环 + 显式发布 + 渐进式 guides），引擎选型 Typst，中文优先。

## 状态

Phase 2 完成：**8 个工具 + 双主题（minimal/report）+ mermaid 图表 + 对比度审计 + 写前估算，21 项测试全绿**（含 stdio 真实 MCP 客户端往返）。

```
uv sync
uv run python -X utf8 -m unittest discover -s tests -v
```

## 工具

| 工具 | 作用 |
|---|---|
| `validate_document` | frontmatter schema + Markdown 结构 lint（错误/建议分级，按码聚合防刷屏）；图片格式与超宽检查 |
| `measure_document` | 写前估算：表格列宽 / 代码行宽 / 图片宽度 vs 版心，粗略页数（TABLE_TOO_WIDE / CODE_LINE_TOO_LONG / IMAGE_TOO_WIDE） |
| `typeset_document` | 校验通过后构建 `<stem>.build.typ` + `<stem>.build.pdf`（草稿对）；mermaid 块经 mmdr 包在编译期渲染；超宽图片自动约束到版心 |
| `inspect_document` | PDF 结构报告：页数、字体、元数据、文本抽样 |
| `audit_document` | **内容流级**排版审计：字体未嵌入（错误）、无文本层（错误）、对比度（WCAG AA，背景色参与计算）、文字超边距、孤行标题、空白页（建议） |
| `publish_document` | 显式发布：sha256 指纹、replace、remove_source 清除草稿 |
| `list_guides` / `read_guide` | 渐进式方法论文档（workflow / authoring） |

## 主题

- `minimal`（默认）：正文直排、页码。
- `report`：居中封面（title/subtitle/author/date 取自 frontmatter）+ 自动目录页，正文从第 3 页开始；H1 与封面标题同名时自动去重。

frontmatter 键：`title` `subtitle` `author` `date`（str 或 ISO 日期）`lang` `theme` `numbering` `keywords`。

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

- 冷编译（含包下载 + 字体扫描）：3.5 s；热编译：**~420 ms**
- 21 项测试 9.2 s（fixtures 无数学公式 → 离线可跑；mermaid/math 首次需联网下载包并缓存）
- 对比度与坐标审计基于 PDF 内容流（`cm`/`Tm`/`rg`/`scn` 操作符），与渲染同源

## 设计要点（为什么这样做）

- **草稿/发布分离**：`*.build.typ/pdf` 是草稿对，`publish_document` 才产出最终文件，`remove_source` 保证"只留一个最终文件、无 -v2/-build 残留"（oh-my-ppt 的验收标准）。
- **审计与渲染同源**：audit 解析编译产物的内容流——文本位置来自 `cm×Tm` 矩阵、颜色来自 `rg/g/k/scn` 操作符、背景来自大面积填充矩形——不做第二套口径的估算。上游踩过"审计与渲染脱节导致 Agent 空转"的坑；本项目的旧版只读 `Tm` 导致坐标恒为 (0,0)，已在 Phase 2 修复并由溢出测试锁定。
- **审计克制**：错误只有客观缺陷（字体未嵌入、无文本层、结构校验失败），其余全部是 advisory 且按码聚合上限；对比度按 WCAG AA（正文 4.5:1、大字 3:1），阈值分级。
- **写前估算与写后审计互补**：`measure_document` 用字形宽度启发式在编译前预警（表格/代码/图片），`audit_document` 用真实产物回验；两者都只报"读者会疼"的风险。
- **零系统 TEMP 依赖**：所有中间产物都在项目目录内——Typst 包缓存 `.typeset-cache`、草稿对、发布 `.publishing` 原子改名、测试 `.tmp/`。系统 TEMP 在沙箱/受限账户下可能不可写（本机实测 tempfile 退回 cwd），按硬约束执行。
- **进程内转换**：md2typst 以 API 方式调用（字符串进出），绕开其 CLI 在中文 Windows 上用 GBK 读文件的崩溃。
- **包缓存自管**：typst-py 的默认临时包目录在 Windows 上不可写（os error 5），必须显式 `package_cache_path`。

## 踩坑记录

1. md2typst CLI 在中文 Windows 崩溃（`Path.read_text()` 无编码参数）→ 进程内调用规避；测试/服务进程统一 `-X utf8`。
2. typst-py 默认包缓存目录创建被拒 → `package_cache_path` 指向项目内目录。
3. PyPI 大 wheel 超时 → `UV_HTTP_TIMEOUT=600`。
4. `@preview/*` 包（math→mitex、mermaid→mmdr）首编需联网 → 离线场景预置 `.typeset-cache`。
5. YAML 的 `date: 2026-11-28` 会被解析成 `datetime.date` → frontmatter 校验接受 str/date/datetime。
6. typst-py PNG 输出仅支持单页文档 → 视觉预览需截取单页或分页渲染。

## 下一步（Phase 3 候选）

- `render_pages`：页级 PNG 视觉复核工具（供多模态模型检查）
- 审计规则扩展：脚注位置、表格行高实测、孤行标题的精确度量
- 主题扩展：beamer 演示风格、自定义样式表注入
- 源码摄入：外链图片本地化、`source-ingestion` guide
- 发布元数据：PDF 标题/作者写入（core properties）
