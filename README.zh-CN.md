# Typeast

[English](README.md) · **简体中文** · [在线文档站](https://chrisis58.github.io/typeast/zh-CN/)

Typeast 是一个可扩展的 Markdown 文档渲染与可配置构建引擎，可将多章节 Markdown 文稿组合为可编辑的 Microsoft Word（`.docx`）文档，内置样式管理、分节页眉页码、Git 差异审阅与结构化构建报告（`.build.json`）。

一个 Python wheel 即可提供核心渲染引擎、工作区 CLI、内置扩展与双语离线帮助；应用专属模板、样式与业务规则由工作区插件提供。

## 核心特性

- **正文与排版分离** — 作者专注纯文本 Markdown 写作；纸张页边距、中英文字体、三线表、分节页眉和页码集中维护在 YAML 配置与 Python `StyleSet` 中。
- **多文件组合与构建 Profile** — 用 `composable-markdown` 按清单装配章节，通过 YAML `include` 和 `provide`/`inject` 共享参数，用 `--profile` 一键切换 `draft`、`preview`、`interactive`、`pdf` 等构建模式。
- **面向 Git 与 AI 协作设计** — 纯文本章节适合版本控制与人机协作；用 `typeast check --json` 获取机器可读诊断，用 `git-review` 将改动以批注或删除线直接呈现在 Word 中。
- **可扩展的五阶段管线** — 支持自定义解析器（`@parser`）、AST 渲染器（`@renderer`）、原生 Word 节布局（`@layout`）、六阶段生命周期 Hook（`@pre_parse` … `@post_publish`）与 Windows 桌面 Word 自动化。

![Typeast 渲染管线](src/typeast/docs/pipeline.zh-CN.svg)

## 子包结构

| 子包 | 职责 | 常用入口 |
| --- | --- | --- |
| [`typeast.engine`](src/typeast/engine/) | Markdown、Pandoc AST、DOCX 写出、扩展协议与执行记录 | `RenderEngine`、`renderer`、`post_parse`、`layout` |
| [`typeast.workspace`](src/typeast/workspace/) | 配置和插件加载、检查、渲染、发布、构建报告、Word 自动化与 CLI | `inspect_pipeline`、`check`、`render`、`publish` |
| [`typeast.builtins`](src/typeast/builtins/) | 内置解析器、渲染器、布局、Hook 与默认注册清单 | `RENDER_EXTENSIONS`、`WORKSPACE_EXTENSIONS`、`assemble` |

## 文档导航

推荐浏览支持全文搜索与中英切换的完整文档站：**[chrisis58.github.io/typeast/zh-CN/](https://chrisis58.github.io/typeast/zh-CN/)**（或本地运行 `pnpm --dir docs dev`），也可直接阅读仓库内的 Markdown 文档：

- **[文档站源码（`docs/`）](docs/)** — 使用指南、工作区配置、DOCX 样式速查、Python API 与自动同步的内置扩展说明。
- **[构建命令（CLI）](CLI.zh-CN.md)** — `inspect`、`check`、`render`、`publish`、`verify`、`clean` 与 `.build.json` 构建报告。
- **[扩展开发指南](EXTENDING.zh-CN.md)** — 从零实现提示段插件，演示工作区注册、发布校验、文档组合与动态页眉。
- **[核心渲染引擎概览](src/typeast/README.zh-CN.md)** — 渲染管线、包入口以及 [`src/typeast/docs/`](src/typeast/docs/) 中的包内帮助索引。

也可以随时通过 CLI 离线查阅打进 wheel 的双语内置帮助：

```sh
typeast inspect                                        # 浏览全部已注册扩展
typeast inspect renderers markdown                     # 查看英文帮助
typeast inspect renderers markdown --lang zh-CN        # 查看简体中文帮助
typeast inspect pipeline examples/pages/report.zh-CN.md --json
typeast check examples/pages/report.zh-CN.md --json
```

## 快速开始

使用 Python 3.10 或更高版本，在仓库根目录创建并激活虚拟环境后运行示例（以下为 PowerShell；Linux/macOS 请用 `source .venv/bin/activate` 激活）：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
typeast check examples/pages/report.zh-CN.md
typeast publish examples/pages/report.zh-CN.md
```

安装时会随 `pypandoc-binary` 一并安装 Pandoc。[示例工作区](examples/workspace.yml)按[组合清单](examples/pages/report.zh-CN.md)读取章节，生成 `examples/output/report.zh-CN.docx` 与 `examples/output/report.zh-CN.build.json`（报告包含本地路径，分享前请检查）。

- `typeast` / `python -m typeast` 运行工作区命令。
- `python -m typeast.engine` 提供不依赖工作区的底层展开与导出。
- 在 Windows 上使用桌面 Word 自动化（`word-update`、`close-output`、`export-pdf`）时，安装 Microsoft Word 并运行 `python -m pip install ".[word]"`。基础 DOCX 生成跨平台运行，无需 Word。

## 用 Cookiecutter 创建工作区

激活 Python 3.10+ 虚拟环境后，在 Typeast 仓库根目录使用[工作区模板](templates/workspace/)在仓库旁创建独立项目（生成后无需 Cookiecutter）：

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input language=zh-CN
cd ../my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

打开 `output/main.docx` 查看成品。`manuscript/` 顶层仅保留 `AGENTS.md` 与推荐主入口 `main.md`（可自由重命名），各章放在 `manuscript/chapters/` 下并在 `manuscript/main.md` 中添加相对链接；共享样式在 `defaults.yml` 维护。

省略 `--no-input` 可交互选择目录名 `project_slug`、示例语言 `language`（`en` / `zh-CN`）和起步模式 `starter`（`markdown` 仅使用内置功能，`renderer` 启用本地插件）：

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=zh-CN
cd ../book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

生成的工作区采用根目录 `pyproject.toml` 统一结构（适配 `pip install -e .`、`uv sync`、`poetry install` 及自定义 `[project.scripts]` 命令），分离原稿（`manuscript/`）、插件代码（`src/`）与测试（`tests/`），并附带双语 README 及分域协作约定（`AGENTS.md`、`manuscript/AGENTS.md`、`src/AGENTS.md`）。

## 构建与测试

测试从已安装的 wheel 加载引擎（Git 审阅测试需要系统提供 Git）：

```sh
python -m pip install "setuptools>=77.0.3" "setuptools-scm>=8" wheel
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall dist/typeast-*.whl
python -m unittest discover -s tests -v
```

修改源码后请重新构建并安装 wheel。在已安装桌面 Word 与 `.[word]` 的 Windows 环境中，设置 `TYPEAST_TEST_WORD=1` 可启用 Word PDF 导出测试。

本地预览或构建 VitePress 文档站（需要 Node.js 20+ 与 pnpm）：

```sh
pnpm --dir docs install
pnpm --dir docs dev    # 本地热更新预览
pnpm --dir docs build  # 自动同步 src/typeast/docs/ 并构建静态站点
```

## 许可证

Typeast 采用 [Apache License 2.0](LICENSE)（`Apache-2.0`）。

[Copyright 2026 Typeast Contributors](NOTICE)

第三方依赖遵循各自的许可证。`pypandoc-binary` 随附的 [Pandoc](https://pandoc.org/) 采用 GPL，分发包含该程序的安装包时需单独遵守其许可条款。
