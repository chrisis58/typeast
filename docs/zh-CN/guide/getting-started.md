# 快速开始

Typeast 需要 **Python 3.10+**，已包含 Pandoc。在新目录或已有 Python 项目中选择一种环境，执行一次 `typeast init .` 即可创建工作区。

## 1. 创建工作区并发布

在终端中进入项目根目录，或新建一个目录。

```sh
mkdir my-report
cd my-report
```

**推荐使用 uv**，初始化和发布只需两条命令。点击下方标签，执行所选环境的这一组命令即可。`init .` 和默认入口需要 Typeast 0.2.0a3 或对应的开发版。如果软件源提供的仍是 0.2.0a2，请[使用本地源码](#local-checkout)。

::: code-group

```sh [uv（推荐）]
uvx typeast init . --lang zh-CN
uv run typeast publish
```

```sh [Conda]
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

```bash [venv · Bash / Zsh]
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

```powershell [venv · PowerShell]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init . --lang zh-CN
typeast publish
```

```sh [Poetry 2]
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init . --lang zh-CN
poetry run typeast publish
```

:::

打开 `output/main.docx` 查看成品。后续构建只需重复所选标签中的最后一条命令。

- **[uv](https://docs.astral.sh/uv/getting-started/installation/)** 通过 `uvx` 在隔离的工具环境中完成初始化。首次执行 `uv run` 会创建并同步项目的 `.venv`，生成 `uv.lock`。将锁文件纳入版本控制，其他机器可用 `uv sync --locked` 复现环境。需要更新引擎时依次运行 `uv lock --upgrade-package typeast` 和 `uv sync --locked`。
- **[Conda](https://docs.conda.io/projects/conda/en/stable/user-guide/tasks/manage-environments.html) 和 [venv](https://docs.python.org/3/library/venv.html)** 在同一个环境中完成初始化和发布。如果已激活包含 Python 和 pip 的项目环境，从 `python -m pip install` 开始执行即可。
- **[Poetry 2](https://python-poetry.org/docs/cli/#add)** 在项目环境中安装并运行 Typeast。已有 `pyproject.toml` 时跳过 `poetry init -n`，已添加 Typeast 时从 `poetry run typeast init . --lang zh-CN` 开始。请提交 `poetry.lock`。

### 已有 Python 项目

`init .` 在现有的 `pyproject.toml` 末尾追加 `[tool.typeast]`，原有的注释、依赖、构建后端和包发现设置保持不变。请用项目的包管理工具添加 Typeast 依赖。例如，已有 uv 项目可以依次执行 `uv add "typeast>=0.2.0a3.dev0,<0.3"`、`uv run typeast init . --lang zh-CN` 和 `uv run typeast publish`。

已有 `[tool.typeast]` 时直接使用该工作区。若原稿或插件文件与模板冲突，初始化会在写入前停止。[CLI 参考](../reference/cli)列出了保留的文件和 `--overwrite` 的适用范围。

### 已有工作区与本地插件 {#local-plugins}

想在首次构建时试用本地渲染器，给初始化命令加上 `--starter renderer`。例如在 Poetry 中运行 `poetry run typeast init . --starter renderer --lang zh-CN`。模板在 `[[tool.typeast.plugins]]` 中声明 `path = "src"`，Typeast 直接从这里加载插件。发布和运行 `tests/test_plugin.py` 都无需额外安装工作区包。详见[工作区配置](./workspace-and-config)。

克隆已有工作区后，跳过 `init`，在根目录执行以下命令。

| 环境 | 安装依赖 | 发布 |
| --- | --- | --- |
| uv | 已有 `uv.lock` 时使用 `uv sync --locked`，否则使用 `uv sync` | `uv run typeast publish` |
| Conda 或 venv | 使用模板默认打包配置时，激活环境并运行 `python -m pip install -e .` | `typeast publish` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish` |

后续示例中的 `uv run` 在 Poetry 环境中换成 `poetry run`，在已激活的 Conda 或 venv 环境中省略。

### 使用本地源码 {#local-checkout}

假设引擎源码位于 `../typeast`，在工作区目录中选择以下一种方式。已有 `pyproject.toml` 时跳过 `poetry init -n`。

::: code-group

```sh [uv]
uv run --project ../typeast typeast init . --lang zh-CN
uv add --editable ../typeast
uv run typeast publish
```

```sh [Poetry 2]
poetry init -n
poetry add ../typeast
poetry run typeast init . --lang zh-CN
poetry run typeast publish
```

:::

使用 Conda 或 venv 时，将上文从 PyPI 安装的命令替换为 `python -m pip install -e ../typeast`。

## 2. 构建和编辑原稿

在 `output/main.build.json` 查看耗时与构建记录，分享前请检查其中的本地路径。基础 DOCX 生成无需 Word。在装有桌面 Word 的 Windows 上，可用 `uv add "typeast[word]"`、`poetry add "typeast[word]"` 或 `python -m pip install --pre "typeast[word]"` 启用 Word 自动化。

工作区模板在 `pyproject.toml` 的 `[tool.typeast]` 下设置 `entry = "manuscript/main.md"`。入口更名时同步更新这个字段。共享配置保留在 `manuscript/defaults.yml`，章节放在 `manuscript/chapters/` 中，由 `main.md` 通过独立成段的 `.compose` 链接引入。

```sh
uv run typeast check
uv run typeast inspect pipeline
uv run typeast render
uv run typeast publish manuscript/chapters/next-steps.md
```

最后一条命令只发布指定章节。路径解析规则见[工作区与配置](./workspace-and-config)，完整参数见 [CLI 参考](../reference/cli)。

想看看完整稿件如何组织，可以打开[期刊论文示例](./article-example)。这个独立工作区将多份 Markdown 章节、参考文献和 CSV 数据排成六页论文，也可以直接下载成品。

### 参数选项与非交互模式

传入任意模板参数（`project_slug`、`--starter`、`--lang`）、`--no-input` 或 `--json` 时，会自动跳过交互提问：

- `project_slug` — 目标目录名（默认 `my-report`），传入 `.` 时在当前目录初始化
- `--lang` — 示例语言（`en` 或 `zh-CN`，简写 `zh`）
- `--starter` — `markdown`（仅启用内置功能，保留随时可开启的本地插件示例）或 `renderer`（默认启用本地插件与带样式的 `reading-note` 提示块）
- `-o` / `--output-dir` — 目标的父目录，使用 `init .` 时直接指定目标目录
- `--overwrite` — 替换冲突的模板文件。`init .` 始终保留已有的 `pyproject.toml` 和其中的配置
- `--json` — 输出结构化 JSON（`schema_version: 1`）

要体验本地渲染器，另选一个**新的空目录**，在初始化命令中添加 `--starter renderer`。使用 uv 时运行以下命令。

```sh
uvx typeast init . --starter renderer --lang zh-CN
uv run typeast inspect renderers reading-note
uv run typeast publish
uv run python -m unittest discover -s tests -v
```

模板包含 `tests/test_plugin.py`、双语 README 和分目录的 `AGENTS.md`。要交互式选择目录名、语言和起步模式，可运行 `uvx typeast init`。

## 3. 离线查询内置扩展帮助

Typeast 将双语帮助文档直接打进 wheel，无需联网即可查询：

```sh
uv run typeast inspect                                     # 浏览全部解析器、渲染器、布局、Hook 与样式集
uv run typeast inspect renderers markdown                  # 查看英文详细说明
uv run typeast inspect renderers markdown --lang zh-CN     # 查看简体中文详细说明
uv run typeast inspect pipeline
uv run typeast inspect pipeline --json
```

用 `inspect pipeline` 核对文档顺序和发布时安排的 Hook。终端会分开展示已完成的检查和计划执行的步骤。重定向后默认输出纯文本，手动指定格式的方法见[结果展示](../reference/cli#结果展示)。

::: tip 配合 AI Coding Agent 使用
在已有工作区中，优先让 Agent 运行 `uv run typeast inspect --json`、`inspect pipeline --json` 和 `check --json`，直接获取与当前版本及本地插件一致的离线结构。查阅在线文档时，可点击任意页顶部的**复制 Markdown**按钮，或直接提供 [`llms.txt`](https://chrisis58.github.io/typeast/zh-CN/llms.txt)（单页直达 `.md`）与 [`llms-full.txt`](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)。
:::

## 常用入口速览

- `uv run typeast` / `uv run python -m typeast` / `uv run python -m typeast.workspace` — 运行工作区命令（`init`、`inspect`、`check`、`render`、`publish`、`verify`、`clean`）。
- `uv run python -m typeast.engine` — 底层独立入口，无需工作区即可展开 Markdown 或导出 DOCX。
