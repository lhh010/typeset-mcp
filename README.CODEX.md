# Codex 实战交接

> 你（Codex Agent）正在 E:\deepseek-harness\dsh-test 下工作。typeset-mcp 的源码在
> `typeset-mcp/` 子目录，已经完成开发（78 项测试全绿），现在需要实战测试。
> **不要修改 typeset-mcp 的源代码。**

## 接入

MCP 服务器已通过 stdio 接入（见 `~/.codex/config.toml`）。工具名以 `mcp__typeset__` 开头。
验证：调用 `mcp__typeset__list_guides`，正常返回两篇 guides 的 JSON。

如果没有接入，在 `~/.codex/config.toml` 加：

```toml
[mcp_servers.typeset]
command = 'E:\\deepseek-harness\\dsh-test\\typeset-mcp\\.venv\\Scripts\\python.exe'
args = ["-X", "utf8", "-m", "typeset_mcp",
        "--root", "E:\\deepseek-harness\\dsh-test",
        "--cache-dir", "E:\\deepseek-harness\\dsh-test\\typeset-mcp\\.typst\\cache"]
```

## 工具怎么用

先读指南：
```
mcp__typeset__read_guide("workflow")
mcp__typeset__read_guide("authoring")
```

然后写 Markdown 文件（frontmatter 见下表），走完整流程：

```
validate_document → measure_document → typeset_document
→ audit_document → render_pages（必须 view_image 实际看页面）
→ publish_document（带指纹、remove_source=true）
```

错误级 finding 必须修复重跑；advisory 自行判断（只追"读者会疼"的）。

## frontmatter 键

```yaml
title: 标题           # 封面用
subtitle: 副标题
author: 作者           # 字符串或列表
date: 日期
lang: zh              # 或 en
theme: report         # minimal | report | beamer
keywords: [关键词]     # PDF 元数据
```

进阶键：`stylesheet`（.typ 样式表）、`buildDir`（草稿子目录）、`headingNumbering`（标题自带编号时设 false）、`authorNotes`（封面作者脚注）。

## 实战任务

### 任务 A：技术文档 → report 主题 PDF

把 `field-test/round2/lab/experiment-report.md`（含 16 张截图，在 `images/` 下）
复制到 `field-test/codex/report/`，加 frontmatter（theme: report），走完整流程，
发布到 `field-test/codex/report/experiment-report-final.pdf`。

重点观察：16 张图是否全部正常、表格跨页是否破碎、advisory 哪些值得处理。

### 任务 B：实验要求 → beamer 幻灯片

把 `field-test/round2/deck/lab-requirements.md` 改写为教学幻灯片
（12-15 页，theme: beamer），复制 2-4 张截图到同目录作配图，
发布到 `field-test/codex/slides/lab-session-final.pdf`。

重点观察：幻灯片密度、图片尺寸（beamer 高度约束）、页码。

### 任务 C：论文迁移

`field-test/round2/paper/acl_latex.tex`（97KB LaTeX 论文）
已迁移为 `acl-paper.md`（25 页 PDF 已产出）。
你的任务：重新走一遍 typeset → audit → render → publish（跳过迁移），
验证已有产出的可复现性。

发布到 `field-test/codex/paper/acl-paper-final.pdf`。

## 已踩过的坑（都修好了，但你要知道）

| 坑 | 说明 |
|---|---|
| 中文图片名 | percent-encode 已自动解码 |
| `~` 波浪号 | 已转义为字面 `~` |
| `@" 符号 | 已转义（否则 Typst 当标签引用） |
| YAML date 不加引号 | 不会崩溃（default=str） |
| 只有 ## 没有 # | 自动升一级，编号从 1 开始 |
| mermaid style/<br/> | mmdr 完全支持 |
| 表格单元格嵌图 | 正常渲染，跨页自动重复表头 |
| 1920px 截图 | 自动约束到版心宽度 |
| 超宽图片在 beamer | 按页身高度自动算宽度（pt 精确值） |

## 完成后报告

```
1. 任务类型 + 最终 PDF 路径/页数
2. 每步工具返回是否清晰（举最好的和最差的例子，引用原文）
3. guides 是否指导了写作（引用最有用的一句话）
4. 所有报错/困惑（引用原文）及解决；重跑轮数
5. 3 条具体改进建议
```
