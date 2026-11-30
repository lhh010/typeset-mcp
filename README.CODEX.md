# typeset-mcp — Codex 实战交接文档

> 本文档面向在 Codex CLI 环境中接入并实战测试 typeset-mcp 的操作者（人或 Agent）。
> 仓库：https://github.com/lhh010/typeset-mcp（private，需 gh auth）

## 1. 项目是什么

typeset-mcp 是一个 **Markdown → PDF 排版 MCP 服务器**，参考 oh-my-ppt-skill 的方法论（spec 校验 + 审计闭环 + 显式发布 + 渐进式 guides），引擎选 Typst，中文优先。

- 9 个 MCP 工具（validate → measure → typeset → audit → render → publish + inspect / guides）
- 三主题：minimal（A4 正文）、report（封面+目录+正文）、beamer（16:9 幻灯片）
- 78 项测试全绿，已通过 stdio / Streamable HTTP / DSH 三种方式实测
- 两轮 DSH subagent 实战（真实 LaTeX 论文迁移 + 中文实验报告 + 教学幻灯片）反馈全部消化

## 2. 接入 Codex

### 前置条件

- Python ≥3.12（推荐 uv 管理的 3.13）
- Typst 包缓存（首次编译需联网，之后离线）

### 配置

在 `~/.codex/config.toml` 中加入：

```toml
[mcp_servers.typeset]
command = '<仓库路径>\.venv\Scripts\python.exe'
args = ["-X", "utf8", "-m", "typeset_mcp"]
```

或者如果你用 uv：

```toml
[mcp_servers.typeset]
command = 'uv'
args = ["run", "--project", "<仓库路径>", "typeset-mcp"]
```

### 可选参数

```toml
[mcp_servers.typeset]
command = '<仓库路径>\.venv\Scripts\python.exe'
args = [
    "-X", "utf8", "-m", "typeset_mcp",
    "--root", "<工作区根目录>",           # 相对路径基准
    "--cache-dir", "<仓库路径>\.typst\cache",  # Typst 包缓存（离线必须）
    # "--allow-private-images",           # 允许内网图片（默认封禁）
    # "--restrict-paths",                 # 拒绝工作区外的路径
]
```

### 验证

启动 Codex 后，让 Agent 调用 `mcp__typeset__list_guides`。正常应返回两篇 guides 的 JSON。

## 3. 工具使用指南（给 Agent 的提示）

### 核心流程（严格按此顺序）

```
read_guide("workflow") → read_guide("authoring")
→ 写 Markdown
→ validate_document → measure_document → typeset_document
→ audit_document → render_pages（用 view_image 实际看页面）
→ publish_document（带指纹、清草稿）
```

### 关键约定

| 约定 | 说明 |
|---|---|
| **草稿对** | `<stem>.build.typ` + `<stem>.build.pdf`，自由迭代 |
| **发布** | `publish_document` 才产出最终文件，`remove_source=true` 清草稿 |
| **指纹** | typeset 回执的 64 位 sha256，发布时传 `expected_fingerprint` 防篡改 |
| **advisory** | 风险信号，不是失败——只追"读者会疼"的那些 |
| **图片宽度** | 超出版心的图自动约束（beamer 按页身高度） |
| **波浪号** | `~/` 正文路径会被转义为字面 `~`（不会被吃成空格） |
| **中文文件名** | 图片路径自动解码（CommonMark 层的 percent-encode 已处理） |

### frontmatter 完整键表

```yaml
title: str            # 文档标题（封面用）
subtitle: str         # 副标题
author: str | list    # 作者（列表或逗号分隔字符串）
date: str             # 日期（引号或不加引号均可）
lang: str             # zh（默认）/ en 等
theme: minimal | report | beamer
numbering: bool       # 页码（默认 true）
headingNumbering: bool # 章节编号（默认 true；标题自带编号时设 false）
keywords: list[str]   # PDF 元数据关键词
stylesheet: str | list # .typ 样式表路径（相对 Markdown 文件）
buildDir: str          # 草稿目录（相对子目录，图片引用自动重定位）
authorNotes:           # 封面作者脚注（key 必须精确匹配 author 中的名字）
  某人: 脚注内容
```

