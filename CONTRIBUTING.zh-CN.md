# 参与贡献 Typeast

[English](CONTRIBUTING.md) · **简体中文**

感谢关注并参与 Typeast 开发。本仓库定位为通用文档渲染与构建引擎，请保持仓库纯净——具体业务模板、个人路径和机构专属规则应放在下游插件中，不要混入本仓库。

## 本地开发、构建与测试

Typeast 需要 Python 3.10+。`tests/` 测试套件从当前虚拟环境中**已安装的 `typeast` wheel** 加载代码，而不是直接读取 `src/`；版本号由 `setuptools-scm` 根据 Git 标签自动推导。

首次准备本地环境（以下为 PowerShell；Linux/macOS 使用 `source .venv/bin/activate`）：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "setuptools>=77.0.3" "setuptools-scm>=8" wheel
python -m pip install -e . --no-build-isolation
```

修改 `src/typeast/` 源码后，清空旧 `dist/` 再重建 wheel、强制重装并运行回归测试：

```sh
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall dist/typeast-*.whl
python -m unittest discover -s tests -v
```

- Git 审阅测试需要系统 `PATH` 中可用 `git`。
- 涉及真实桌面 Microsoft Word 的导出测试默认跳过；仅在已安装桌面 Word 与 `.[word]` 的 Windows 环境中设置 `TYPEAST_TEST_WORD=1` 启用。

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
typeast inspect --builtins
typeast inspect renderers markdown --builtins --lang zh-CN
typeast inspect pipeline examples/pages/report.md --json
```

## 架构边界

- `src/typeast/engine/` 必须保持独立，不得导入 `typeast.workspace`。
- `src/typeast/builtins/` 中的内置扩展统一通过公开的 `engine.register(...)` 注册。
- 核心渲染与基础 DOCX 导出需保持跨平台可用，Windows 桌面 Word 自动化隔离在 `requires_word=True` / `typeast[word]` 路径中。
- 更多仓库特有开发约定见 [AGENTS.md](AGENTS.md)。

## 许可证

提交贡献即表示你同意将贡献内容按 [Apache License 2.0](LICENSE) 许可发布。
