{% if cookiecutter.language == 'en' -%}
# {{ cookiecutter.__slug }} workspace guidelines

Run commands from the project root. Read `[tool.typeast]` in `pyproject.toml` first. Keep the existing environment manager, dependencies and build settings.

For `init`, `parse`, `inspect`, `render` and `publish` with `--json`, read one UTF-8 JSON object from stdout on exit codes `0`, `1` and `2`. On `2`, follow the `invalid_arguments` hint and correct the command before editing any files. For `render` and `publish`, read `stage` and `outputs` before opening any report. Follow the actual paths when `warnings` includes `output_renamed`. If a hook and the report update both fail, read `diagnostics` in order.

{% if cookiecutter.starter == 'plugin' %}Run document commands in a consuming workspace. Replace `entry.md` with its actual entry path. {% endif %}To inspect the assembled AST, run `typeast parse {% if cookiecutter.starter == 'plugin' %}entry.md{% else %}manuscript/main.md{% endif %} -o output/main.ast.json --json`. The new file contains standard Pandoc JSON. Choose an unused path and check `output` on stdout even if input cleanup fails.

Check `schema_version` before reading results. CLI JSON and build reports both use version 3 and are versioned separately. Read `hooks` in queue order. Look up each full Renderer identifier in `renderer.definitions`.

Run `typeast inspect pipeline {% if cookiecutter.starter == 'plugin' %}entry.md{% else %}manuscript/main.md{% endif %} --json` to check the plan. The preview runs through `post-parse`. Adding `--final` also executes `pre-render`, Transform and deferred callbacks. Read all `diagnostics` and confirm preview conflicts in `warnings` with `--final`. Check `coverage.executed` for completed steps. Steps under `coverage.planned` have not run.
{% if cookiecutter.starter != 'plugin' %}
## Manuscripts

- Read `manuscript/AGENTS.md` before editing chapters or assets. Review `manuscript/main.md` and `manuscript/defaults.yml`.
- For quick feedback run `uv run typeast parse manuscript/main.md`. It runs through `post-parse` and checks parameters. For an intermediate DOCX run `uv run typeast render manuscript/main.md` with an unused path.
- For the final document run `uv run typeast publish manuscript/main.md` directly. Verify the actual output (normally `output/main.docx`) and the report with the same stem (normally `output/main.build.json`). Check `status`, any `warnings`, `hooks` and the `renderer.transform`, `renderer.write` and `renderer.layout` arrays. Keep generated documents and reports out of Git.
- Preview cleanup with `uv run typeast clean --dry-run`. Cleaning removes everything in `output/`, including manual edits and review copies.
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## Plugins

- Use `from typeast import hook, renderer, toolkit`. Validate the resolved label with `toolkit.text(..., nonempty=True)`. Match nodes with `@renderer.transform`, `@renderer.write` or `@renderer.layout`. Queue document callbacks such as `@hook.post_render` by their declared name. Use `typeast.builtins` for Markdown helpers and `typeast.workspace` for publication.
- Ship `src/{{ cookiecutter.__module }}/presets/reading.yml` with the plugin. Test its `include` from the consumer workspace.
- Keep runtime values in `params.<kind>.<name>`. Rule names must be unique within each stage across plugins. Check declared CLI flags with `typeast inspect renderer transform::reading-note`.
- Read `src/AGENTS.md` before editing `src/{{ cookiecutter.__module }}/` or `tests/`. Register extensions in `__init__.py`.
- Check entry-relative assets against `ctx.resource_base` in AST hooks. Keep temporary files available through the last read and clean them up in the plugin.
- Run `uv run typeast inspect renderer transform::reading-note` and `uv run python -m unittest discover -s tests -v`. Use synthetic inputs.
{% endif %}
## Environment and handoff

With uv, use `uv sync --locked` for a checked-in lockfile. With Poetry, run `poetry install --no-root` after cloning and replace `uv run` with `poetry run`. In an active Conda or venv environment, omit `uv run`. Report changed files, commands and any checks skipped.
{% else -%}
# {{ cookiecutter.__slug }} 工作区协作约定

在项目根目录运行命令。先阅读 `pyproject.toml` 的 `[tool.typeast]`，保留已有的环境管理工具、依赖和构建配置。

