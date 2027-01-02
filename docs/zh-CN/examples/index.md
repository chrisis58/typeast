---
title: 使用案例
description: 从期刊论文、投标文件、使用手册、统计月报和试卷中，了解 Typeast 如何生成可编辑的 Word 文档。
featuredOnly: true
---

# 使用案例

每次生成 Word 文档时，Typeast 都会把工作区的排版规则应用到原稿上。PDF 展示最终版式，配套的 DOCX 保留了可直接编辑的公式、表格和插图。

## 期刊论文与数学短稿

- **公式居中，编号靠右。** [论文第 4 页][paper-pdf]的三个公式长短不一，中心对齐，编号沿正文右边界排成一列。每个公式都能在 Word 中直接编辑。
- **CSV 和 Markdown 共用三线表样式。** [数学短稿][brief-pdf]的表 1 来自 CSV，表 2 直接写在 Markdown 里。同一条规则为两张表绘制顶线、表头分隔线和底线。

<!-- @include: @/.vitepress/article.inc#preview -->

[查看排版原理](./article) · [论文 DOCX][paper-docx] · [短稿 DOCX][brief-docx] · [来源与署名][notice]

## 社区图书馆投标文件

- **拆成分册，引用跟着更新。** 同一段响应在[合订本][Bid-pdf]中是第 6.1 条，在[技术响应册][Technical-pdf]中是第 1.1 条。插件按各册的章节顺序重新编号。点击两份逐项响应表中 R01 行的条款号，都能跳到同一段正文。
- **宽表单独横排，页码连续。** 插件为[逐项响应表][matrix]单独分节。合订本第 24 页是纵向正文，接下来的两页改为横向，跨页时自动重复表头。

<!-- @include: @/.vitepress/tender.inc#preview -->

[查看分册原理](./tender) · [合订本 DOCX][Bid-docx] · [商务册 PDF][Price-pdf] · [技术册 PDF][Technical-pdf] · [MIT 许可证][tender-license]

项目和机构均为虚构。

## PackBox Studio 使用手册

- **图和图注一起翻页。** [Word 版][manual-pdf]的折叠图在第 21 页，图注在第 22 页。[印刷版][manual-print]调整插图段落样式，让图和图注一起排到第 22 页。
- **跨小节、跨页，步骤编号连续。** 手册插件让分散在各节的列表共用一套编号。Typeast 在导出 PDF 前让 Word 重新分页，两版都从第 1 步连续排到第 42 步。

<!-- @include: @/.vitepress/manual.inc#preview -->

[对照两种版式](./manual) · [可编辑 DOCX][manual-docx] · [Word 版 PDF][manual-pdf] · [印刷版 PDF][manual-print] · [来源与 MIT 许可][manual-notice]

## 实际工资统计月报

- **一个数值用于三处。** [六月月报][report-06-pdf]的首段、图 1 的最后一根柱子和表 A-1 共用一个环比变化值。打开 [DOCX][report-06-docx] 还能编辑图表内嵌的工作表。
- **往期数字保持原样。** 六月月报修订了部分五月数据。每期配置各自选择数据文件，因此重建[五月月报][report-05-pdf]仍能得到当时发布的数字。

<!-- @include: @/.vitepress/report.inc#preview -->

[追踪一个数字的去向](./report) · [六月 DOCX][report-06-docx] · [五月 DOCX][report-05-docx] · [美国劳工统计局原稿与复排说明][report-notice]

## 算术试卷

- **按需留出作答空间。** [标准版第 10 页][exam-standard-pdf]把第 20 题的乘法竖式排在一道分数题下方。[大字版][exam-large-pdf]把第 11 页整页留给这道乘法题。
- **答案单独生成。** 三个版本共用 36 道题，只有教师版读取答案文件，把算式、答案和分值排在同一行。

<!-- @include: @/.vitepress/exam.inc#preview -->

[对照三种版式](./exam) · [标准版 DOCX][exam-standard-docx] · [大字版 DOCX][exam-large-docx] · [教师答案 PDF][exam-key-pdf] · [来源与许可][exam-notice]

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/article.inc#links -->
<!-- @include: @/.vitepress/tender.inc#links -->
<!-- @include: @/.vitepress/manual.inc#links -->
<!-- @include: @/.vitepress/report.inc#links -->
<!-- @include: @/.vitepress/exam.inc#links -->
