{% if cookiecutter.language == 'zh-CN' -%}
# 插件开发约定（`src/`）

{% if cookiecutter.starter == 'renderer' -%}
- 当前工作区已启用本地插件 `{{ cookiecutter.__module }}`，详见 `src/{{ cookiecutter.__module }}/renderers.py` 与 `manuscript/chapters/next-steps.md` 中的 `reading-note` 示例。
{% else -%}
- 当前工作区默认仅使用内置扩展。启用本地插件时，在根目录运行 `uv sync` 并取消 `pyproject.toml` 中 `[[tool.typeast.plugins]]` 与 `factory` 两行的注释。
{% endif -%}
- 在 `src/{{ cookiecutter.__module }}/` 中编写 `@renderer`、`@layout`、`@parser` 或 Hook，并在 `src/{{ cookiecutter.__module }}/__init__.py` 的 `Plugin.install(engine)` 中统一通过 `engine.register(...)` 注册。
- 插件代码不得硬编码 `manuscript/` 中的具体文件名，应通过 `ctx.params`、`ctx.inject(..., default=...)`、`ctx.path` 与 `resource_path(...)` 工作。
- 随插件分发的固定素材放入 `src/{{ cookiecutter.__module }}/assets/`，离线帮助放入 `src/{{ cookiecutter.__module }}/docs/` 并在 `pyproject.toml` 声明 `[tool.setuptools.package-data]`；工作区自定义命令行可在 `[project.scripts]` 注册。
- 改动插件后用 `uv run typeast inspect renderers reading-note`（或新扩展名）核对注册，并运行 `uv run python -m unittest discover -s tests -v`（测试须使用临时目录与虚构语料，不依赖真实 `manuscript/`）。
{% else -%}
# Plugin development guidelines (`src/`)

{% if cookiecutter.starter == 'renderer' -%}
- The local plugin `{{ cookiecutter.__module }}` is active; see `src/{{ cookiecutter.__module }}/renderers.py` and the `reading-note` example in `manuscript/chapters/next-steps.md`.
{% else -%}
- This workspace uses built-ins by default. To enable the local plugin, run `uv sync` from the workspace root and uncomment the `[[tool.typeast.plugins]]` and `factory` lines in `pyproject.toml`.
{% endif -%}
- Implement `@renderer`, `@layout`, `@parser`, or hook handlers under `src/{{ cookiecutter.__module }}/` and register them in `Plugin.install(engine)` via `engine.register(...)` in `src/{{ cookiecutter.__module }}/__init__.py`.
- Never hardcode specific chapter paths under `manuscript/`; rely on `ctx.params`, `ctx.inject(..., default=...)`, `ctx.path`, and `resource_path(...)`.
- Place fixed plugin assets under `src/{{ cookiecutter.__module }}/assets/` and packaged help under `src/{{ cookiecutter.__module }}/docs/` with `[tool.setuptools.package-data]` in `pyproject.toml`. Register workspace CLI commands under `[project.scripts]`.
- After editing plugin code, inspect registration with `uv run typeast inspect renderers reading-note` (or your extension name) and run `uv run python -m unittest discover -s tests -v` using isolated temporary inputs rather than real `manuscript/`.
{% endif -%}
