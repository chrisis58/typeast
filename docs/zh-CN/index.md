---
layout: home

hero:
  name: Typeast
  text: 用 Markdown 写作，交付可编辑的 Word
  tagline: 将多章节 Markdown 文稿构建为可直接交付的 DOCX 文档——复用样式与预设、自动编号引用、在 Word 中审阅 Git 差异，并按需通过 Python 插件扩展。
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
    details: 用干净的 Markdown 专注写作，输出原生 DOCX 文档，协作者和审阅者可以直接在 Word 中修改正文、公式与表格。
  - title: 可复用样式与分节版式
    details: 将纸张、中英文字体、三线表、动态页眉与罗马/阿拉伯数字页码集中维护在 YAML 预设中——改一处样式即覆盖全篇。
  - title: 多文件组合与一键切换场景
    details: 用 .compose 链接自由编排章节顺序，用 --profile 在快速草稿、交互预览和正式发布之间一键切换。
  - title: 面向 Git 与 AI Agent 协作
    details: 纯文本原稿、可复现构建、机器可读的 --json 诊断，配合 Word 批注式 Git 差异审阅，让人与 Agent 各司其职。
  - title: 跨平台构建，按需接入桌面 Word
    details: 内置 Pandoc，无 Word 环境即可跨平台生成 DOCX；仅在需要自动刷新目录域、精细分页或导出 PDF 时接入 Windows 桌面 Word。
  - title: 可扩展的 Python 插件体系
    details: 用类 CSS 选择器匹配 Pandoc 节点，通过 Python 规则转换 AST、调整原生 Word 对象和设置分节版式。
---

## 六页期刊论文示例

这篇论文由 Markdown、BibTeX 和 CSV 生成。点开第 4 页查看编号公式，第 5 页查看曲线图和结果表；下载 DOCX 后，可在 Word 中直接编辑公式与表格。

<!-- @include: @/.vitepress/article.inc#preview -->

[完整案例](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [全部示例][examples]

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动][notice]

<!-- @include: @/.vitepress/article.inc#links -->
