---
title: 阅读一份长报告
lang: zh
theme: report
style: modern
accent: teal
outline: true
pageIndex: true
indexSummaries: true
indexBacklinks: true
pageSummaries:
  1: "封面。点击左上角的“逐页索引”，查看每一页的阅读提示。"
  2: "章节目录按主题组织，逐页索引按 PDF 的实际页码组织。"
  4: "三个开关可分别控制整份索引、每行的梗概和原文页上的返回入口。"
---

# 查找一页内容

点击左上角的“逐页索引”可直接回到列有本页的索引页。点击索引中的一行，即可跳到对应的原文页。

本例保留了章节目录。想找某一节的起点，可以使用第 2 页的目录。只记得某张表或某个实验结果时，可以浏览文末的逐页索引。

::: pagebreak

# 调整阅读方式

在 Markdown 文件开头修改以下开关。重新编译后，索引会使用新的实际页码。

| 设置 | 作用 |
|---|---|
| `pageIndex: true` | 在文末增加逐页索引。改为 `false` 即可关闭。 |
| `indexSummaries: false` | 保留每行的页码与标题，隐藏梗概。 |
| `indexBacklinks: false` | 隐藏原文页面上的返回入口，保留从索引到原文的跳转。 |

::: pagebreak

# 修改某页梗概

在 `pageSummaries` 下写入页码和短句，即可替换该页的自动摘句。未指定的页面仍然使用自动摘句。

页码从 1 开始计算，包含封面和章节目录。正文增删后，记得核对自定义梗概是否仍与对应页匹配。
