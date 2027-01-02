<p align="center">
  <img src="docs/public/logo.svg" width="96" alt="Typeast logo" />
</p>

<h1 align="center">Type·ast</h1>

<p align="center">
  用 Markdown 写作，让可复用的 Python 规则负责排版，生成可编辑的 Word 文档。
</p>

<p align="center">
  <a href="https://pypi.org/project/typeast/"><img src="https://img.shields.io/pypi/v/typeast?include_prereleases" alt="PyPI version" /></a>
  <a href="https://pypi.org/project/typeast/"><img src="https://img.shields.io/pypi/pyversions/typeast" alt="Python versions" /></a>
  <a href="https://github.com/chrisis58/typeast/blob/main/LICENSE"><img src="https://img.shields.io/github/license/chrisis58/typeast" alt="License" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/"><img src="https://img.shields.io/github/actions/workflow/status/chrisis58/typeast/docs.yml?label=docs" alt="Docs status" /></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <strong>简体中文</strong> ·
  <a href="https://chrisis58.github.io/typeast/zh-CN/">在线文档站</a>
</p>

---

> **Typeast 目前处于 Alpha 阶段。** 部分 API 可能发生破坏性变更。文档默认只维护最新版本。如需协助，请通过 [GitHub Issues](https://github.com/chrisis58/typeast/issues) 联系维护者。

![解析器将 Markdown 转为 Pandoc AST，渲染器生成 DOCX 读书卡片。解析前后和渲染前后均可接入 Hook。](docs/public/images/markdown-to-docx.zh-CN.svg)

读书卡片的正文只有 `**沙丘**`。Transform 规则加上“本周共读”，Write 规则设置提示语样式，Layout 规则将“读书会”写入页眉。

[运行示例](https://chrisis58.github.io/typeast/zh-CN/extending/architecture#reading-card) · [查看管线与扩展点](https://chrisis58.github.io/typeast/zh-CN/extending/architecture#five-stage-pipeline) · [渲染器](https://chrisis58.github.io/typeast/zh-CN/extending/renderer)

## 快速开始

准备好 Python 3.10+ 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)，在空目录中运行以下命令。

```sh
uvx typeast init . --lang zh-CN
uv run typeast publish manuscript/main.md
```

打开 `output/main.docx` 查看成品。修改 `manuscript/chapters/overview.md` 后，重新运行第二条命令即可更新文档。也可以把 `publish` 换成 [`parse`](https://chrisis58.github.io/typeast/zh-CN/reference/cli#parse) 快速检查原稿或导出 Pandoc JSON，换成 `render` 则可生成中间 DOCX。

[Conda、venv 和 Poetry 用法](https://chrisis58.github.io/typeast/zh-CN/guide/getting-started) · [选择工作区模板](https://chrisis58.github.io/typeast/zh-CN/guide/workspace-and-config#starters)

## [使用案例](https://chrisis58.github.io/typeast/zh-CN/examples/)

[五个示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc)都锁定 PyPI 的 [Typeast 0.2.0a13](https://pypi.org/project/typeast/0.2.0a13/)。

### 期刊论文

[六页期刊论文](https://chrisis58.github.io/typeast/zh-CN/examples/article)中的公式居中、编号靠右，CSV 数据排成三线表。交稿后，编辑仍可在 Word 里直接修改公式和单元格。

<p align="center">
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-1.png" alt="论文首页与期刊侧栏" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-4.png" alt="三个带编号的公式" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-5.png" alt="曲线图与结果表" /></a>
</p>

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.docx) · [预览 PDF](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pdf) · [构建摘要](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pipeline.md)

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动说明](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/NOTICE.md)

### 社区图书馆投标文件

[投标文件](https://chrisis58.github.io/typeast/zh-CN/examples/tender)的合订本和技术册共用同一套章节。拆册后，第 6.1 条变成第 1.1 条，逐项响应表中的编号和链接随之更新。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/docx/Library-Bid.docx) · [预览 PDF](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/Library-Bid.pdf) · [查看逐项响应表](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/pages/matrix.png)

### PackBox Studio 使用手册

[使用手册](https://chrisis58.github.io/typeast/zh-CN/examples/manual)从同一份 Markdown 生成两种版式。切换到印刷版，纸盒折叠图和图注就会一起移到下一页，无需为这幅图手动插入分页符。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-User-Manual.docx) · [Word 版 PDF，30 页](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-User-Manual.pdf) · [印刷版 PDF，31 页](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-Print.pdf) · [来源与 MIT 许可](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/NOTICE.md)

### 统计月报

[实际工资月报](https://chrisis58.github.io/typeast/zh-CN/examples/report)从同一份数据生成首段、柱状图和统计表。选中 Word 图表就能打开内嵌工作表，核对各月数值。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report) · [六月 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-06.docx) · [六月 PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-06.pdf) · [五月 PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-05.pdf) · [数据来源](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/NOTICE.md)

### 考试试卷

[算术试卷](https://chrisis58.github.io/typeast/zh-CN/examples/exam)用同一套题库生成标准卷、大字卷和教师答案。第 20 题在标准卷中配有竖式方格，切换到大字版后独占一页。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam) · [标准版 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024.docx) · [大字版 PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024-Large.pdf) · [教师答案 PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024-Key.pdf) · [来源与许可](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/NOTICE.md)

## 相关指南

[什么是 Typeast](https://chrisis58.github.io/typeast/zh-CN/guide/what-is-typeast) · [组合章节](https://chrisis58.github.io/typeast/zh-CN/guide/writing-and-composition) · [复用 YAML 预设](https://chrisis58.github.io/typeast/zh-CN/guide/workspace-and-config#package-presets) · [开发插件](https://chrisis58.github.io/typeast/zh-CN/extending/plugin-tutorial)

**Agent Native** — 查阅 [AI Agent 协作指南](https://chrisis58.github.io/typeast/zh-CN/guide/working-with-agents)、[文档索引](https://chrisis58.github.io/typeast/zh-CN/llms.txt)或[完整文档](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)，运行 `typeast parse manuscript/main.md --json` 检查原稿。作者可以[在 Word 中审阅改动](https://chrisis58.github.io/typeast/zh-CN/builtins/git-review)。

## 参与贡献

[设计原则](https://chrisis58.github.io/typeast/zh-CN/contributing/design-principles) · [贡献指南](CONTRIBUTING.zh-CN.md)

## 许可证

采用 [Apache License 2.0](LICENSE)（[Copyright 2026 Typeast Contributors](NOTICE)）。第三方依赖遵循各自许可证；分发随 `pypandoc-binary` 附带的 [Pandoc](https://pandoc.org/) 时需遵守其 GPL 条款。
