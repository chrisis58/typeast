# Typeast 仓库开发约定

设计新功能或调整扩展接口时，参考[项目愿景与设计原则](docs/zh-CN/contributing/design-principles.md)和贡献指南中的[设计自查](CONTRIBUTING.zh-CN.md#设计自查)。

## 1. 仓库与子包边界

- **通用引擎定位**　本仓库维护通用引擎、内置扩展和工作区模板。实际应用示例集中在 [typeast-examples](https://github.com/chrisis58/typeast-examples)。禁止混入下游具体业务模板、个人路径或任何真实身份/机构信息。
- **[单一构建生命周期](docs/zh-CN/contributing/design-principles.md#single-build-lifecycle)**　`parse`、`render` 和 `publish` 共用一条构建管线，由终止阶段控制执行范围。共同阶段的校验、诊断与计时保持一致，不重复执行。规则预览留给 `inspect pipeline`。
- 插件开发参见[接入点职责与选择](src/typeast/docs/extension-points.zh-CN.md)。
- **[显式传递跨阶段数据](docs/zh-CN/contributing/design-principles.md#phase-data)**　用 AST、元数据和作用域参数传递后续阶段所需的数据。避免依赖插件实例和全局变量。修改 PARSE 或 RENDER 契约时，验证 `ParsedDocument` 可以在新进程中恢复，`pandoc` 部分与 `parse -o` 的结果一致，独立的 `typeast` 部分只保存重建所需的声明。
- **[格式版本与兼容策略](docs/zh-CN/contributing/design-principles.md#schema-versioning)**　分别评估 CLI JSON、构建报告和完整解析快照的兼容性。只递增发生不兼容变更的格式版本，正式发布时不重置。验证旧快照不受支持时的诊断和[从源文件重新生成快照](docs/zh-CN/contributing/design-principles.md#snapshot-lifecycle)的步骤。
- **测试隔离**　测试在各自的临时目录中创建所需的配置、原稿和输出。测试工作区生成时调用 `init_workspace(".", output_dir=...)` 或 `typeast init .`。
- **子包隔离**（受 `tests/test_package_boundaries.py` 约束）：
  - 遵循[由工作区选择构建输入](docs/zh-CN/contributing/design-principles.md#workspace-inputs)。改动输入提供器时，验证宿主和历史版本的插件列表或选项不同时，嵌套渲染仍使用宿主提供器。
  - `src/typeast/engine/` 只依赖核心内部模块和通用库，**不得导入根包 API、`typeast.builtins` 或 `typeast.workspace`**。自定义 Parser 及已有 AST 的静态查询不加载默认扩展和 Writer。
  - `src/typeast/builtins/` 中的内置扩展必须通过公开的 `engine.register(...)` 注册；注册不等于调度执行。
  - 遵循[公开 API 与依赖方向](docs/zh-CN/contributing/design-principles.md#public-api)的四条原则。通用插件接口从 `typeast` 导出，专用能力分别从 `typeast.builtins` 和 `typeast.workspace` 导出。用 `__all__` 声明公开名称，文档、离线帮助和模板中每个名称只使用一条导入路径。
  - 规则使用 `@renderer.transform`、`@renderer.write` 和 `@renderer.layout`，生命周期回调使用 `@hook.pre_parse` 等装饰器。从 `typeast` 导入 `renderer` 和 `hook`。解析器、输入提供器继续使用 `@parser` 和 `@input_provider`。从 `typeast` 导入 `toolkit`，用 `toolkit.text`、`toolkit.plain` 等函数校验参数和处理 Pandoc 内容。命名空间保持无状态，注册状态属于管线。同一阶段内各插件的规则名称必须唯一，通过 `key` 指定可相互覆盖的操作。
  - 用 `typeast inspect renderer` 查看渲染目录。Renderer 的规范标识为 `类型::名称`，查询时只在无歧义时可省略类型。JSON 中的 `identifier` 和单独引用始终使用完整标识，`name` 保留短名。`inspect pipeline` 的 `rules` 是选择器匹配计划。构建报告的 `renderer.transform`、`renderer.write` 和 `renderer.layout` 分别记录执行结果。通用 Pandoc 调用从 `typeast` 导入 `pandoc`。
  - `src/typeast/__init__.py` 只负责导出。默认装配放在 `src/typeast/_api.py`，Writer 使用显式传入的管线。用安装后的 wheel 验证隔离导入和自定义管线。
  - 核心渲染与基础 DOCX 导出不得依赖 Windows 或桌面 Word；Word 自动化逻辑隔离在 `requires_word=True` / `typeast[word]` 路径内。

## 2. 用 uv 管理 Python 环境与验证 wheel

- 在仓库根目录运行 `uv sync --locked` 创建或同步 `.venv`。日常使用 `uv run --locked typeast …`。保留 Python 3.10+、`setuptools` 构建后端和 `setuptools-scm` 的 Git 标签版本。
- 用 `uv add`、`uv add --dev`、`uv remove` 管理依赖。手动修改依赖后运行 `uv lock`，一起提交 `pyproject.toml` 与 `uv.lock`。用 `uv lock --check` 检查一致性。
- 修改 `src/typeast/` 后，先确保 `dist/` 为空，再从新建的 sdist 构建 wheel。测试检查已安装的 wheel 内容，使用 `--no-sync` 避免 uv 在测试前自动切回可编辑安装。

```sh
uv sync --locked --no-install-project
uv build --no-sources
uv run --no-sync twine check --strict dist/*
uv pip install --no-deps --no-index --find-links dist --reinstall typeast
uv pip check
uv run --no-sync python -m unittest discover -s tests -v
```

测试结束后用 `uv sync --locked` 恢复可编辑安装。Windows 桌面 Word 测试需要在第一条同步命令中加 `--extra word`，并设置 `TYPEAST_TEST_WORD=1`。默认跳过真实 Word 导出测试。

- 新增随包资源时同步检查 `pyproject.toml` 的 `[tool.setuptools.package-data]` 与 `MANIFEST.in`。

### 开发验证

在仓库根目录完成 `uv sync --locked` 后，另开一个与仓库同级的空目录，进入该目录再运行 `typeast init .`。以下命令假设仓库路径为 `../typeast`。`--project` 选择引擎环境，`--no-sync` 保留当前安装的版本。验证新 wheel 时，在恢复可编辑安装前使用另一个空目录重复这组命令。

```sh
uv run --project ../typeast --no-sync typeast init . --lang zh-CN
uv run --project ../typeast --no-sync typeast parse manuscript/main.md
uv run --project ../typeast --no-sync typeast parse manuscript/main.md -o output/main.ast.json --json
pandoc -f json -t plain output/main.ast.json
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --json
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --final --json
uv run --project ../typeast --no-sync typeast render manuscript/main.md
uv run --project ../typeast --no-sync typeast publish manuscript/main.md
```

核对两次检查的 `coverage.executed` 分别止于 `post-parse` 和 `defer`，`coverage.planned` 中的步骤尚未执行。检查 `warnings` 里的预览冲突，使用 `--final` 核实。检查失败时逐项读取 `diagnostics`，排查相互独立的错误。

确认 `parse` 默认不写出文件。带 `-o` 时只写入新建的标准 Pandoc JSON 文件，`--json` 仍向标准输出发送诊断和路径。确认 Pandoc 可以回读文件。`render` 只生成 `output/intermediate/main.docx`，`publish` 生成 `output/main.docx` 和 `output/main.build.json`。按[构建报告与诊断码](docs/zh-CN/reference/build-report.md)分别核对 CLI JSON 与构建报告的 `schema_version`，并确认报告记录了 `typeast_version`。完成后回到仓库根目录。不要在引擎仓库根目录运行 `typeast init .`。

## 3. 内置帮助与 VitePress 文档站（SSOT）

- **`src/typeast/docs/` 是单一事实来源**：其中的 `*.md` / `*.zh-CN.md` 与 `pipeline*.svg` 同时供 wheel 内 `typeast inspect` 离线读取，并由 `docs/scripts/sync-builtins.mjs` 自动同步到 VitePress 文档站。**不要直接编辑**同步生成的 `docs/builtins/<topic>.md`、`docs/zh-CN/builtins/<topic>.md` 与 `docs/public/images/pipeline*.svg`。
- **内置扩展帮助契约**（受 `tests/test_inspection.py` 校验）：每个内置输入提供器、解析器、选择器规则和 Hook 都应声明 `summary` 和 `docs="typeast::docs/<topic>.md"`，并在同目录维护 `<topic>.zh-CN.md`，保留 `# 标题` 及顶部双语链接行。重建 wheel 后可用以下命令抽查：

```sh
uv run --no-sync typeast inspect --builtins
uv run --no-sync typeast inspect renderer transform::running-title --builtins --lang zh-CN
```

- **文档站独立构建**：`docs/` 仅用于 VitePress 站点（自带 `docs/package.json`），**不得打入 Python wheel**。修改文档或 `src/typeast/docs/` 后运行 `pnpm --dir docs run build` 确认同步成功且无死链；推送到 `main` 由 `.github/workflows/docs.yml` 自动部署到 GitHub Pages。
- **双语同步**：更新 `README.md`、`src/typeast/docs/` 或 `docs/` 页面时，同步更新对应的简体中文版本。

## 4. 内置工作区模板（`src/typeast/workspace/templates/workspace/`）

修改 `typeast init` 或随包分发的 Cookiecutter 模板时，保持三种 starter 共用一套模板。starter 只决定初始化生成的文件，不写入 `[tool.typeast]`，也不参与渲染调度。修改模板后同步维护根目录及各子目录生成的 `AGENTS.md` 和中英文 README。每种工作区的指引只引用实际生成的文件。

| Starter | 生成内容 | 验收 |
| --- | --- | --- |
| `manuscript`（默认） | 原稿和共享样式，无本地源码、测试和打包后端 | 对 `manuscript/main.md` 执行 `parse`、`render` 和 `publish` |
| `plugin` | 独立 Python 插件包与隔离测试，无原稿目录 | 检查 `inspect renderer transform::reading-note`、`tests/test_plugin.py` 与插件 wheel |
| `combined` | 原稿、本地插件与隔离测试，示例原稿匹配本地规则 | 同时检查原稿构建和插件测试 |

在安装新 wheel 后运行 `uv run --no-sync python -m unittest discover -s tests -p test_workspace_template.py -v`，覆盖 `en` 和 `zh-CN` 共六种组合。检查 `init .` 保留已有项目配置，预览只列出实际写入的文件。插件模板的 `init --json` 返回 `entry: null`，其他两种返回示例原稿路径。所有文档命令都要显式传入模板路径。

## 5. 发版流程（PyPI）

- 版本号由 `setuptools-scm` 从 Git 标签自动生成，无需手动修改 `pyproject.toml`。
- 推送 `v<version>` 标签（例如 `v0.2.0a0`、`v0.2.0`）触发 `.github/workflows/release.yml`：先在 Linux 上用 uv 同步锁定依赖、构建 sdist + wheel、校验版本号与标签一致、执行 `twine check --strict` 与全量 `unittest`，通过后借助 `pypi` Environment 的 Trusted Publishing 发布至 PyPI 并自动创建 GitHub Release（`a`/`b`/`rc` 版本自动标为 Pre-release）。
- 手动 `workflow_dispatch` 仅执行构建、元数据校验与测试，不上传 PyPI。

