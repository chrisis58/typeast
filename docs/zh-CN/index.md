---
layout: home

hero:
  name: Typeast
  text: 用 Markdown 写作，生成可编辑的 Word 文档
  tagline: 合并章节、复用样式、自动编号引用。在 Word 中审阅 Git 改动，也可以用 Python 编写排版规则。
  image:
    src: /logo.svg
    alt: Typeast logo
  actions:
    - theme: brand
      text: 快速开始
      link: /zh-CN/guide/getting-started
    - theme: alt
      text: 浏览使用案例
      link: /zh-CN/examples/
    - theme: alt
      text: 开发插件
      link: /zh-CN/extending/plugin-tutorial

features:
  - title: 纯文本写作，交付原生 Word
    details: 用纯文本维护各章原稿，协作者可以直接在 Word 中编辑正文、公式与表格。
  - title: 可复用样式与分节版式
    details: 在 YAML 预设中维护纸张、中英文字体、三线表、动态页眉和页码格式，让多个章节共用一套样式。
  - title: 章节组合与构建配置
    details: 用 .compose 链接调整章节顺序。切换构建配置，就能从同一份原稿生成草稿和审阅稿。
  - title: 面向 Git 与 AI Agent 协作
    details: 让 Agent 检查章节改动。作者可以在 Git 中逐行核对原稿，也可以在 Word 中审阅带有改动标记的副本。
  - title: 跨平台构建，按需接入桌面 Word
    details: 使用随包提供的 Pandoc 生成 DOCX。需要刷新域、检查分页或导出 PDF 时，可接入 Windows 桌面 Word。
  - title: 可扩展的 Python 插件体系
    details: 用 Python 插件把 CSV 数据排成三线表，或按学校和期刊的要求设置页眉与页码。多份原稿可以复用同一套规则。
---

## 六页期刊论文示例

第 4 页的三个公式居中，编号沿右边界对齐。第 5 页的结果表和[数学短稿][brief-pdf]中的两张表共用一套三线表规则。公式和表格都能在 Word 里直接编辑。

<!-- @include: @/.vitepress/article.inc#preview -->

[公式与表格排版](./examples/article) · [DOCX][paper-docx] · [PDF][paper-pdf] · [全部示例](./examples/)

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动][notice]

<!-- @include: @/.vitepress/article.inc#links -->

## 社区图书馆投标文件示例

同一套稿件生成 26 页合订本、商务报价册和不含报价的技术响应册。每册按实际收录的章节编号，逐项响应表中的 20 个链接都能跳回对应条款。

<!-- @include: @/.vitepress/tender.inc#preview -->

[分册与交叉引用](./examples/tender) · [合订本 DOCX][Bid-docx] · [合订本 PDF][Bid-pdf] · [逐项响应表][matrix]

项目、机构和报价均为虚构。原稿、插图和代码采用 [MIT 许可证][tender-license]。

<!-- @include: @/.vitepress/tender.inc#links -->

## 软件使用手册示例

PackBox Studio 使用手册有两种分页方式。Word 版第 21 页的折叠图与图注分居两页，印刷版让两者同在第 22 页。两版共用同一份 Markdown。

<!-- @include: @/.vitepress/manual.inc#preview -->

[图文分页与编号](./examples/manual) · [DOCX][manual-docx] · [Word 版 PDF，30 页][manual-pdf] · [印刷版 PDF，31 页][manual-print]

原手册和插图由 sbarrak 创作。[来源与 MIT 许可][manual-notice]

<!-- @include: @/.vitepress/manual.inc#links -->

## 图表可编辑的统计月报

六月《实际工资》月报的首段、图 1 和表 A-1 采用同一个环比变化值。图表内嵌了工作表，编辑可以直接在 Word 中核对每根柱子对应的数字。

<!-- @include: @/.vitepress/report.inc#preview -->

[从数据到 Word](./examples/report) · [六月 DOCX][report-06-docx] · [六月 PDF][report-06-pdf] · [五月 PDF][report-05-pdf] · [美国劳工统计局原稿与复排说明][report-notice]

<!-- @include: @/.vitepress/report.inc#links -->

## 一套算术题，三种版式

同一道乘法题在标准版中配有竖式方格，在大字版中独占一页，在教师答案中只占一行。三个版本的 36 道题都来自同一份 Markdown。

<!-- @include: @/.vitepress/exam.inc#preview -->

[题目与作答区排版](./examples/exam) · [标准版 DOCX][exam-standard-docx] · [大字版 PDF][exam-large-pdf] · [教师答案 PDF][exam-key-pdf] · [来源与许可][exam-notice]

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/exam.inc#links -->
