# 题目 4 · MCP 工具错误返回契约

课程基线为 `31f07cf961277fa33d7123c2c43691a6d5408c77`。问题来自 `7aa504a` 的两个修复。目录输入触发文件读取异常，缺失 PDF 触发渲染的领域异常。两者都经 stdio 从客户端观察。检查脚本对指定提交导出的 src 启动独立服务，因此能用同一检查器比较历史版本。依赖使用当前课程环境的 uv.lock。

在仓库根目录运行：

```sh
uv sync --locked --python 3.13
uv run python course/probe.py --base e37622f --head e37622f --output .tmp/before.json
uv run python course/probe.py --base e37622f --head 7aa504a --output .tmp/after.json
```

第一条探针命令预计返回非零。检查两份 JSON 的 cases 和 response_text。PR 工作流保存当前目标 SHA 的检查报告，Agent 及人工结论需另行记录。审查时使用 [规则 v1](review.md)。已知兼容性边界是某次变更新增更精确的领域错误码，此时需复核契约及预期标签。

三人分工为行为需求与复现、Agent 审查、CI 与评测。正式实验前由组员交叉标注至少 12 个独立变更，各 6 个应通过和应阻断，其中各 2 个作为留出样例，仅在冻结后开启。基线流程采用冻结时已有测试与实际审查步骤。改进流程增加本检查及 Agent 审查。两组在同一批提交、依赖和资源下运行，比较漏放、误阻、中位耗时和人工复核比例。两条历史探针用于开发复现，本身不构成 12 个独立变更。
