# typeset-mcp（工作名）

Markdown → PDF 排版 MCP。方法论参考 [oh-my-ppt-skill](https://gitee.com/lc-player/oh-my-ppt-skill)（spec 校验 + 审计闭环 + 渐进式 guides），引擎选型 Typst。

## 当前进度：端到端验证通过 ✅

```
sample.md ──md2typst──> sample.body.typ ──+CJK 主题模板──> sample.typ ──typst-py──> out/sample.pdf
```

## 环境

| 组件 | 版本 | 说明 |
|---|---|---|
| uv | 0.13.10 | winget 安装（走 GitHub，需外网） |
| Python | 3.13.3 | uv 托管 |
| typst（typst-py） | 0.15.2 | PyPI，无外部二进制 |
| pypdf | 7.2.0 | PDF 校验/文本提取 |
| md2typst | 0.3.7 | Markdown → Typst 转换 |

## 运行

```powershell
$env:PYTHONUTF8 = '1'
uv run md2typst sample.md -o sample.body.typ
uv run python -X utf8 run_demo.py   # 生成 out/sample.pdf + out/sample-p1.png
```

## 实测数据

- 冷编译（含 mitex 包下载 + 字体扫描）：3.5 s
- 热编译：**~420 ms**（字体扫描占大头；对比 XeLaTeX 3–5 s × 2 轮）
- 视觉验证：中文无豆腐块、表格/代码块/数学公式渲染正常（含语法高亮）

## 踩坑记录（MCP 设计时必须屏蔽掉的环境脏活）

1. **md2typst CLI 在中文 Windows 崩溃**：`Path.read_text()` 未指定编码，GBK 读 UTF-8 报
   `UnicodeDecodeError`。必须 `PYTHONUTF8=1` / `python -X utf8`。MCP 服务进程应默认 UTF-8 模式。
2. **typst-py 包缓存目录被拒**：默认临时包目录创建报 os error 5。必须显式传
   `package_path` / `package_cache_path`（MCP 自管缓存目录，可配置）。
3. **PyPI 大 wheel 超时**：28 MB 的 typst wheel 需要 `UV_HTTP_TIMEOUT=600`。
4. **@preview 包需要网络**：mitex 等包首次编译时从 Typst 注册表下载；离线场景需预置包缓存。

## 下一步（Phase 1 MVP）

- `validate_document`：frontmatter schema + 引用/表格/代码块结构 lint
- `typeset_document`：md → typst → pdf（本 demo 的产品化）
- `audit_document`：首批硬规则（字体缺失、文字超边距、孤行标题）
- `publish_document`：显式发布 + 指纹
- MCP server 骨架（`mcp` 依赖，stdio）
