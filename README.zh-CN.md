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

### 期刊论文

[六页期刊论文](https://chrisis58.github.io/typeast/zh-CN/examples/article)由 Markdown 章节、图片、BibTeX 和 CSV 生成。下载 DOCX 后，可以在 Word 里直接修改公式和结果表。

<p align="center">
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-1.png" alt="论文首页与期刊侧栏" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-4.png" alt="三个带编号的公式" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-5.png" alt="曲线图与结果表" /></a>
</p>

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/article-v0.3.0/article) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/MocoExtendProblem.docx) · [预览 PDF](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/MocoExtendProblem.pdf) · [构建摘要](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/MocoExtendProblem.pipeline.md)

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动说明](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/NOTICE.md)

### 社区图书馆投标文件

[投标文件示例](https://chrisis58.github.io/typeast/zh-CN/examples/tender)从同一套稿件生成 26 页合订本、商务报价册和不含报价的技术响应册。试改一项培训单价，核对三处总价如何同步更新。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/docx/Library-Bid.docx) · [预览 PDF](https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/Library-Bid.pdf) · [查看逐项响应表](https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/pages/matrix.png)

### PackBox Studio 使用手册

[使用手册示例](https://chrisis58.github.io/typeast/zh-CN/examples/manual)从一份 Markdown 和九张插图生成两种版式。试着单独修改图注，保留图片的替代文字，再看印刷版如何让插图和图注同页。

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-User-Manual.docx) · [Word 版 PDF，30 页](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-User-Manual.pdf) · [印刷版 PDF，31 页](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-Print.pdf) · [来源与 MIT 许可](https://github.com/chrisis58/typeast-examples/blob/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/NOTICE.md)

## 相关指南

[什么是 Typeast](https://chrisis58.github.io/typeast/zh-CN/guide/what-is-typeast) · [组合章节](https://chrisis58.github.io/typeast/zh-CN/guide/writing-and-composition) · [复用 YAML 预设](https://chrisis58.github.io/typeast/zh-CN/guide/workspace-and-config#package-presets) · [开发插件](https://chrisis58.github.io/typeast/zh-CN/extending/plugin-tutorial)

**Agent Native** — 查阅 [AI Agent 协作指南](https://chrisis58.github.io/typeast/zh-CN/guide/working-with-agents)、[文档索引](https://chrisis58.github.io/typeast/zh-CN/llms.txt)或[完整文档](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)，运行 `typeast parse manuscript/main.md --json` 检查原稿。作者可以[在 Word 中审阅改动](https://chrisis58.github.io/typeast/zh-CN/builtins/git-review)。

## 参与贡献

[设计原则](https://chrisis58.github.io/typeast/zh-CN/contributing/design-principles) · [贡献指南](CONTRIBUTING.zh-CN.md)

## 许可证

采用 [Apache License 2.0](LICENSE)（[Copyright 2026 Typeast Contributors](NOTICE)）。第三方依赖遵循各自许可证；分发随 `pypandoc-binary` 附带的 [Pandoc](https://pandoc.org/) 时需遵守其 GPL 条款。