`init`、`parse`、`inspect`、`render` 和 `publish` 加 `--json` 时，退出码为 `0`、`1` 或 `2` 都从 stdout 读取一个 UTF-8 JSON 对象。退出码为 `2` 时，根据 `invalid_arguments` 的提示先修正命令，避免误改文件。`render` 和 `publish` 执行后先读 `stage` 和 `outputs` 再打开报告。若 `warnings` 包含 `output_renamed`，请使用本次返回的实际路径。若 Hook 和报告更新都失败，按顺序检查 `diagnostics`。

{% if cookiecutter.starter == 'plugin' %}文档命令在使用插件的工作区运行，请将 `entry.md` 替换为实际入口。{% endif %}如需查看组装后的 AST，运行 `typeast parse {% if cookiecutter.starter == 'plugin' %}entry.md{% else %}manuscript/main.md{% endif %} -o output/main.ast.json --json`。标准 Pandoc JSON 写入新文件，路径必须尚不存在。输入清理失败时也要检查标准输出中的 `output`。

读取结果前先核对 `schema_version`。CLI JSON 和构建报告当前都用版本 3，各自独立计数。按队列顺序读取 `hooks`。用完整的 Renderer 标识在 `renderer.definitions` 中查找定义。

用 `typeast inspect pipeline {% if cookiecutter.starter == 'plugin' %}entry.md{% else %}manuscript/main.md{% endif %} --json` 检查计划。预览执行至 `post-parse`，加 `--final` 还会执行 `pre-render`、Transform 和延迟回调。逐项处理 `diagnostics`，用 `--final` 核实 `warnings` 中的预览冲突。`coverage.executed` 列出已完成的步骤，`coverage.planned` 中的步骤尚未执行。
{% if cookiecutter.starter != 'plugin' %}
## 原稿

- 编辑正文或资源前阅读 `manuscript/AGENTS.md`，核对 `manuscript/main.md` 和 `manuscript/defaults.yml`。
- 快速检查时运行 `uv run typeast parse manuscript/main.md`，执行至 `post-parse` 并校验参数。需要中间稿时运行 `uv run typeast render manuscript/main.md`，输出路径必须尚不存在。
- 需要成品时直接运行 `uv run typeast publish manuscript/main.md`，按实际输出路径核对成品和同名报告，通常为 `output/main.docx` 与 `output/main.build.json`。检查 `status`、可能出现的 `warnings`、按阶段分组的 `hooks` 和 `renderer.transform`、`renderer.write` 和 `renderer.layout` 数组。成品和报告不提交到 Git。
- 用 `uv run typeast clean --dry-run` 预览清理范围。清理会删除 `output/` 内的所有内容，包括手工修改的文档和审阅副本。
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## 插件

- 用 `from typeast import hook, renderer, toolkit` 导入装饰器和辅助工具。用 `toolkit.text(..., nonempty=True)` 校验最终生效的标签。选择器规则用 `@renderer.transform`、`@renderer.write` 或 `@renderer.layout` 声明。文档回调用 `@hook.post_render` 等装饰器声明，按名称加入队列。从 `typeast.builtins` 导入 Markdown 辅助函数，用 `typeast.workspace` 发布文档。
- 随插件分发 `src/{{ cookiecutter.__module }}/presets/reading.yml`，在使用插件的工作区验证 `include` 引用。
- 扩展参数放在 `params.<类别>.<名称>` 下。同一阶段的规则名在所有插件中必须唯一。通过 `typeast inspect renderer transform::reading-note` 核对声明的命令行选项。
- 编辑 `src/{{ cookiecutter.__module }}/` 或 `tests/` 前阅读 `src/AGENTS.md`。在 `__init__.py` 注册扩展。
- 在 AST Hook 中用 `ctx.resource_base` 检查相对入口目录的资源。插件负责让临时文件保留到最后一次读取，之后再清理。
- 运行 `uv run typeast inspect renderer transform::reading-note` 和 `uv run python -m unittest discover -s tests -v`，测试使用虚构语料。
{% endif %}
## 环境与交接

已有 uv 锁文件时运行 `uv sync --locked`。使用 Poetry 时，克隆后运行 `poetry install --no-root`，后续将 `uv run` 换成 `poetry run`。使用 Conda 或 venv 时，在已激活环境中省略 `uv run`。交接时说明修改内容、执行的命令和未完成的检查。
{% endif -%}
