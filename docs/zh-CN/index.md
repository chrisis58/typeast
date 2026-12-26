---
layout: home

hero:
  name: Typeast
  text: 用 Markdown 构建正式可编辑 Word 文档
  tagline: 将多章节 Markdown 文稿组合为可直接交付的 DOCX 文档——内置样式管理、分节页眉页码、Git 差异审阅与可扩展 Python 插件体系。
  image:
    src: /logo.svg
    alt: Typeast logo
  actions:
    - theme: brand
      text: 快速开始
      link: /zh-CN/guide/getting-started
    - theme: alt
      text: 查看实际案例
      link: /zh-CN/guide/article-example
    - theme: alt
      text: 开发插件
      link: /zh-CN/extending/plugin-tutorial

features:
  - title: 正文与排版分离
    details: 作者专注于纯文本 Markdown 写作；纸张页边距、中英文字体、三线表、分节页眉和页码集中维护在 YAML 与可复用样式集中。
  - title: 多文件组合与构建 Profile
    details: 用 .compose 链接在 Markdown 正文中插入章节，通过 YAML include 与 provide/inject 共享配置，用 --profile 一键切换草稿、预览、交互与正式发布。
  - title: 面向 Git 与 AI 协作设计
    details: 纯文本章节天然适合版本控制与人类/Agent 协作；内置 git-review 可将工作树相对任意提交的改动以批注或删除线直接呈现在 Word 中。
  - title: 可扩展的五阶段管线
    details: 支持自定义 Parser、Pandoc AST 渲染器、原生 python-docx 节布局、六个生命周期 Hook 阶段以及 Windows 桌面 Word 自动化（域更新、目录分页与 PDF 导出）。
  - title: 机器可读的诊断与报告
    details: 预检、管线查询与包内帮助全面支持 --json 输出，返回稳定错误码、文件路径和字段提示，方便脚本、CI 与 AI Agent 精准定位问题。
  - title: 单一 Wheel，自带双语离线文档
    details: 一个 Python 发行包即可提供渲染引擎、工作区 CLI、内置扩展以及可通过 typeast inspect 离线查阅的中英双语帮助。
---

## 六页期刊论文示例

这篇论文由 Markdown 和 CSV 生成。点开第 4 页查看编号公式，第 5 页查看曲线图和结果表。下载 DOCX 后，可以在 Word 里直接编辑公式和表格。

<!-- @include: @/.vitepress/article.inc#preview -->

[完整案例](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [全部示例][examples]

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动][notice]

<!-- @include: @/.vitepress/article.inc#links -->
