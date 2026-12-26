<p align="center">
  <img src="docs/public/logo.svg" width="96" alt="Typeast logo" />
</p>

<h1 align="center">Type·ast</h1>

<p align="center">
  可扩展的 Markdown 文档渲染与可配置 Word（<code>.docx</code>）构建引擎。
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

Typeast 将 Markdown 转为可编辑的 Word 文档。你可以用 `@parser` 自定义解析方式，用 `@renderer` 组织正文，用 `@layout` 设置页面布局。内置扩展也使用这些接口。

![Markdown 经 Pandoc AST 转为 DOCX。渲染器添加提示语，布局设置页眉。解析前后和渲染前后都可以接入 Hook。](docs/public/images/markdown-to-docx.zh-CN.svg)

这张读书卡片的 Markdown 正文只有 `**沙丘**`。自定义渲染器在书名前加上“本周共读”，内置布局再将“读书会”写入页眉。四个橙色圆点标出解析前后和渲染前后的 [Hook 接入点](https://chrisis58.github.io/typeast/zh-CN/extending/lifecycle-and-hooks#六阶段生命周期-hook)。

[运行这个示例](https://chrisis58.github.io/typeast/zh-CN/extending/architecture#reading-card) · [完整渲染管线与扩展点](https://chrisis58.github.io/typeast/zh-CN/extending/architecture#五阶段构建管线)

## 实际案例

[六页期刊论文](https://chrisis58.github.io/typeast/zh-CN/guide/article-example)由 Markdown 章节、图片、BibTeX 和 CSV 生成。下载 DOCX 后，可以在 Word 里直接修改公式和结果表。同一套插件还能排版一页数学短稿。

<p align="center">
  <a href="https://chrisis58.github.io/typeast/zh-CN/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-1.png" alt="论文首页与期刊侧栏" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-4.png" alt="三个带编号的公式" /></a>
  <a href="https://chrisis58.github.io/typeast/zh-CN/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-5.png" alt="曲线图与结果表" /></a>
</p>

[示例工作区](https://github.com/chrisis58/typeast-examples/tree/article-v0.1.0/article) · [下载 DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/MocoExtendProblem.docx) · [预览 PDF](https://github.com/chrisis58/typeast-examples/blob/article-v0.1.0/article/preview/MocoExtendProblem.pdf)

复排自 [JOSS 论文](https://doi.org/10.21105/joss.07110)，沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[署名与改动说明](https://github.com/chrisis58/typeast-examples/blob/article-v0.1.0/article/NOTICE.md)

## 核心特性

- **正文与排版分离** — 作者专注纯文本 Markdown 写作，纸张页边距、字体、三线表、分节页眉与页码集中维护在 YAML 与 Python `StyleSet` 中。
- **多文件组合与构建 Profile** — 用独立成段的 `[引言](intro.md){.compose}` 在正文中插入章节，通过 YAML `include` 和 `provide`/`inject` 共享配置，用 `--profile` 一键切换 `draft` / `preview` / `interactive` / `pdf`。
- **面向 Git 与 AI 协作** — 用 Git 管理 Markdown 源稿，用 `typeast check --json` 自动检查，并通过 `git-review` 在 Word 中审阅变更。发布时同步生成 `.build.json` 构建报告。
- **可扩展的渲染流程** — 用 Python 编写解析器、渲染器、布局和 Hook。在 Windows 上可安装 `typeast[word]` 启用桌面 Word 自动化。

## 快速开始

进入新项目目录后，推荐使用 [uv](https://docs.astral.sh/uv/) 初始化工作区并生成第一份 Word 文档。Typeast 已包含 Pandoc。以下命令需要 Typeast 0.2.0a3 或对应的开发版。通过本地源码运行或启用本地插件的步骤见[快速开始](https://chrisis58.github.io/typeast/zh-CN/guide/getting-started)。

```sh
uvx typeast init . --lang zh-CN
uv run typeast publish
```

也可以选择以下任一方式。

<details>
<summary>Conda</summary>

```sh
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

</details>

<details>
<summary>venv + pip</summary>

**Bash / Zsh**

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

**PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

</details>

<details>
<summary>Poetry 2</summary>

已有 `pyproject.toml` 时跳过 `poetry init -n`。如果项目已经依赖 Typeast，从第三条命令开始。

```sh
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init . --lang zh-CN
poetry run typeast publish
```

`init .` 在已有的 `pyproject.toml` 末尾追加 `[tool.typeast]`，保留依赖、注释和打包配置。要试用本地渲染器，给初始化命令加上 `--starter renderer`。Typeast 直接从 `src/` 加载插件，无需安装工作区包。

</details>

工作区模板在 `pyproject.toml` 的 `[tool.typeast]` 中设置 `entry = "manuscript/main.md"`。打开 `output/main.docx` 即可查看成品。单独构建某一章时直接传入对应的 Markdown 文件。共享样式和构建配置保留在 `manuscript/defaults.yml`。

发布前，运行 `uv run typeast inspect pipeline` 可查看文档顺序和计划执行的 Hook。`inspect`、`check`、`init` 和 `clean` 在交互终端使用 Rich，在管道中默认输出纯文本。`--format` 和 `--json` 的用法见[结果展示](https://chrisis58.github.io/typeast/zh-CN/reference/cli#结果展示)。

`publish`、`render` 和 `verify` 默认在交互终端实时显示进度。使用 `--progress plain` 查看逐行日志，或用 `--quiet` 仅保留结果与错误。详见[构建进度](https://chrisis58.github.io/typeast/zh-CN/reference/cli#构建进度)。

## 文档导航

完整的中英双语与全文搜索文档见 **[chrisis58.github.io/typeast/zh-CN/](https://chrisis58.github.io/typeast/zh-CN/)**：

- [什么是 Typeast](https://chrisis58.github.io/typeast/zh-CN/guide/what-is-typeast) · [快速开始](https://chrisis58.github.io/typeast/zh-CN/guide/getting-started)
- [工作区与推荐目录结构](https://chrisis58.github.io/typeast/zh-CN/guide/workspace-and-config) · [正文写作与多文件组合](https://chrisis58.github.io/typeast/zh-CN/guide/writing-and-composition) · [样式定义与页面布局](https://chrisis58.github.io/typeast/zh-CN/guide/styling-and-layout)
- [内置扩展](https://chrisis58.github.io/typeast/zh-CN/builtins/)（亦可本地离线运行 `typeast inspect renderers markdown --lang zh-CN` 查阅）
- [渲染管线与架构](https://chrisis58.github.io/typeast/zh-CN/extending/architecture) · [从零开发插件](https://chrisis58.github.io/typeast/zh-CN/extending/plugin-tutorial) · [生命周期 Hook 与打包](https://chrisis58.github.io/typeast/zh-CN/extending/lifecycle-and-hooks)
- [CLI 命令行参考](https://chrisis58.github.io/typeast/zh-CN/reference/cli) · [构建报告与诊断码](https://chrisis58.github.io/typeast/zh-CN/reference/build-report) · [DOCX 样式速查](https://chrisis58.github.io/typeast/zh-CN/reference/docx-options) · [Python API](https://chrisis58.github.io/typeast/zh-CN/reference/python-api)
- **面向 AI Agent**：[llms.txt](https://chrisis58.github.io/typeast/zh-CN/llms.txt)（精简索引）· [llms-full.txt](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)（完整纯 Markdown 文档包）

## 参与贡献

本地构建 wheel、运行测试套件与预览文档站，请参阅 [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)。

## 许可证

采用 [Apache License 2.0](LICENSE)（[Copyright 2026 Typeast Contributors](NOTICE)）。第三方依赖遵循各自许可证；分发随 `pypandoc-binary` 附带的 [Pandoc](https://pandoc.org/) 时需遵守其 GPL 条款。
