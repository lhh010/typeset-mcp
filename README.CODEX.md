# typeset-mcp 项目交接与历史

本次交接以 `v0.5.9` 为基准。早期的 78 项测试和三项实战任务已归入历史。接手时先核对工作树、版本和 MCP 进程，避免把旧任务当成待办。

## 接手时先确认

- 在工作区的 `typeset-mcp/` 子目录执行 Git 和测试命令。源码在 `src/typeset_mcp/`，测试在 `tests/`，本地实测输出在仓库外的 `../field-test/codex/`。
- 先运行 `git status -sb`、`git describe --tags --long` 和 `git diff --stat`。保留已有改动。开发任务可按要求修改源码，纯文档实测只操作副本。
- 发布前核对 `git describe --tags --long`、[GitHub 主分支](https://github.com/lhh010/typeset-mcp/tree/main)、[PyPI](https://pypi.org/project/typeset-mcp/) 和 [GitHub Release](https://github.com/lhh010/typeset-mcp/releases/latest)。主分支可能领先于发布版本。
- `ccbe05e` 增加表头竖线诊断和内置数学符号编译测试。`0fdc4a1` 增加 CI 重试：只有所有未成功作业都因未获得执行器而取消且没有执行步骤时才重跑，最多三次尝试。
- 0.5.8 还包含自适应图片倍率一致性、编码图片路径、平衡分页候选报告、列内表格诊断顺序、全代码单元格表格识别，以及多语料基准重建工具。

## 版本沿革

| 版本 | 主要变化 |
|---|---|
| 0.4.x 至 0.5.0 | 内容感知列宽、旧进程报警、学术双栏、封面 A/B/C、编辑与印刷样式、分页优化、质量评分、长图拆分、手动分页和预览总览。 |
| 0.5.1 | 纳入 `59e6a39` 的自适应布局。改进带标签长图、共用图注、图片实际格式识别和学术标题换行。 |
| 0.5.2 | 学术宽表跨栏，修复粘贴的不换行空格。数学与 Mermaid 所需 Typst 包随发行包提供。 |
| 0.5.3 | 增加 `cjkSpacing`，改进 Windows 原生 Office 预览启动检查。 |
| 0.5.4 | 增加 `runningHeader`，调整长图切片利用率、经典样式页数预估和网络测试超时。 |
| 0.5.5 | 用 16 份真实文档校准估算，改进代码密集文档、长图切片边界及参考文献样式校验。 |
| 0.5.6 | 修正并排内容高度计算与页码误判为孤立标题的问题。 |
| 0.5.7 | 改进代码块底色和表格识别，随包提供的 mitex 升至 0.2.8。 |
| 0.5.8 | 表头数学竖线诊断、符号全量编译测试、CI 容量不足重试、自适应图片倍率、编码图片路径、平衡分页候选报告、列内表格诊断和全代码单元格表格识别；基准工具支持多语料。 |
| 0.5.9 | 增加本地图像分析、线图自适应放大、小字提示、短续表保护和排版建议。PDF 评分升级到 `layout-v2`。 |

## 开发和验证

工作区新增 `create_detail_views`，可将成品 PDF 中触发 `IMAGE_TEXT_SMALL` 的位图区域放大为独立图册。实现见 `details.py`，与审计共用 `quality.RasterInspector`。查看 `skipped` 及 `nextBatch`，图册使用自己的指纹发布。5 份脱敏 PDF 的本地验证记录见 `../field-test/codex/check-059/results.md`。

图册提交为 `fd4ef7e`。此后的均衡分页增加可选的第四轮 `relaxed`，查看 `pagination.refinedFrom`、`selectedPages` 以及各候选的 `sparsePages` 和 `sparseDepths`。Windows Python 3.13 下通过 329 项测试。5 份脱敏报告共 86 页，游戏引擎报告仍为 34 页，评分从 88 升至 91。记录见 `../field-test/codex/check-060/results.md`。

逐页索引见 `examples/page-index.md`。默认关闭，设 `pageIndex: true` 即可在正文定稿后追加索引。用 `indexSummaries`、`indexBacklinks` 分别控制梗概和回跳。按原 PDF 物理页码填写 `pageSummaries` 可覆盖本地摘句。见 `pageindex.py`、`data/pageindex.typ` 和 `tests/test_pageindex.py`。两份脱敏样本的 92 个新增链接已验证，记录见 `../field-test/codex/check-061/results.md`。

使用 Python 3.12 或更高版本。在仓库目录运行以下命令。依赖范围以 `pyproject.toml` 和 `uv.lock` 为准。

```powershell
uv sync
uv run python -X utf8 -m unittest discover -s tests
```

0.5.9 开发期间在 Windows、Python 3.13 下通过 322 项测试。5 份脱敏报告共 86 页，73 张图均已嵌入，未发现审计错误或页面越界。图中文字的笔画高度由像素特征估计，需结合实际页面判断。新旧评分规则不同，分数不宜直接比较。

- 图像布局从 `gallery.py` 和 `mdconvert.py` 入手，同步检查 `measure.py`、`pageestimate.py` 和项目构建入口 `project.py`。用 `tests/test_layout_options.py` 比较计划尺寸和 PDF 中的实际边界。
- 表格相关问题分别检查 `mdlint.py` 的输入诊断、`tablewidth.py` 的列宽以及 `audit.py` 的成品检查。估算回归见 `tests/test_page_estimate_bias.py`。
- 用户要求“推送”时，核对提交范围、远端和 CI。另有明确发版要求时，再同步版本、检查构建产物并创建 GitHub Release。发布 Release 会触发 `.github/workflows/publish.yml` 上传至 PyPI。

## MCP 接入和实测

Codex 的 stdio 配置在 `~/.codex/config.toml`，具体参数见 [接入说明](docs/client-setup.md)。本地 stdio 使用仓库虚拟环境，工作区根目录设在仓库的上一级，便于访问同级的实测目录。

1. 调用 `mcp__typeset__list_guides`，应能看到 `workflow` 和 `authoring`。用 `read_guide` 读取这两篇指南。检查回执里的 `server.stale`、`loadedCode` 与 `diskCode`。若 `server.stale` 为 `true`，重启服务后复查。若为 `null`，版本核验未完成。同版本的不同提交也可能需要重启。
2. 编写 Markdown，先 `validate_document`，再 `measure_document`。根据 `estimatedPages`、表格行数与高度、图片尺寸和风险提示调整输入。最终页数以 PDF 为准。
3. `typeset_document` 后执行 `audit_document`。修复错误并重跑，按实际阅读影响处理建议。用 `render_pages` 和 `view_image` 查看页面，特别注意图文分离、图注、跨页表头与页脚。用 `contact_sheet=true` 快速浏览，全量检查时继续处理 `unrenderedPages`。
4. 确认后用 `publish_document` 发布，将编译回执的 `fingerprint` 填入 `expected_fingerprint`，并设 `remove_source=true` 清理构建草稿。保留可编辑的 Markdown 和配图。

## 已确认的排版偏好

- 报告默认使用正式封面 A，可选 B、C。论文用 `academic`，幻灯片用 `beamer`。手写编号可设 `headingNumbering: false`。全部选项见 [README](README.md) 和 [写作指南](src/typeset_mcp/data/guides/authoring.md)。
- 默认 `imageLayout: adaptive`。同倍率的终端截图应保留一致的像素缩放比例。单栏普通结构图根据相邻正文采用正文区高度 55% 至 65% 的上限。页底最多再缩小 15%，空间仍不足时整组换页。手动尺寸优先，幻灯片与学术栏有独立规则。
- 连续 2 至 4 张图可共用图注。前几张留空替代文本，最后一张写图注和标签。独立编号的图各自加标签。需要旧版逐图布局时用 `single`。长截图可选 `longImages: split`，手动分页用独立段落 `::: pagebreak`。

## 历史回归案例与隐私

下列路径相对工作区根目录。页数是历史产物记录，字体、内容或规则变化后需重新核对。

| 案例 | 本地位置 | 当时的验证结果 |
|---|---|---|
| 实验报告 | `field-test/codex/report/experiment-report-final.pdf` | 13 页，核对 16 张截图、表格嵌图和跨页表头。 |
| 教学幻灯片 | `field-test/codex/slides/lab-session-final.pdf` | 14 页，核对 16∶9 高度、密度和页码。 |
| 已迁移论文 | `field-test/codex/paper/acl-paper-final.pdf` | 25 页，使用已有 Markdown 复编，跳过 LaTeX 迁移。 |
| 混排估算 | `field-test/codex/page-estimates/results.md` | 5 份合成结构样本的平均绝对误差从 2.4 页降到 0.6 页。此结果仅适用于该轮样本。 |
| 语义脱敏样本 | `field-test/codex/page-estimates/semantic/` | 5 份报告。游戏引擎报告保留 32 张图，39 页缩至 35 页，原来占三页的四张示例图集中到第 32 页。 |

复测前三项时，输入分别为 `field-test/round2/lab/experiment-report.md`（含同目录的 `images/`）、`field-test/round2/deck/lab-requirements.md`（原目标为 12 至 15 页，配 2 至 4 张截图）和 `field-test/round2/paper/acl-paper.md`。请在新目录中复测，保留历史产物以便对比。

早期回归点包括中文图片路径、`~`、`@` 和 `_` 转义、无引号的 YAML 日期、仅有二级标题的文档、Mermaid 样式和换行、混排空格、嵌图表格和超宽截图。复用早期实测报告格式时，记录产物路径与页数、最清晰和最难理解的工具回执原文、最有用的指南原句、错误与重跑次数，并给出 3 条具体建议。

原始资料只读。默认采用语义级脱敏，保留技术正文、代码、数据和图注，处理姓名、学号、联系方式、账号、密钥、个人路径、私有链接和其他身份线索。截图要检查可见内容与元数据，无法确认安全时隐去图片并保留图注。合成占位样本仅用于结构测试。原件、实测副本、脱敏映射和导出包留在本地，不随项目提交。
