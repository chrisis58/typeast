---
title: 使用案例
description: 对比期刊论文、数学短稿、分册投标文件和软件使用手册的 Word 成品，选择一份原稿动手修改。
featuredOnly: true
---

# 使用案例

按想尝试的写作任务选择案例。每篇指南都提供与预览对应的源码版本、可编辑的 DOCX 和桌面 Word 导出的 PDF。

| 想尝试的功能 | 推荐案例 | 第一次动手 |
| --- | --- | --- |
| 公式编号、文献引用 | [期刊论文](./article) | 修改一节正文，重新生成六页论文。 |
| 用 CSV 生成表格 | [单页数学短稿](./article#改一行数据) | 追加一行数据，比较两张表格的变化。 |
| 用同一套章节生成不同分册 | [社区图书馆投标文件](./tender) | 修改一项单价，核对三处总价。 |
| 让插图与图注同页 | [PackBox Studio 使用手册](./manual) | 修改图注，核对图片的替代文字。 |

## 期刊论文与数学短稿

对照[论文 PDF][paper-pdf] 和[短稿 PDF][brief-pdf]，可以看到同一个插件如何排版两份稿件。论文带有期刊侧栏和参考文献。想先试试表格渲染，可以从短稿开始。

<!-- @include: @/.vitepress/article.inc#preview -->

[构建两份文档](./article) · [论文 DOCX][paper-docx] · [短稿 DOCX][brief-docx] · [来源与署名][notice]

## 社区图书馆投标文件

[26 页合订本][Bid-pdf]包含商务和技术两部分。打开 PDF 第 25 页的[逐项响应表][matrix]，点击条款编号即可跳到对应正文。项目和机构均为虚构。

<!-- @include: @/.vitepress/tender.inc#preview -->

[构建三份文件](./tender) · [合订本 DOCX][Bid-docx] · [商务册 PDF][Price-pdf] · [技术册 PDF][Technical-pdf] · [MIT 许可证][tender-license]

## PackBox Studio 使用手册

这本图文手册包含 42 个连续编号的操作步骤。对照 [Word 版 PDF][manual-pdf] 第 8 页，在原稿里单独修改界面图的图注，保留图片的替代文字。再对照[印刷版 PDF][manual-print]，看看第 21 至 22 页的纸盒折叠图如何分页。

<!-- @include: @/.vitepress/manual.inc#preview -->

[构建手册](./manual) · [可编辑 DOCX][manual-docx] · [Word 版 PDF][manual-pdf] · [印刷版 PDF][manual-print] · [来源与 MIT 许可][manual-notice]

<!-- @include: @/.vitepress/article.inc#links -->
<!-- @include: @/.vitepress/tender.inc#links -->
<!-- @include: @/.vitepress/manual.inc#links -->
