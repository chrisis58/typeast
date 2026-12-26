{% if cookiecutter.language == 'en' -%}
# {{ cookiecutter.__slug }} workspace guidelines

Run commands from the workspace root and review `[tool.typeast]` in `pyproject.toml`, `manuscript/defaults.yml`, and `manuscript/main.md` before making changes.

- Read `manuscript/AGENTS.md` before editing manuscripts or assets in `manuscript/`.
- Read `src/AGENTS.md` before editing plugin code in `src/` or tests in `tests/`.
- Typeast manages `output/` and `.typeast/`. Edit source files instead of generated DOCX files, and keep build reports with local paths out of version control.

## Verification and handoff

1. Keep the workspace's environment manager. With uv, commit `uv.lock` and use `uv sync --locked` for a checked-in lockfile. In an active Conda or venv environment, omit `uv run`. For a clone using the template's packaging settings, `python -m pip install -e .` installs project dependencies. With Poetry 2, run `poetry install --no-root` in a fresh clone, then `poetry run typeast check manuscript/main.md` and `poetry run typeast publish manuscript/main.md`. Replace `uv run` with `poetry run` below.
2. Run `uv run typeast check manuscript/main.md` to validate configuration, composition links and bindings, then `uv run typeast publish manuscript/main.md` to verify `output/main.docx` and `output/main.build.json`.
3. Run `uv run python -m unittest discover -s tests -v` after editing plugin code.
4. Report changed files, commands run, and whether the rendered layout was inspected in Word.
{% else -%}
# {{ cookiecutter.__slug }} 工作区协作约定

从工作区根目录运行命令，改动前先查看 `pyproject.toml` 中的 `[tool.typeast]`、`manuscript/defaults.yml` 和 `manuscript/main.md`。

- 编辑 `manuscript/` 下的原稿与资源时，先阅读 `manuscript/AGENTS.md`。
- 编辑 `src/` 下的插件代码或 `tests/` 下的测试时，先阅读 `src/AGENTS.md`。
- `output/` 和 `.typeast/` 由构建器管理，不要手改成品 DOCX，也不要把构建报告中的本地路径提交到仓库。

## 验证与交接

1. 沿用项目选择的环境。使用 uv 时提交 `uv.lock`，已有锁文件时用 `uv sync --locked`。使用 Conda 或 venv 时，在已激活的环境中省略 `uv run`。克隆使用模板默认打包配置的项目后，可用 `python -m pip install -e .` 安装项目依赖。使用 Poetry 2 时，克隆后运行 `poetry install --no-root`，再执行 `poetry run typeast check manuscript/main.md` 和 `poetry run typeast publish manuscript/main.md`。后续将 `uv run` 换成 `poetry run`。
2. 运行 `uv run typeast check manuscript/main.md` 检查配置、组合链接和绑定，再运行 `uv run typeast publish manuscript/main.md` 核对 `output/main.docx` 与 `output/main.build.json`。
3. 改动插件后运行 `uv run python -m unittest discover -s tests -v`。
4. 交接时说明修改了哪些源文件、执行了哪些检查及未在 Word 中实机查看的项目。
{% endif -%}
