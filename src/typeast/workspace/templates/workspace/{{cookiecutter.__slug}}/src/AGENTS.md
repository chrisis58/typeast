{% if cookiecutter.language == 'zh-CN' -%}
# 插件开发约定（`src/`）

- 在 `src/{{ cookiecutter.__module }}/presets/reading.yml` 维护预设。检查 wheel 中是否有该文件，并在安装后验证 `include: {{ cookiecutter.__module }}::presets/reading.yml`。
- 从 `typeast` 导入 `renderer`、`hook`、`toolkit`、`RenderPipeline` 和上下文类型。整份文档的回调可用 `@hook.post_render` 声明，在 `build.post-render` 中按名称调度。直接向 `install(engine)` 接收的管线注册，沿用宿主的默认配置。只在需要具体辅助函数时导入 `typeast.builtins`，测试中的 `publish` 从 `typeast.workspace` 导入。
- 在 `src/{{ cookiecutter.__module }}/renderer.py` 维护 `@renderer.transform`、`@renderer.write` 和 `@renderer.layout` 三条规则。新扩展在同包的 `__init__.py` 中通过 `Plugin.install(engine)` 和 `engine.register(...)` 注册。
- 本地插件通过 `path = "src"` 加载，包内使用相对导入。通过 `ctx.meta` 读取业务字段，`ctx.meta.param("label")` 读取本扩展的参数，`ctx.meta.inject("reading.label", default="提示")` 读取共享值。
- 用 `typeast inspect renderer --json` 核对同一类型的名称是否唯一。声明时写 `name="reading-note"`，查询时用 `transform::reading-note`。只有无歧义时才能省略类型。覆盖同类操作时使用相同的 `key`。用 `from typeast import pandoc` 调用引擎选定的 Pandoc。
- 用 `toolkit.text(value, "reading-note.label", nonempty=True)` 校验标签。用 `toolkit.plain(node)` 提取 Pandoc 文本。
- 解析本地资源时，Renderer 规则用 `toolkit.resource_path(ctx.path, value)`，Parser 和 `pre-parse` 用 `toolkit.resource_path(ctx.template.path, value)`。`post-parse` 和 `pre-render` 用 `ctx.resource_base / value` 从入口目录读取文件。在 AST 中尽量保留相对引用。插件负责创建临时文件，并在最后一次读取后清理。
- 通过装饰器的 `cli={"--note-label": CliOption("label")}` 声明选项。测试局部 Div 值优先于命令行传入的默认值。检查 `--json` 诊断时，区分命令行用法错误 `invalid_arguments` 和扩展选项值错误 `invalid_option`。
- `parse` 执行至 `post-parse` 并校验来源参数。在使用插件的工作区用 `typeast inspect pipeline entry.md --json` 预览匹配，用 `--final` 核实 `warnings` 中的冲突，并逐项查看 `diagnostics`。`coverage.planned` 中的 Write 和 Layout 原生回调需用 `render` 或 `publish` 验证。
- 可继续执行时，用 `ctx.warn(code, message, field=..., hint=...)` 发出结构化警告。用 `ctx.log.warning(...)` 写普通日志。测试 `--json` 结果和报告中的 `warnings`，检查来源与出现次数。测试提供器清理失败时，一并核对 `coverage.executed` 和 `diagnostics` 的顺序。
- 从 `typeast.workspace` 导入 `parse`，用 `tree = parse(source)` 获取内存 AST。从 `typeast` 导入 `read_source`，用 `read_source(source, tree)` 查询来源和局部参数。CLI 的 `-o` 仅导出标准 Pandoc JSON。
- 在 LOAD 前通过源文件或覆盖参数设置 `build`、`profiles` 和 `include`。需要跨进程渲染时，用 `tree.to_json()` 保存快照，核对 `typeast.input` 中的提供器和可选版本，从 `typeast.workspace` 导入 `ParsedDocument` 和 `render_bytes`，验证 `render_bytes(ParsedDocument.from_json(snapshot))`。
- 在 `tests/test_plugin.py` 中使用临时目录和虚构内容。运行 `uv run python -m unittest discover -s tests -v`。
{% if cookiecutter.starter == 'combined' -%}
- 同时检查 `manuscript/chapters/next-steps.md` 中的示例和全文成品。
{% else -%}
- 分发前用 `uv build --wheel` 构建，在独立环境中安装并检查插件。打包时核对帮助和素材均已包含。
{% endif -%}
{% else -%}
# Plugin development guidelines (`src/`)

