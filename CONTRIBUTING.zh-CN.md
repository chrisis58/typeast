# 参与贡献 Typeast

[English](CONTRIBUTING.md) · **简体中文**

感谢关注并参与 Typeast 开发。本仓库定位为通用文档渲染与构建引擎，请保持仓库纯净——具体业务模板、个人路径和机构专属规则应放在下游插件中，不要混入本仓库。

## 设计自查

评估新方案时，可以用一个小例子对照[项目愿景与设计原则](docs/zh-CN/guide/what-is-typeast.md)，想清楚三个问题。

1. 如果只改排版，作者能否保留原来的 Markdown？
2. 能否用 Pandoc 已有的节点、现有扩展点或共享配置表达这个需求？如果需要引入新概念，它能解决什么反复出现的问题？
3. Agent 如何发现项目约定、执行任务并解释失败原因？人如何检查结果并决定接受哪些改动？

## 使用 uv 本地开发

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Git。Typeast 支持 Python 3.10+。在仓库根目录创建 `.venv` 并运行示例，无需手动激活环境。

```sh
uv sync --locked
uv run --locked typeast check examples/pages/report.zh-CN.md
uv run --locked typeast publish examples/pages/report.zh-CN.md
```

用 `uv add` 和 `uv remove` 管理依赖，用 `uv add --dev` 添加开发工具。手动修改依赖后运行 `uv lock`，将 `pyproject.toml` 和 `uv.lock` 一起提交。用 `uv lock --check` 检查一致性。版本号由 `setuptools-scm` 根据 Git 标签推导。

### 用本地引擎验证新工作区

要测试尚未发布的改动，请在引擎仓库旁新建一个空目录，进入该目录后选择一种环境。以下命令假设引擎仓库位于 `../typeast`。

**uv**

```sh
uv run --project ../typeast typeast init . --lang zh-CN
uv add --editable ../typeast
uv run typeast publish manuscript/main.md
```

**Poetry 2**

```sh
poetry init -n
poetry add ../typeast
poetry run typeast init . --lang zh-CN
poetry run typeast publish manuscript/main.md
```

**已激活的 Conda 或 venv 环境**

```sh
python -m pip install -e ../typeast
typeast init . --lang zh-CN
typeast publish manuscript/main.md
```

### 验证工作区模板

在不同的空目录中分别验证三种起步模板，覆盖英语和简体中文。`manuscript` 是默认值，运行上面的发布命令。`plugin` 使用 `--starter plugin`，在工作区根目录运行 `typeast inspect renderers reading-note` 和 `python -m unittest discover -s tests -v`。`combined` 使用 `--starter combined`，同时检查原稿和插件。按所选环境添加 `uv run` 或 `poetry run` 前缀。

### 验证发行包

先确保 `dist/` 为空。测试会检查实际打包的文件，因此要从 sdist 构建 wheel，再将它装入已同步锁定依赖的环境。测试命令保留 `--no-sync`，避免 uv 提前切回可编辑安装。

```sh
uv sync --locked --no-install-project
uv build --no-sources
uv run --no-sync twine check --strict dist/*
uv pip install --no-deps --no-index --find-links dist --reinstall typeast
uv pip check
uv run --no-sync python -m unittest discover -s tests -v
```

测试后用 `uv sync --locked` 恢复可编辑安装。如需在安装了桌面 Microsoft Word 的 Windows 上验证 Word 导出，给上述第一条同步命令加上 `--extra word`，并设置 `TYPEAST_TEST_WORD=1`。

## 文档与内置帮助维护

- **`src/typeast/docs/` 是单一事实来源**：内置扩展双语帮助（`*.md` / `*.zh-CN.md`）与管线图（`pipeline*.svg`）均在此维护，请勿直接编辑同步生成的 `docs/builtins/`、`docs/zh-CN/builtins/` 与 `docs/public/images/pipeline*.svg`。
- 修改 `README.md`、`src/typeast/docs/` 或 `docs/` 页面时，请同步更新对应的中英文版本。
- 本地预览与校验 VitePress 文档站（需要 Node.js 20+ 与 pnpm）：

```sh
pnpm --dir docs install
pnpm --dir docs dev    # 本地热更新预览
pnpm --dir docs build  # 自动同步 src/typeast/docs/ 并检查死链
```

- 重建 wheel 后可抽查离线包内帮助：

```sh
uv run --no-sync typeast inspect --builtins
uv run --no-sync typeast inspect renderers markdown --builtins --lang zh-CN
uv run --no-sync typeast inspect pipeline examples/pages/report.md --json
```

## 架构边界

- `src/typeast/engine/` 必须保持独立，不得导入 `typeast.workspace`。
- `src/typeast/builtins/` 中的内置扩展统一通过公开的 `engine.register(...)` 注册。
- 核心渲染与基础 DOCX 导出需保持跨平台可用，Windows 桌面 Word 自动化隔离在 `requires_word=True` / `typeast[word]` 路径中。
- 更多仓库特有开发约定见 [AGENTS.md](AGENTS.md)。

## 许可证

提交贡献即表示你同意将贡献内容按 [Apache License 2.0](LICENSE) 许可发布。
