---
title: 统计月报中的可编辑图表
description: 同一个观测值如何同时写入摘要、Word 图表和统计表，两期月报又如何保留各自发布时的数据。
---

# 统计月报中的可编辑图表

打开[六月月报][report-06-pdf]，首段写着实际平均时薪**环比下降 0.1%**，图 1 最后一根柱子落在零线下方，第 3 页表 A-1 也列出了这次降幅。[月报插件][report-issue]从同一项观测值生成这三处内容。

<!-- @include: @/.vitepress/report.inc#preview -->

预览依次展示六月月报的图 1、统计表 A-2 和双栏技术说明。打开[可编辑的 DOCX][report-06-docx]，选中图表，点击**编辑数据**即可查看内嵌工作表。

## 一个数字如何进入正文、图表和表格

[六月数据文件][report-june-data]中的 `all.monthly.real_hourly` 保存了 13 个月的观测值。最后一个数字就是六月的环比变化。

<!-- @include: @/.vitepress/report.inc#report-june-data -->

1. **填入当期数据。** [Markdown 入口][report-entry]用 `[all.hourly]{.value}` 标记正文中描述变化的短语。`earnings` 在 `post-parse` 阶段填入短语、生成表格，并用 `ctx.resources.add()` 登记当期数据文件，供[快照恢复时核对](../reference/python-api#restore-parse)。
2. **保留图表的可编辑性。** [`transform::trend`][report-chart] 从 Pandoc 表格读取观测值，存入当前图表的 `ctx.local`。`write::trend` 用这组数值创建 Word 原生图表和内嵌工作表。生成 DOCX 无需安装 Excel。
3. **统一数值对齐方式。** [表格规则][report-native]分别为行名和数值应用 `Statistical Label` 和 `Statistical Value`。在 Word 中调整这两个样式的点引导符或小数点制表位，两张统计表会一起更新。

在 Word 中修改内嵌工作表，只会改变对应的图表。要让正文、图表和表格同时更新，可以在工作区副本中修改当期数据，再重新构建。

## 保留每期发布时的数据

五月月报公布的五月实际平均周薪为 **387.74 美元**，六月月报将同一个月的数值修订为 **387.53 美元**。每期各有一份数据文件，重新生成五月月报时仍能保留当时公布的数字。

| 统计期 | 观测值 | 可编辑月报 | Word 导出结果 |
| --- | --- | --- | --- |
| 2025 年 6 月 | [六月数据][report-june-data] | [DOCX][report-06-docx] | [5 页 PDF][report-06-pdf] |
| 2025 年 5 月 | [五月数据][report-may-data] | [DOCX][report-05-docx] | [5 页 PDF][report-05-pdf] |

入口默认读取六月数据。[`may` 配置][report-defaults]替换数据文件和输出文件名，继续使用同一份原稿和页面样式。

<!-- @include: @/.vitepress/report.inc#report-defaults -->

两期月报均为独立复排，依据美国劳工统计局归档的 *Real Earnings*，从观测值重建图表，略去官方标志。[来源与复用说明][report-notice]

## 生成两期月报

<!-- @include: @/.vitepress/report.inc#versions -->

使用 Git、[uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本。两份 DOCX 都保存在 `output/` 中。

```sh
<!-- @include: @/.vitepress/report.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/main.md --profile may
```

[工作区指南][report-guide-zh]还提供了使用桌面 Word 导出 PDF 和核对原版的命令。

<!-- @include: @/.vitepress/report.inc#links -->
