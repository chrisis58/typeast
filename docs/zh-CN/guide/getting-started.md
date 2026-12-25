# 快速开始

Typeast 需要 **Python 3.10 或更高版本**。安装时会自动随 `pypandoc-binary` 引入 Pandoc，无需单独安装或配置 `PATH`。

## 1. 安装 Typeast

可直接从 PyPI 安装（`0.2.0a0` 预发布阶段需加预发布参数），任选熟悉的工具：

::: code-group

```powershell [pip (Windows PowerShell)]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
```

```bash [pip (Linux / macOS)]
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
```

```bash [uv]
uv add --prerelease=allow typeast
# 或直接作为全局 CLI 安装：
uv tool install --prerelease=allow typeast
```

```bash [Poetry]
poetry add --allow-prereleases typeast
```

:::

::: tip 工具选择与可选依赖
- **轻量写作**：标准 `venv` + `pip` 或 `uv tool install` 最简单，零额外配置——`typeast init` 开箱即用，无需另装依赖。
- **团队 / 插件工作区**：包含自定义插件或需要长期复现排版结果时，推荐使用 **`uv`** 或 **`Poetry`** 通过锁文件（`uv.lock` / `poetry.lock`）固定依赖版本。
- **Windows 桌面 Word 自动化**：`pip install --pre "typeast[word]"` 安装 `pywin32`（需 Windows 与桌面 Microsoft Word），用于 `word-update`、`close-output`、`export-pdf` 及 Word 分页 Hook。基础 DOCX 生成跨平台运行，无需 Word。
:::

## 2. 构建内置示例

在本地 Typeast 仓库根目录安装并运行预检与发布：

```sh
python -m pip install .
typeast check examples/pages/report.zh-CN.md
typeast publish examples/pages/report.zh-CN.md
```

英文示例运行 `examples/pages/report.md`。示例工作区读取 `examples/workspace.yml`，按清单顺序装配正文，并写出：

- `examples/output/report.zh-CN.docx` — 可编辑的 Word 文档
- `examples/output/report.zh-CN.build.json` — 结构化构建报告（包含本地路径，分享前请检查）

## 3. 初始化独立工作区（`typeast init`）

Typeast 已将 Cookiecutter 工作区模板随 wheel 一同分发，无需克隆仓库。可直接交互式运行 `typeast init`，或显式传参供脚本与 AI Agent 调用：

```sh
typeast init                                                  # 交互式选择目录名、语言与起步模式
typeast init my-report --lang zh-CN                           # 非交互生成（默认 markdown 模式）
cd my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

打开 `output/main.docx` 即可查看成品。`manuscript/` 顶层仅保留 `AGENTS.md` 与推荐主入口 `main.md`（可自由重命名），新增章节放在 `manuscript/chapters/` 下并在 `manuscript/main.md` 中添加相对链接；共享样式在 `defaults.yml` 中调整。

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
typeast init book-club --starter renderer --lang zh-CN
cd book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

脚手架将 `pyproject.toml` 放在根目录（直接适配 `pip install -e .`、`uv sync`、`poetry install` 及自定义 `[project.scripts]` 命令），自带隔离插件测试 `tests/test_plugin.py`，并生成双语 README 及分域协作约定（`AGENTS.md`、`manuscript/AGENTS.md`、`src/AGENTS.md`）。

## 4. 离线查询内置扩展帮助

Typeast 将双语帮助文档直接打进 wheel，无需联网即可查询：

```sh
typeast inspect                                     # 浏览全部解析器、渲染器、布局、Hook 与样式集
typeast inspect renderers markdown                  # 查看英文详细说明
typeast inspect renderers markdown --lang zh-CN     # 查看简体中文详细说明
typeast inspect pipeline examples/pages/report.zh-CN.md --json
```

## 常用入口速览

- `typeast` / `python -m typeast` / `python -m typeast.workspace` — 运行工作区命令（`inspect`、`check`、`render`、`publish`、`verify`、`clean`）。
- `python -m typeast.engine` — 底层独立入口，无需工作区即可展开 Markdown 或导出 DOCX。
