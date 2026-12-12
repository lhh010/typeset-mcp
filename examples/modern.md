---
title: 技术文档排版速查
theme: minimal
style: modern
accent: teal
headingNumbering: false
footer: typeset-mcp  /  排版速查
lang: zh
---

# 技术文档排版速查

在 Markdown 文件开头设置 `style: modern` 和 `accent: teal`，即可使用本页的字号、配色和表格样式。把这两项写进 `typeset.yaml`，同一目录下的文档就能共用设置。

## 按用途选择版式

| 用途 | theme | 排版效果 |
|---|---|---|
| 项目报告 | `report` | 独立封面、可点击目录和正文页码 |
| 教学演示 | `beamer` | 16∶9 画面，每个二级标题开启一页 |
| 课程作业 | `homework` | 首行放标题和姓名，紧接题目 |
| 单页速查 | `minimal` | 直接从正文开始 |

> [!TIP]
> 短报告只需要封面和正文时，加上 `outline: false`。如果还要省去独立封面，改用 `cover: minimal`。

## 把关键信息放在读者需要的地方

用 Markdown 引用块标出容易漏掉的条件。下面的写法会生成一条带标签的提醒。

```markdown
> [!WARNING]
> 发布前检查表格续页，确认表头重复、最后一行完整。
```

> [!WARNING]
> 发布前检查表格续页，确认表头重复、最后一行完整。

另外三种标记是 `[!NOTE]`、`[!IMPORTANT]` 和 `[!CAUTION]`。普通引用仍保留原文。
