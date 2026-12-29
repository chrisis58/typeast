{% if cookiecutter.language == 'en' -%}
# {{ cookiecutter.__slug }} workspace guidelines

Run commands from the project root. Read `[tool.typeast]` in `pyproject.toml` first. Keep the existing environment manager, dependencies and build settings.

For `init`, `parse` and `inspect` with `--json`, read one JSON object from stdout on exit codes `0`, `1` and `2`. On `2`, follow the `invalid_arguments` hint and correct the command before editing any files.
For an AST in a workspace with a manuscript, add `-o output/main.ast.json` to `parse` with an unused filename. The file contains standard Pandoc JSON. Read diagnostics from stdout with `--json`.

Check `schema_version` before reading results. CLI queries use version 2. Build reports use version 1. Use the full Renderer `identifier` when matching records.

In a workspace with a manuscript, use `inspect pipeline` with `--json` to check the plan. Read all `diagnostics` and confirm preview conflicts in `warnings` with `--final`. Check `coverage.executed` for completed steps. Steps under `coverage.planned` have not run.
{% if cookiecutter.starter != 'plugin' %}
## Manuscripts

- Read `manuscript/AGENTS.md` before editing chapters or assets. Review `manuscript/main.md` and `manuscript/defaults.yml`.
- For quick feedback run `uv run typeast parse manuscript/main.md`. It runs through `post-parse` and checks parameters. For an intermediate DOCX run `uv run typeast render manuscript/main.md` with an unused path.
- For the final document run `uv run typeast publish manuscript/main.md` directly. Verify `output/main.docx` and the `renderer.transform`, `renderer.write` and `renderer.layout` arrays in `output/main.build.json`. Keep generated documents and reports out of Git.
- Preview cleanup with `uv run typeast clean --dry-run`. Cleaning removes everything in `output/`, including manual edits and review copies.
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## Plugins

- Use `from typeast import hook, renderer, toolkit`. Validate the resolved label with `toolkit.text(..., nonempty=True)`. Match nodes with `@renderer.transform`, `@renderer.write` or `@renderer.layout`. Queue document callbacks such as `@hook.post_render` by their declared name. Use `typeast.builtins` for Markdown helpers and `typeast.workspace` for publication.
- Ship `src/{{ cookiecutter.__module }}/presets/reading.yml` with the plugin. Test its `include` from the consumer workspace.
- Keep runtime values in `params.<kind>.<name>`. Rule names must be unique within each stage across plugins. Check declared CLI flags with `typeast inspect renderer transform::reading-note`.
- Read `src/AGENTS.md` before editing `src/{{ cookiecutter.__module }}/` or `tests/`. Register extensions in `__init__.py`.
- Run `uv run typeast inspect renderer transform::reading-note` and `uv run python -m unittest discover -s tests -v`. Use synthetic inputs.
{% endif %}
## Environment and handoff

With uv, use `uv sync --locked` for a checked-in lockfile. With Poetry, run `poetry install --no-root` after cloning and replace `uv run` with `poetry run`. In an active Conda or venv environment, omit `uv run`. Report changed files, commands and any checks skipped.
{% else -%}
# {{ cookiecutter.__slug }} 工作区协作约定

在项目根目录运行命令。先阅读 `pyproject.toml` 的 `[tool.typeast]`，保留已有的环境管理工具、依赖和构建配置。

`init`、`parse`、`inspect` 加 `--json` 时，退出码为 `0`、`1` 或 `2` 都从 stdout 读取一个 JSON 对象。退出码为 `2` 时，根据 `invalid_arguments` 的提示先修正命令，避免误改文件。
在有原稿的工作区需要 AST 时，给 `parse` 加上 `-o output/main.ast.json`，使用尚不存在的文件名。文件内容为标准 Pandoc JSON。用 `--json` 从标准输出读取诊断。

读取结果前先核对 `schema_version`。CLI 查询使用版本 2，构建报告使用版本 1。匹配 Renderer 记录时使用完整的 `identifier`。

在有原稿的工作区用 `inspect pipeline` 加 `--json` 检查计划。逐项处理 `diagnostics`，用 `--final` 核实 `warnings` 中的预览冲突。`coverage.executed` 列出已完成的步骤，`coverage.planned` 中的步骤尚未执行。
{% if cookiecutter.starter != 'plugin' %}
## 原稿

- 编辑正文或资源前阅读 `manuscript/AGENTS.md`，核对 `manuscript/main.md` 和 `manuscript/defaults.yml`。
- 快速检查时运行 `uv run typeast parse manuscript/main.md`，执行至 `post-parse` 并校验参数。需要中间稿时运行 `uv run typeast render manuscript/main.md`，输出路径必须尚不存在。
- 需要成品时直接运行 `uv run typeast publish manuscript/main.md`，核对 `output/main.docx` 与 `output/main.build.json` 中的 `renderer.transform`、`renderer.write` 和 `renderer.layout` 数组。成品和报告不提交到 Git。
- 用 `uv run typeast clean --dry-run` 预览清理范围。清理会删除 `output/` 内的所有内容，包括手工修改的文档和审阅副本。
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## 插件

- 用 `from typeast import hook, renderer, toolkit` 导入装饰器和辅助工具。用 `toolkit.text(..., nonempty=True)` 校验最终生效的标签。选择器规则用 `@renderer.transform`、`@renderer.write` 或 `@renderer.layout` 声明。文档回调用 `@hook.post_render` 等装饰器声明，按名称加入队列。从 `typeast.builtins` 导入 Markdown 辅助函数，用 `typeast.workspace` 发布文档。
- 随插件分发 `src/{{ cookiecutter.__module }}/presets/reading.yml`，在使用插件的工作区验证 `include` 引用。
- 扩展参数放在 `params.<类别>.<名称>` 下。同一阶段的规则名在所有插件中必须唯一。通过 `typeast inspect renderer transform::reading-note` 核对声明的命令行选项。
- 编辑 `src/{{ cookiecutter.__module }}/` 或 `tests/` 前阅读 `src/AGENTS.md`。在 `__init__.py` 注册扩展。
- 运行 `uv run typeast inspect renderer transform::reading-note` 和 `uv run python -m unittest discover -s tests -v`，测试使用虚构语料。
{% endif %}
## 环境与交接

已有 uv 锁文件时运行 `uv sync --locked`。使用 Poetry 时，克隆后运行 `poetry install --no-root`，后续将 `uv run` 换成 `poetry run`。使用 Conda 或 venv 时，在已激活环境中省略 `uv run`。交接时说明修改内容、执行的命令和未完成的检查。
{% endif -%}
