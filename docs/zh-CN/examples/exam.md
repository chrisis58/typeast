---
title: 一套题库生成三种 Word 版式
description: 对照算术试卷的标准版、大字版和教师答案。36 道题保留相同的题号和分值，按读者需要调整作答空间和分页。
---

# 一套题库生成三种 Word 版式

对照[标准版第 10 页][exam-standard-pdf]和[大字版第 11 页][exam-large-pdf]的第 20 题。标准版把竖式方格排在第 19 题下方，大字版为同一道乘法题留出整页。[教师答案][exam-key-pdf]则用一行列出算式、结果和 2 分的分值。

<!-- @include: @/.vitepress/exam.inc#preview -->

预览依次展示标准版竖式方格、大字版分数题和教师答案的第 2 页。打开 DOCX 可以直接编辑作答区的 Word 表格和分数题中的原生公式。

## 按读者需要安排页面

[入口文件][exam-entry]只引入一次包含 36 道题的题库。下面是[第 20 题][exam-questions]的全部原稿。

<!-- @include: @/.vitepress/exam.inc#exam-questions -->

| 配置 | 页面安排 | 可编辑文件 | Word 导出结果 |
| --- | --- | --- | --- |
| `standard` | 每页最多安排三道题 | [标准版 DOCX][exam-standard-docx] | [20 页 PDF][exam-standard-pdf] |
| `large` | 四道带 `.method` 的题各占一页 | [大字版 DOCX][exam-large-docx] | [24 页 PDF][exam-large-pdf] |
| `answers` | 两张表各列 18 道题的答案 | [教师答案 DOCX][exam-key-docx] | [2 页 PDF][exam-key-pdf] |

[各版配置][exam-defaults]用 `page-ends` 列出每页最后一道题的题号。第 20 题附近，标准版在第 18、20 题后换页，大字版在第 19、20 题后换页。[`paper` Hook][exam-plan] 在 `post-parse` 阶段核对分页、题目标识和 40 分的总分，并标记每页的第一道题。

[`transform::typeset-question`][exam-write] 把题号、分值和版本写入当前题目的 `ctx.local`。生成学生用卷时，`write::answer-space` 据此排出竖式方格或答题线。两种学生用卷都用内外侧镜像页边距预留装订空间，[`layout::booklet`][exam-layout] 将页码放在页面外侧。

## 学生用卷可以独立生成

只有 `answers` 配置读取[答案文件][exam-answers]，并将其登记为快照依赖。即使移走该文件，两种学生用卷仍能构建。[测试][exam-tests]从 Word 表格中读回算式和答案，逐题验算。公开仓库中包含答案，发放练习卷时只需分享对应的学生用卷。

## 生成三个版本

<!-- @include: @/.vitepress/exam.inc#versions -->

使用 Git、[uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本。三个版本会在 `output/` 中分别生成 DOCX。

```sh
<!-- @include: @/.vitepress/exam.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/main.md --profile large
uv run --locked typeast publish manuscript/main.md --profile answers
```

如需导出 PDF 或逐页核对复排稿与原卷，参见[工作区指南][exam-guide-zh]。

本例根据英国 2024 年 KS2 算术试卷独立复排，供练习使用。正式评分请查阅[原卷、评分细则与修订说明][exam-notice]。

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/exam.inc#links -->
