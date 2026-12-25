# Typeast 仓库开发约定

仅记录本仓库特有的架构边界、构建验证与文档同步规则。

## 1. 仓库与子包边界

- **通用引擎定位**：本仓库只包含通用引擎与通用示例，禁止混入下游具体业务模板、个人路径或任何真实身份/机构信息。
- **子包隔离**（受 `tests/test_package_boundaries.py` 约束）：
  - `src/typeast/engine/` 必须独立可用，**不得导入 `typeast.workspace`**。
  - `src/typeast/builtins/` 中的内置扩展必须通过公开的 `engine.register(...)` 注册；注册不等于调度执行。
  - 面向扩展开发者的装饰器、上下文与辅助函数统一从 `src/typeast/__init__.py` 导出。
  - 核心渲染与基础 DOCX 导出不得依赖 Windows 或桌面 Word；Word 自动化逻辑隔离在 `requires_word=True` / `typeast[word]` 路径内。

## 2. 修改 Python 源码：先重装 wheel 再跑测试

`tests/` 加载的是当前环境中**已安装的 `typeast` wheel**，不是直接读取 `src/`。版本号由 `setuptools-scm` 根据 Git 标签自动推导；修改 `src/typeast/` 后先清空旧 `dist/` 再重建、重装并测试：

```sh
python -m pip install "setuptools>=77.0.3" "setuptools-scm>=8" wheel
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall dist/typeast-*.whl
python -m unittest discover -s tests -v
```

- `test_workspace_template.py` 直接测试随包分发的 `typeast init` 脚手架（`cookiecutter` 已包含在默认依赖中）。
- 涉及真实桌面 Microsoft Word 的导出测试默认跳过；仅在已安装桌面 Word 与 `.[word]` 的 Windows 环境中设置 `TYPEAST_TEST_WORD=1` 启用。
- 新增随包资源时同步检查 `pyproject.toml` 的 `[tool.setuptools.package-data]` 与 `MANIFEST.in`。

## 3. 内置帮助与 VitePress 文档站（SSOT）

- **`src/typeast/docs/` 是单一事实来源**：其中的 `*.md` / `*.zh-CN.md` 与 `pipeline*.svg` 同时供 wheel 内 `typeast inspect` 离线读取，并由 `docs/scripts/sync-builtins.mjs` 自动同步到 VitePress 文档站。**不要直接编辑**同步生成的 `docs/builtins/<topic>.md`、`docs/zh-CN/builtins/<topic>.md` 与 `docs/public/images/pipeline*.svg`。
- **内置扩展帮助契约**（受 `tests/test_inspection.py` 校验）：每个内置解析器、渲染器、布局和 Hook 都应声明 `summary` 和 `docs="typeast::docs/<topic>.md"`，并在同目录维护 `<topic>.zh-CN.md`，保留 `# 标题` 及顶部双语链接行。重建 wheel 后可用以下命令抽查：

```sh
typeast inspect --builtins
typeast inspect renderers markdown --builtins --lang zh-CN
typeast inspect pipeline examples/pages/report.md --json
```

- **文档站独立构建**：`docs/` 仅用于 VitePress 站点（自带 `docs/package.json`），**不得打入 Python wheel**。修改文档或 `src/typeast/docs/` 后运行 `pnpm --dir docs run build` 确认同步成功且无死链；推送到 `main` 由 `.github/workflows/docs.yml` 自动部署到 GitHub Pages。
- **双语与锚点同步**：更新 `README.md`、`CLI.md`、`EXTENDING.md`、`src/typeast/README.md` 或 `docs/` 页面时，同步更新对应的简体中文版本并保持跨文件标题锚点有效。

## 4. 内置工作区模板（`src/typeast/workspace/templates/workspace/`）

修改随包分发的工作区脚手架模板或 `typeast init` 后，需确保 `starter=markdown` / `starter=renderer` 与 `language=en` / `language=zh-CN` 均可正常生成并通过 `check`、`publish` 与工作区内 `tests/test_plugin.py`（重建 wheel 后运行 `python -m unittest tests.test_workspace_template -v` 验证）。

## 5. 发版流程（PyPI）

- 版本号由 `setuptools-scm` 从 Git 标签自动生成，无需手动修改 `pyproject.toml`。
- 推送 `v<version>` 标签（例如 `v0.2.0a0`、`v0.2.0`）触发 `.github/workflows/release.yml`：先在 Linux 上构建 sdist + wheel、校验版本号与标签一致、执行 `twine check --strict` 与全量 `unittest`，通过后借助 `pypi` Environment 的 Trusted Publishing 发布至 PyPI 并自动创建 GitHub Release（`a`/`b`/`rc` 版本自动标为 Pre-release）。
- 手动 `workflow_dispatch` 仅执行构建、元数据校验与测试，不上传 PyPI。

