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
      text: 查看期刊论文案例
      link: /zh-CN/guide/article-example
    - theme: alt
      text: 开发插件
      link: /zh-CN/extending/plugin-tutorial

features:
  - title: 纯文本写作，交付原生 Word
    details: 用纯文本维护各章原稿，协作者可以直接在 Word 中编辑正文、公式与表格。
  - title: 可复用样式与分节版式
    details: 在 YAML 预设中维护纸张、中英文字体、三线表、动态页眉和页码格式，让多个章节共用一套样式。
  - title: 章节组合与构建配置
    details: 用 .compose 链接编排章节顺序。为草稿和审阅稿定义不同配置，再用 --profile 选择。
  - title: 面向 Git 与 AI Agent 协作
    details: 用 parse --json 检查改动，运行 inspect pipeline 预览规则匹配，再用 git-review 在 Word 中审阅差异。
  - title: 跨平台构建，按需接入桌面 Word
    details: 使用随包提供的 Pandoc 生成 DOCX。需要刷新域、检查分页或导出 PDF 时，可接入 Windows 桌面 Word。
  - title: 可扩展的 Python 插件体系
    details: 用类 CSS 选择器匹配 Pandoc 节点，通过 Python 规则转换 AST、调整原生 Word 对象和设置分节版式。
---

## 六页期刊论文示例

同一个插件用 Markdown 和 CSV 排版这篇论文和一份[单页数学短稿][brief-pdf]。论文还用 BibTeX 管理文献。点开第 4 页看编号公式，第 5 页看曲线图和结果表。下载 DOCX 后，可在 Word 中直接编辑公式和表格。

<!-- @include: @/.vitepress/article.inc#preview -->

[完整案例](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [全部示例][examples]

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动][notice]

<!-- @include: @/.vitepress/article.inc#links -->