- Keep the preset at `src/{{ cookiecutter.__module }}/presets/reading.yml`. Verify the wheel contains it and `include: {{ cookiecutter.__module }}::presets/reading.yml` works after installation.
- Import `renderer`, `hook`, `toolkit`, `RenderPipeline` and context types from `typeast`. Declare whole-document callbacks with decorators such as `@hook.post_render` and schedule them in `build.post-render`. Register with the pipeline passed to `install(engine)` so the host keeps its defaults. Import specific helpers from `typeast.builtins` only when needed and `publish` from `typeast.workspace` in tests.
- Use `@renderer.transform`, `@renderer.write` and `@renderer.layout` in `src/{{ cookiecutter.__module }}/renderer.py`. Register extensions via `engine.register(...)` in `Plugin.install(engine)` in the adjacent `__init__.py`.
- Use relative imports with `path = "src"`. Use `ctx.meta` for document fields, `ctx.meta.param("label")` for private options and `ctx.meta.inject("reading.label", default="Note")` for shared values.
- Check name uniqueness within each type with `typeast inspect renderer --json`. Declare `name="reading-note"` and query `transform::reading-note`. Use short names only when unambiguous. Use a shared `key` for competing rules. Import `pandoc` from `typeast` to use the engine’s Pandoc executable.
- Validate labels with `toolkit.text(value, "reading-note.label", nonempty=True)`. Use `toolkit.plain(node)` for Pandoc text.
- Resolve local files with `toolkit.resource_path(ctx.path, value)` in Renderer rules and `toolkit.resource_path(ctx.template.path, value)` in a Parser or `pre-parse`. Use `ctx.resource_base / value` for entry-relative files in `post-parse` and `pre-render`. Prefer relative references in the AST. Plugins create their own temporary files and clean them up after the last read.
- Declare flags on the decorator with `cli={"--note-label": CliOption("label")}`. Test that a local Div value wins over a command-line default. In `--json` diagnostics, distinguish CLI usage errors (`invalid_arguments`) from invalid extension values (`invalid_option`).
- `parse` runs through `post-parse` and checks source parameters. In a consuming workspace run `typeast inspect pipeline entry.md --json`, confirm conflicts from `warnings` with `--final` and review all `diagnostics`. Test native Write and Layout callbacks listed in `coverage.planned` with `render` or `publish`.
- Use `ctx.warn(code, message, field=..., hint=...)` for recoverable issues and `ctx.log.warning(...)` for ordinary log lines. Test the location and count of `warnings` in `--json` results and reports. When testing provider cleanup failures, also check `coverage.executed` and the order of `diagnostics`.
- Import `parse` from `typeast.workspace` and use `tree = parse(source)` for the in-memory AST. Import `read_source` from `typeast` and use `read_source(source, tree)` for source paths and local parameters. CLI `-o` exports only standard Pandoc JSON.
- Set `build`, `profiles` and `include` in the source or overrides before LOAD. For cross-process rendering, save a snapshot with `tree.to_json()` and check the provider and optional version in `typeast.input`. Import `ParsedDocument` and `render_bytes` from `typeast.workspace` and verify `render_bytes(ParsedDocument.from_json(snapshot))`.
- Use temporary directories and synthetic inputs in `tests/test_plugin.py`. Run `uv run python -m unittest discover -s tests -v`.
{% if cookiecutter.starter == 'combined' -%}
- Also verify the example in `manuscript/chapters/next-steps.md` and the full document.
{% else -%}
- Before distribution, run `uv build --wheel`, install the wheel in a separate environment and verify the plugin, including packaged help and assets.
{% endif -%}
{% endif -%}
