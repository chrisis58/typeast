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

同一个插件用 Markdown 和 CSV 排版这篇论文和一份[单页数学短稿][brief-pdf]。论文还用 BibTeX 管理文献。点开第 4 页看编号公式，第 5 页看曲线图和结果表。下载 DOCX 后，可在 Word 中直接编辑公式和表格。

<!-- @include: @/.vitepress/article.inc#preview -->

[完整案例](./examples/article) · [DOCX][paper-docx] · [PDF][paper-pdf] · [全部示例](./examples/)

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动][notice]

<!-- @include: @/.vitepress/article.inc#links -->

## 社区图书馆投标文件示例

同一套稿件生成 26 页合订本、商务报价册和不含报价的技术响应册。点开第 5 页查看分项报价，第 10 页查看跨馆还书的交接流程。切换分册时，20 项需求的响应链接会随章号更新。

<!-- @include: @/.vitepress/tender.inc#preview -->

[构建三份文件](./examples/tender) · [合订本 DOCX][Bid-docx] · [合订本 PDF][Bid-pdf] · [逐项响应表][matrix]

项目、机构和报价均为虚构。原稿、插图和代码采用 [MIT 许可证][tender-license]。

<!-- @include: @/.vitepress/tender.inc#links -->

## 软件使用手册示例

PackBox Studio 使用手册包含九张带图注的插图和 16 张可编辑表格。对照两版 PDF 的第 22 页，看看印刷版如何让纸盒折叠图和图注排在同一页。

<!-- @include: @/.vitepress/manual.inc#preview -->

[构建手册](./examples/manual) · [DOCX][manual-docx] · [Word 版 PDF，30 页][manual-pdf] · [印刷版 PDF，31 页][manual-print]

原手册和插图由 sbarrak 创作。[来源与 MIT 许可][manual-notice]

<!-- @include: @/.vitepress/manual.inc#links -->
