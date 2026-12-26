{% if cookiecutter.language == 'zh-CN' -%}
# 插件开发约定（`src/`）

- 在 `src/{{ cookiecutter.__module }}/renderers.py` 修改 `reading-note`。新扩展在同包的 `__init__.py` 中通过 `Plugin.install(engine)` 和 `engine.register(...)` 注册。
- 本地插件通过 `path = "src"` 加载，包内使用相对导入。用 `ctx.params` 和 `ctx.path` 读取作者提供的配置与资源，避免硬编码文件名。
- 在 `tests/test_plugin.py` 中使用临时目录和虚构内容。运行 `uv run python -m unittest discover -s tests -v`。
{% if cookiecutter.starter == 'combined' -%}
- 同时检查 `manuscript/chapters/next-steps.md` 中的示例和全文成品。
{% else -%}
- 分发前用 `uv build --wheel` 构建，在独立环境中安装并检查插件。打包时核对帮助和素材均已包含。
{% endif -%}
{% else -%}
# Plugin development guidelines (`src/`)

- Edit `reading-note` in `src/{{ cookiecutter.__module }}/renderers.py`. Register extensions via `engine.register(...)` in `Plugin.install(engine)` in the adjacent `__init__.py`.
- Use relative imports with `path = "src"`. Resolve author settings and assets using `ctx.params` and `ctx.path`. Avoid hardcoded file names.
- Use temporary directories and synthetic inputs in `tests/test_plugin.py`. Run `uv run python -m unittest discover -s tests -v`.
{% if cookiecutter.starter == 'combined' -%}
- Also verify the example in `manuscript/chapters/next-steps.md` and the full document.
{% else -%}
- Before distribution, run `uv build --wheel`, install the wheel in a separate environment and verify the plugin, including packaged help and assets.
{% endif -%}
{% endif -%}
