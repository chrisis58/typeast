# 参与贡献 Typeast

[English](CONTRIBUTING.md) · **简体中文**

感谢关注并参与 Typeast 开发。本仓库定位为通用文档渲染与构建引擎，请保持仓库纯净——具体业务模板、个人路径和机构专属规则应放在下游插件中，不要混入本仓库。

## 设计自查

评估新方案时，可以用一个小例子对照[项目愿景与设计原则](docs/zh-CN/guide/what-is-typeast.md)，逐项检查。

1. 如果只改排版，作者能否保留原来的 Markdown？
2. 能否用 Pandoc 已有的节点、现有扩展点或共享配置表达这个需求？如果需要引入新概念，它能解决什么反复出现的问题？
3. Agent 如何发现项目约定、执行任务并解释失败原因？人如何检查结果并决定接受哪些改动？
4. 内容取舍是否仍由作者决定？如果引擎能按原稿完成构建，能否通过警告提供足够的定位信息，让作者自行复核？
5. 原稿能否保留当前规则用不到的类名和属性？
6. 如果这一步失败，哪条执行契约能保护 AST、Word 对象映射或 DOCX 包的完整性？
7. 使用参数的插件能否自行决定何时回退、警告或报错？
8. `typeast parse` 能否利用已有参数和解析后的 AST 提前发现错误？能否复用构建中的校验逻辑，避免执行渲染和发布步骤？
9. 引擎能否自动定位失败的规则或延迟回调？插件跨文件汇总数据时，是否将[每项数据的来源](docs/zh-CN/guide/what-is-typeast.md#diagnostic-sources)保留到需要报告错误的时候？
10. 改动是否符合[公开 API 与依赖方向](docs/zh-CN/guide/what-is-typeast.md#public-api)的四条原则？核对公开入口、核心依赖、默认配置的选择位置，以及是否引入了重复的导入路径。
11. 改动是否遵循[单一构建生命周期](docs/zh-CN/guide/what-is-typeast.md#single-build-lifecycle)？`parse`、`render` 和 `publish` 是否只执行一次共同经过的阶段，并在各自的终止阶段结束？
12. 新进程能否从阶段结果中取得[下一阶段所需的全部数据](docs/zh-CN/guide/what-is-typeast.md#phase-data)？对照正常构建与 `ParsedDocument.from_json(document.to_json())` 恢复后的渲染结果，检查局部参数、资源和版式。

## 使用 uv 本地开发

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Git。Typeast 支持 Python 3.10+。在仓库根目录创建 `.venv` 并同步锁定的依赖。

```sh
uv sync --locked
```

用 `uv add` 和 `uv remove` 管理依赖，用 `uv add --dev` 添加开发工具。手动修改依赖后运行 `uv lock`，将 `pyproject.toml` 和 `uv.lock` 一起提交。用 `uv lock --check` 检查一致性。版本号由 `setuptools-scm` 根据 Git 标签推导。

### 验证生成的工作区

新建一个与 Typeast 仓库同级的空目录，进入该目录再运行 `typeast init .`，避免将工作区文件写入引擎仓库。选择以下任一环境。命令假设引擎仓库位于 `../typeast`。

**uv**

`--project` 选择引擎仓库的环境，`--no-sync` 保留当前安装的版本。同一组命令可以验证可编辑安装，也可以验证待测 wheel。

```sh
uv run --project ../typeast --no-sync typeast init . --lang zh-CN
uv run --project ../typeast --no-sync typeast parse manuscript/main.md
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --json
uv run --project ../typeast --no-sync typeast render manuscript/main.md
uv run --project ../typeast --no-sync typeast publish manuscript/main.md
```

**Poetry 2**

```sh
poetry init -n
poetry add ../typeast
poetry run typeast init . --lang zh-CN
poetry run typeast parse manuscript/main.md
poetry run typeast inspect pipeline manuscript/main.md --json
poetry run typeast render manuscript/main.md
poetry run typeast publish manuscript/main.md
```

**已激活的 Conda 或 venv 环境**

```sh
python -m pip install -e ../typeast
typeast init . --lang zh-CN
typeast parse manuscript/main.md
typeast inspect pipeline manuscript/main.md --json
typeast render manuscript/main.md
typeast publish manuscript/main.md
```

确认 `parse` 默认不写出文件。在同一环境下，选用尚不存在的路径执行 `typeast parse manuscript/main.md -o output/main.ast.json --json`。检查标准输出是否包含 `output`，用 `pandoc -f json -t plain output/main.ast.json` 验证导出的文档。确认 `render` 只生成 `output/intermediate/main.docx`。执行 `publish` 后，打开 `output/main.docx` 查看成品，并核对构建报告 `output/main.build.json`。完整应用案例见 [typeast-examples](https://github.com/chrisis58/typeast-examples)。

### 验证工作区模板

每种模板和语言组合（`--lang en` 或 `--lang zh-CN`）都使用新的空目录。沿用上面选择的环境。使用 uv 时，给下表的每条命令加上 `uv run --project ../typeast --no-sync` 前缀。使用 Poetry 时加上 `poetry run`。

| 初始化 | 验证 |
| --- | --- |
| `typeast init .` | 按上面的步骤检查 `manuscript/main.md`、查看管线并发布。 |
| `typeast init . --starter plugin` | 运行 `typeast inspect renderer transform::reading-note` 和 `python -m unittest discover -s tests -v`。 |
| `typeast init . --starter combined` | 同时执行原稿和插件的验证步骤。 |

自动化测试在各自的临时目录中创建所需输入。验证模板生成时，调用 `init_workspace(".", output_dir=...)` 或 CLI。

### 验证发行包

Git 审阅测试会在未启用 `svg-rasterize` Hook 时检查 Pandoc 对原生 SVG 的处理。请在测试环境中安装 `rsvg-convert`，并确认能运行 `rsvg-convert --version`。Ubuntu 对应的软件包为 `librsvg2-bin`。

回到引擎仓库根目录，先确保 `dist/` 为空。测试会检查实际打包的文件，因此要从 sdist 构建 wheel，再将它装入已同步锁定依赖的环境。测试命令保留 `--no-sync`，避免 uv 提前切回可编辑安装。

```sh
uv sync --locked --no-install-project
uv build --no-sources
uv run --no-sync twine check --strict dist/*
uv pip install --no-deps --no-index --find-links dist --reinstall typeast
uv pip check
uv run --no-sync python -m unittest discover -s tests -v
```

如需验证已安装的 wheel，在另一个空目录重复[工作区验证](#验证生成的工作区)中的 uv 命令。完成后回到仓库根目录，用 `uv sync --locked` 恢复可编辑安装。如需在安装了桌面 Microsoft Word 的 Windows 上验证 Word 导出，给上述第一条同步命令加上 `--extra word`，并设置 `TYPEAST_TEST_WORD=1`。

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
uv run --no-sync typeast inspect renderer transform::running-title --builtins --lang zh-CN
```

## 架构边界

- `src/typeast/__init__.py` 只负责导出，公开名称写入 `__all__`。参考文档、离线帮助和模板使用同一条导入路径。通用校验、文本和路径工具通过 `from typeast import toolkit` 提供。
- `src/typeast/engine/` 不依赖根包 API、`typeast.builtins` 或 `typeast.workspace`。Writer 接收显式传入的管线。
- `src/typeast/_api.py` 负责选择默认实现。验证自定义解析器和 `read_source(source, tree)` 能在没有导入默认扩展和 DOCX Writer 时运行。
- `src/typeast/builtins/` 中的内置扩展统一通过公开的 `engine.register(...)` 注册。
- 核心渲染与基础 DOCX 导出需保持跨平台可用，Windows 桌面 Word 自动化隔离在 `requires_word=True` / `typeast[word]` 路径中。
- 更多仓库特有开发约定见 [AGENTS.md](AGENTS.md)。

## 许可证

提交贡献即表示你同意将贡献内容按 [Apache License 2.0](LICENSE) 许可发布。
