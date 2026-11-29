# typeset-mcp

Markdown → PDF 排版 MCP。方法论参考 [oh-my-ppt-skill](https://gitee.com/lc-player/oh-my-ppt-skill)（spec 校验 + 审计闭环 + 显式发布 + 渐进式 guides），引擎选型 Typst，中文优先。

## 状态

Phase 4 完成并通过全量核验：**9 个工具 + 三主题 + 视觉复核 + 外链图片本地化（含出口沙箱）+ PDF 元数据 + 样式表注入 + 项目级配置（typeset.yaml）+ 可配草稿目录 + 内链/表格跨页审计，62 项测试全绿**（stdio 与 Streamable HTTP 双传输均实测）。

```
uv sync
uv run python -X utf8 -m unittest discover -s tests -v
```

## 工具

| 工具 | 作用 |
|---|---|
| `validate_document` | frontmatter schema + Markdown 结构 lint（错误/建议分级，按码聚合防刷屏）；图片格式与超宽检查 |
| `measure_document` | 写前估算：表格列宽 / 代码行宽 / 图片宽度 vs 版心，粗略页数 |
| `typeset_document` | 校验前置的草稿构建；mermaid 经 mmdr 编译期渲染；超宽图片自动约束；**外链图片自动本地化到 `.typeset-assets/`**（失败则回退 Typst 自行抓取）；frontmatter title/author/keywords 写入 **PDF 元数据**；支持 `stylesheet` 内联、`buildDir` 草稿目录、typeset.yaml 项目默认值 |
| `inspect_document` | PDF 结构报告：页数、字体、元数据、文本抽样 |
| `audit_document` | 内容流级排版审计：字体未嵌入（错误）、无文本层（错误）、**内链断裂（错误）**、对比度（WCAG AA）、文字超边距、孤行标题、空白页、**表格跨页**、底部小字（建议）；**表格几何实测**（行列数、行距、右边界 → TABLE_BEYOND_TEXT_AREA） |
| `render_pages` | **页级 PNG 渲染**（pypdfium2）：前 3 页内联返回，全部文件落 `<stem>.pages/`；供视觉复核 |
| `publish_document` | 显式发布：sha256 指纹、replace、remove_source 清草稿 |
| `list_guides` / `read_guide` | 渐进式方法论文档（workflow / authoring） |

## 主题

- `minimal`（默认）：A4 正文直排、页码。
- `report`：居中封面 + 自动目录页，正文从第 3 页开始；H1 与封面标题同名时自动去重。
- `beamer`：**16:9 幻灯片**，正文 18pt、标题 30/26pt 加粗，每个 `##` 开启新页（弱分页，不产生空页），封面即标题页。

frontmatter 键：`title` `subtitle` `author` `date`（str 或 ISO 日期）`lang` `theme` `numbering` `keywords` `stylesheet`（str 或列表，.typ 相对路径）`buildDir`（相对子目录，草稿对落此目录、图片引用自动重定位）；title/author/keywords 流入 PDF 元数据。

项目级默认值：文档目录向上查找 `typeset.yaml`（键同 frontmatter，frontmatter 优先），适合多文档共享主题/作者/样式表。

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

选项：`--root`（可重复，工作区根）、`--restrict-paths`、`--cache-dir`（Typst 包缓存，默认 `<root>/.typeset-cache`）、`--allow-private-images`（允许图片本地化访问内网地址，默认封禁）、`--transport http`（Streamable HTTP，端点 `http://127.0.0.1:8766/mcp`，mcp 2.x 客户端用 `streamable_http_client(url)` 连接）。

## 环境

| 组件 | 版本 |
|---|---|
| Python | 3.13（uv 托管，需 ≥3.12） |
| mcp | 2.3.0（2.x：MCPServer API，支持 Image 内联返回） |
| typst（typst-py） | 0.15.2 |
| pypdfium2 / pillow | 5.15.2 / 13.0（页面渲染） |
| md2typst | 0.3.7 |
| pypdf | 7.2.0 |

## 实测数据

- 冷编译（含包下载 + 字体扫描）：3.5 s；热编译：**~420 ms**
- 62 项测试 20 s（fixtures 无数学公式 → 离线可跑；mermaid/math 首次需联网下载包并缓存）
- 对比度/坐标/表格几何审计均基于 PDF 内容流，与渲染同源

## 设计要点（为什么这样做）

- **草稿/发布分离**：`*.build.typ/pdf` 是草稿对，`publish_document` 才产出最终文件，`remove_source` 保证"只留一个最终文件、无 -v2/-build 残留"。
- **审计与渲染同源**：audit 解析编译产物的内容流——文本位置来自 `cm×Tm` 矩阵、颜色来自 `rg/g/k/scn` 操作符、背景来自大面积填充矩形、表格几何来自基线聚类——不做第二套口径的估算。
- **审计克制**：错误只有客观缺陷（字体未嵌入、无文本层、结构校验失败），其余全部是 advisory 且按码聚合上限；对比度按 WCAG AA（正文 4.5:1、大字 3:1）。
- **写前估算与写后审计互补**：`measure_document` 用字形宽度启发式在编译前预警；`audit_document` 用真实产物回验（含表格右边界实测）。
- **视觉复核闭环**：`render_pages` 让多模态 Agent 亲眼看到页面（前 3 页内联），文字审计之外的"美观问题"交给眼睛。
- **本地化优先 + 出口沙箱**：外链图片经 netguard 出口沙箱（SSRF 防护）下载一次进 `.typeset-assets/` 并重写引用，之后离线可复现；被封禁地址的引用直接从文档移除，普通网络失败回退 Typst 抓取，构建不断链。
- **零系统 TEMP 依赖**：所有中间产物都在项目目录内——Typst 包缓存、草稿对、`.publishing` 原子改名、`.pages/` 渲染产物、`.typeset-assets/`、测试 `.tmp/`。
- **进程内转换**：md2typst 以 API 调用（字符串进出），绕开其 CLI 在中文 Windows 上用 GBK 读文件的崩溃。

## 安全（外链图片出口沙箱）

- **协议白名单**：仅 http/https；`file://`、`ftp://` 等直接拒绝。
- **地址封禁**：环回、RFC1918 私网、链路本地（含云元数据 `169.254.169.254`）、CGNAT、组播、保留段、IPv6 ULA/链路本地等，DNS 解析后逐一校验。
- **连接级钉扎**：socket 只连向通过校验的具体地址，关闭校验-连接之间的 DNS rebinding 竞态。
- **重定向逐跳再校验**：跳转后的新地址重新走同一套守卫，最多 5 跳；非 http(s) 跳转直接拒绝。
- **封禁即丢弃**：被封禁的 URL 不只拒绝下载，还会把引用从 Markdown 中移除，防止编译器回退抓取成为旁路。
- **输入约束**：单图 20MB 上限、单文档最多 50 张远程图、HTML 伪装 SVG 拒绝、哈希文件名写入固定目录（无路径穿越）。
- **逃生开关**：可信内网文档用 `--allow-private-images` 启动（协议白名单仍然生效）。

## 踩坑记录

1. md2typst CLI 在中文 Windows 崩溃（`Path.read_text()` 无编码参数）→ 进程内调用规避。
2. typst-py 默认包缓存目录创建被拒（os error 5）→ `package_cache_path` 指向项目内目录。
3. PyPI 大 wheel 超时 → `UV_HTTP_TIMEOUT=600`。
4. `@preview/*` 包（math→mitex、mermaid→mmdr）首编需联网 → 离线场景预置 `.typeset-cache`。
5. YAML 的 `date: 2026-11-28` 会被解析成 `datetime.date` → frontmatter 校验接受 str/date/datetime。
6. typst-py PNG 输出仅支持单页文档 → 渲染用 pypdfium2。
7. md2typst 见到 frontmatter title 就自动调 `#doc-make-title()` 渲染自己的标题块（beamer 下会独占一页）→ 统一由主题渲染标题，正则移除其调用。
8. CommonMark 层把中文图片名 percent-encode（validate 按原名过、Typst 编译挂）→ 写 .typ 前解码回原名。
9. Typst 把正文 `~` 当不换行空格 → 转义为 `~`（代码/指令行不动）。
10. MCP 服务器进程不热加载代码 → 改完代码要 set_bundle 禁用/启用重启连接。

## 下一步（Phase 5 候选）

- 图片预缩放/重编码（当前 PNG 无损原样嵌入，16 张截图产出 11MB 级 PDF）
- 幻灯片进阶（分栏版式、页脚、主题色参数化）
- 审计规则继续校准：行内代码换行、图表标题位置
- 多文档聚合构建（一本书/多章节）
