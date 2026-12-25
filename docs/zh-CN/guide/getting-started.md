# 快速开始

Typeast 需要 **Python 3.10 或更高版本**。安装时会自动随 `pypandoc-binary` 引入 Pandoc，无需单独安装或配置 `PATH`。

## 1. 安装 Typeast

在仓库根目录创建并激活虚拟环境，然后安装 Typeast：

::: code-group

```powershell [Windows (PowerShell)]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
```

```bash [Linux / macOS]
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

:::

::: tip 可选依赖
- **工作区脚手架**：`python -m pip install ".[templates]"` 安装 Cookiecutter，仅用于初始化新工作区。
- **Windows 桌面 Word 自动化**：`python -m pip install ".[word]"` 安装 `pywin32`（需 Windows 与桌面 Microsoft Word），用于 `word-update`、`close-output`、`export-pdf` 及 Word 分页 Hook。基础 DOCX 生成在所有平台均无需 Word。
:::

## 2. 构建内置示例

在仓库根目录运行预检与发布：

```sh
typeast check examples/pages/report.zh-CN.md
typeast publish examples/pages/report.zh-CN.md
```

英文示例则运行 `examples/pages/report.md`。示例工作区读取 `examples/workspace.yml`，按 `examples/pages/report.zh-CN.md` 的清单顺序装配正文，并写出：

- `examples/output/report.zh-CN.docx` — 可编辑的 Word 文档
- `examples/output/report.zh-CN.build.json` — 结构化构建报告（包含本地路径，分享前请检查）

## 3. 用 Cookiecutter 创建独立工作区

在已激活的 Python 3.10+ 虚拟环境中，从 Typeast 仓库根目录生成独立工作区（生成后不再需要 Cookiecutter）：

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input language=zh-CN
cd ../my-report
typeast check pages/report.md
typeast publish pages/report.md
```

打开 `output/report.docx` 即可查看成品。新增章节时复制 `templates/chapter.md` 到 `pages/`，并在 `pages/report.md` 按顺序添加一条相对链接；共享样式在 `defaults.yml` 中调整。

### 选择起步模式与语言

省略 `--no-input` 可交互式选择：

- `project_slug` — 目标目录名（默认 `my-report`）
- `language` — 示例语言（`en` 或 `zh-CN`）
- `starter` — `markdown`（仅启用内置功能，保留未启用的插件样例随时开启）或 `renderer`（默认启用本地插件与带样式的 `reading-note` 提示块）

直接体验带本地插件的起步模式：

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=zh-CN
cd ../book-club
python -m pip install -e ./plugin
typeast inspect renderers reading-note
typeast publish pages/report.md
```

两种模式都会生成中英双语 README，以及按所选语言和模式定制的 `AGENTS.md`，方便 AI 编程助手遵循工作区规范协作。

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
