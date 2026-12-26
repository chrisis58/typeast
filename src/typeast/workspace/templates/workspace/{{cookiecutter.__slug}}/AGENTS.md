{% if cookiecutter.language == 'zh-CN' -%}
# {{ cookiecutter.__slug }} 工作区协作约定

从工作区根目录运行命令，改动前先查看 `pyproject.toml` 中的 `[tool.typeast]`、`manuscript/defaults.yml` 和 `manuscript/main.md`。

- 编辑 `manuscript/` 下的原稿与资源时，先阅读 `manuscript/AGENTS.md`。
- 编辑 `src/` 下的插件代码或 `tests/` 下的测试时，先阅读 `src/AGENTS.md`。
- `output/` 和 `.typeast/` 由构建器管理，不要手改成品 DOCX，也不要把构建报告中的本地路径提交到仓库。

## 验证与交接

1. 首次运行或修改 `pyproject.toml` 后执行 `uv sync`，将 `uv.lock` 纳入版本控制。已有锁文件时用 `uv sync --locked` 复现环境。
2. 运行 `uv run typeast check manuscript/main.md` 检查配置、组合链接和绑定；运行 `uv run typeast publish manuscript/main.md` 核对 `output/main.docx` 与 `output/main.build.json`。
3. 改动插件后运行 `uv run python -m unittest discover -s tests -v`。
4. 交接时说明修改了哪些源文件、执行了哪些检查及未在 Word 中实机查看的项目。
{% else -%}
# {{ cookiecutter.__slug }} workspace guidelines

Run commands from the workspace root and review `[tool.typeast]` in `pyproject.toml`, `manuscript/defaults.yml`, and `manuscript/main.md` before making changes.

- Read `manuscript/AGENTS.md` before editing manuscripts or assets in `manuscript/`.
- Read `src/AGENTS.md` before editing plugin code in `src/` or tests in `tests/`.
- Typeast manages `output/` and `.typeast/`. Edit source files instead of generated DOCX files, and keep build reports with local paths out of version control.

## Verification and handoff

1. Run `uv sync` and track `uv.lock` in version control on first setup or after changing `pyproject.toml`. Use `uv sync --locked` to reproduce a checked-in environment.
2. Run `uv run typeast check manuscript/main.md` to validate configuration, composition links and bindings, then `uv run typeast publish manuscript/main.md` to verify `output/main.docx` and `output/main.build.json`.
3. Run `uv run python -m unittest discover -s tests -v` after editing plugin code.
4. Report changed files, commands run, and whether the rendered layout was inspected in Word.
{% endif -%}