### 审计规则速查

| 级别 | 规则 | 含义 |
|---|---|---|
| **error** | FONT_NOT_EMBEDDED | 字体未嵌入（PDF 不可移植） |
| **error** | NO_TEXT_LAYER | PDF 无可提取文本 |
| **error** | BROKEN_LINK | 内链目标不存在 |
| **error** | MISSING_IMAGE / UNCLOSED_CODE_FENCE 等 | 结构问题（validate 阶段） |
| advisory | LOW_CONTRAST | 对比度低于 WCAG AA |
| advisory | TEXT_OVERFLOW_RISK | 文字可能越界（字形宽度估算） |
| advisory | ORPHAN_HEADING | 标题孤行于页底 |
| advisory | TABLE_SPLIT_ACROSS_PAGES | 表格跨页断开 |
| advisory | TABLE_TOO_WIDE / CODE_LINE_TOO_LONG | measure 的写前预警 |

## 4. 已知边界（实战中验证过的）

| 边界 | 现状 | 建议 |
|---|---|---|
| **mermaid `style` 指令** | mmdr 完全支持（含 fill/stroke 颜色和 `<br/>`） | 直接用 |
| **表格单元格嵌图** | 编译和渲染正常，跨页时自动重复表头 | 直接用 |
| **1920px 超大截图** | 自动约束到版心宽度，PDF 内约 392ppi | 无需预缩放 |
| **LaTeX 数学公式** | `$...$` / `$$...$$` 经 mitex 渲染 | 首次编译需联网下载 mitex 包 |
| **LaTeX TikZ 图** | 不直接支持，需先 xelatex 编译为 PDF 再转 PNG 嵌入 | 见论文迁移实例 |
| **长文档（25 页+）** | 孤行标题/表格跨页正常审计，目录完整 | |
| **CRLF 行尾** | 正常处理 | |
| **空 pages 列表** | render_pages(pages=[]) 渲染全部页 | |
| **MCP 服务器不热加载** | 改代码后需重启 MCP 连接 | 重要！ |

## 5. 实战任务建议

### 任务 A：技术文档排版

用一篇你自己的技术文档 / 项目 README / 设计文档，走完整流程：

1. 复制 md 到工作区，加 frontmatter（theme: report）
2. validate → measure → typeset → audit → render → publish
3. 重点观察：长文档的目录、表格跨页、孤行标题 advisory 是否有意义

### 任务 B：幻灯片制作

从一份讲义或实验要求出发，改写为 beamer 幻灯片：

1. frontmatter 设 theme: beamer + 标题信息
2. 每个 `##` 开一页，代码精简为 3-5 行命令
3. 挑选 2-4 张配图（复制到工作区，用相对路径引用）
4. 重点观察：图片在幻灯片上的尺寸/位置、页码、密度

### 任务 C：LaTeX 迁移

把一篇 LaTeX 论文/报告迁移为 Markdown 重排：

1. `\section` → `##`，`\subsection` → `###`（引擎自动处理编号）
2. `\texttt{}` → `\`code\``，`\cite{}` → 括注文字（不虚构）
3. LaTeX 表格 → Markdown 表格（超宽时拆表）
4. TikZ 图：用 xelatex standalone 编译 → PNG 嵌入
5. frontmatter：title/author/keywords/theme: report/lang: en
6. 重点观察：数学公式渲染、表格保真度、目录完整性

## 6. 反馈格式

实战后请报告（给项目维护者）：

```
1. 任务类型 + 最终 PDF 路径/页数
2. 每步工具返回是否清晰（举最好的和最差的例子，引用原文）
3. guides 是否指导了写作（引用最有用的一句话）
4. 遇到的所有报错/困惑（引用原文）及解决；重跑轮数
5. 3 条具体改进建议
```

## 7. 项目状态

- **最新提交**：`6079ee0`（authorNotes 封面脚注 + LaTeX 图提取 + @ 转义）
- **测试**：78 项全绿（`uv run python -X utf8 -m unittest discover -s tests`）
- **代码量**：~2640 行源码 + ~1220 行测试
- **提交历史**：14 个（从 Bootstrap 到实战反馈修复）
