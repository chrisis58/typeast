# 快速开始

Typeast 需要 **Python 3.10 或更高版本**。安装时会自动随包引入 Pandoc（`pypandoc-binary`）与 `typeast init` 工作区脚手架（`cookiecutter`），无需克隆源码仓库即可直接创建并构建你的第一份 Word 文档。

## 1. 准备 uv

[安装 uv](https://docs.astral.sh/uv/getting-started/installation/) 后，用 `uv --version` 检查安装。首次创建工作区用 `uvx`。进入工作区后，用 `uv run` 调用该项目的 Python 环境和本地插件。

## 2. 创建并发布工作区

在准备存放 `my-report/` 的目录中执行以下命令，使用 PyPI 上的预发布版本。

```sh
uvx --prerelease=allow typeast init my-report --lang zh-CN
cd my-report
uv sync
uv run typeast check manuscript/main.md
uv run typeast publish manuscript/main.md
```

首次 `uv sync` 会创建 `.venv/` 和 `uv.lock`。将锁文件和 `pyproject.toml` 一起提交，其他机器用 `uv sync --locked` 复现环境。需要在项目允许的版本范围内更新引擎时，依次运行 `uv lock --upgrade-package typeast` 和 `uv sync --locked`。

在装有桌面 Word 的 Windows 上，可用 `uv add "typeast[word]"` 启用 Word 自动化。基础 DOCX 生成无需 Word。

打开 `output/main.docx` 查看成品，并在 `output/main.build.json` 查看耗时与构建记录（报告包含本地路径，分享前请检查）。

`manuscript/` 顶层仅保留 `AGENTS.md`、推荐主入口 `main.md`（可自由重命名）与共享样式配置 `defaults.yml`，新增章节放在 `manuscript/chapters/` 下并在 `manuscript/main.md` 中用独立成段的 `.compose` 链接引入。

想看看完整稿件如何组织，可以打开[期刊论文示例](./article-example)。这个独立工作区将多份 Markdown 章节、参考文献和 CSV 数据排成六页论文，也可以直接下载成品。

### 参数选项与非交互模式

传入任意模板参数（`project_slug`、`--starter`、`--lang`）、`--no-input` 或 `--json` 时，会自动跳过交互提问：

- `project_slug` — 目标目录名（默认 `my-report`）
- `--lang` — 示例语言（`en` 或 `zh-CN`，简写 `zh`）
- `--starter` — `markdown`（仅启用内置功能，保留随时可开启的本地插件示例）或 `renderer`（默认启用本地插件与带样式的 `reading-note` 提示块）
- `-o` / `--output-dir` — 生成目标的父目录（默认当前目录 `.`）
- `--overwrite` — 覆盖已存在的目标目录
- `--json` — 输出结构化 JSON（`schema_version: 1`）

直接体验带本地插件的起步模式：

```sh
uvx --prerelease=allow typeast init book-club --starter renderer --lang zh-CN
cd book-club
uv sync
uv run typeast inspect renderers reading-note
uv run typeast publish manuscript/main.md
uv run python -m unittest discover -s tests -v
```

模板包含 `tests/test_plugin.py`、双语 README 和分目录的 `AGENTS.md`。要交互式选择目录名、语言和起步模式，可运行 `uvx --prerelease=allow typeast init`。

### 使用本地 Typeast 源码

在仓库根目录运行 `uv sync --locked` 和 `uv run --locked typeast publish examples/pages/report.zh-CN.md` 可构建内置示例。

示例在 `examples/pyproject.toml` 的 `[tool.typeast]` 中声明工作区，复用仓库根目录的 Python 环境和锁文件。如果已进入 `examples/`，可运行 `uv run --locked --project .. typeast check pages/report.zh-CN.md` 指定根目录的环境。

试用未发布的版本时，将工作区建在源码仓库旁边，并让工作区使用同一份引擎源码。当前模板需要 Typeast `0.2.0a2` 或更高版本（支持 `[tool.typeast]` 和 `.compose` 链接）。

```sh
uv run --locked typeast init my-report --output-dir .. --lang zh-CN
cd ../my-report
uv add --editable ../typeast
uv run typeast publish manuscript/main.md
```

## 3. 离线查询内置扩展帮助

Typeast 将双语帮助文档直接打进 wheel，无需联网即可查询：

```sh
uv run typeast inspect                                     # 浏览全部解析器、渲染器、布局、Hook 与样式集
uv run typeast inspect renderers markdown                  # 查看英文详细说明
uv run typeast inspect renderers markdown --lang zh-CN     # 查看简体中文详细说明
uv run typeast inspect pipeline manuscript/main.md
uv run typeast inspect pipeline manuscript/main.md --json
```

用 `inspect pipeline` 核对文档顺序和发布时安排的 Hook。终端会分开展示已完成的检查和计划执行的步骤。重定向后默认输出纯文本，手动指定格式的方法见[结果展示](../reference/cli#结果展示)。

## 常用入口速览

- `uv run typeast` / `uv run python -m typeast` / `uv run python -m typeast.workspace` — 运行工作区命令（`init`、`inspect`、`check`、`render`、`publish`、`verify`、`clean`）。
- `uv run python -m typeast.engine` — 底层独立入口，无需工作区即可展开 Markdown 或导出 DOCX。
