# Quick Start

Typeast requires **Python 3.10 or later**. Installation automatically bundles Pandoc via `pypandoc-binary`, so you do not need to install Pandoc separately.

## 1. Install Typeast

Install Typeast from PyPI (use `--pre` while `0.2.0a0` is a pre-release) using your preferred Python environment manager:

::: code-group

```powershell [pip (Windows PowerShell)]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
```

```bash [pip (Linux / macOS)]
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
```

```bash [uv]
uv add --prerelease=allow typeast
# Or install globally as a CLI tool:
uv tool install --prerelease=allow typeast
```

```bash [Poetry]
poetry add --allow-prereleases typeast
```

:::

::: tip Choosing an environment tool & optional extras
- **Standalone authoring**: Standard `venv` + `pip` or `uv tool install` gets you running with minimal setup.
- **Team / plugin workspaces**: For projects with custom plugins or strict layout reproducibility, use **`uv`** or **`Poetry`** with a lockfile (`uv.lock` / `poetry.lock`).
- **Workspace scaffolding**: `pip install --pre "typeast[templates]"` (or `pip install ".[templates]"` in a local checkout) adds Cookiecutter.
- **Windows desktop Word automation**: `pip install --pre "typeast[word]"` adds `pywin32` (requires desktop Microsoft Word on Windows) for `word-update`, `close-output`, `export-pdf`, and Word pagination hooks. Basic DOCX generation works cross-platform without Word.
:::

## 2. Build the sample workspace

From a local Typeast checkout, preflight and publish the included sample manuscript:

```sh
python -m pip install .
typeast check examples/pages/report.md
typeast publish examples/pages/report.md
```

For the Simplified Chinese sample:

```sh
typeast check examples/pages/report.zh-CN.md
typeast publish examples/pages/report.zh-CN.md
```

The sample workspace reads `examples/workspace.yml`, assembles the chapters listed in `examples/pages/report.md`, and writes:

- `examples/output/report.docx` — the editable Word document
- `examples/output/report.build.json` — the structured build report (review local paths before sharing)

## 3. Start your own workspace with Cookiecutter

From a Typeast checkout in an active Python 3.10+ environment, scaffold a standalone workspace next to the repository:

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input
cd ../my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

Open `output/main.docx`. Keep `manuscript/` root clean with only `AGENTS.md` and `main.md` (freely renameable); place chapters under `manuscript/chapters/` and link them from `manuscript/main.md`. Shared styles live in `defaults.yml`.

### Choosing a starter and language

Omit `--no-input` to interactively choose:

- `project_slug` — target directory name (default: `my-report`)
- `language` — `en` or `zh-CN`
- `starter` — `markdown` (built-ins only, with an inactive local plugin ready to enable later) or `renderer` (enables a local plugin with a styled `reading-note` block)

To create a workspace with the plugin starter non-interactively:

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=en
cd ../book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

The scaffold places `pyproject.toml` at the root (ready for `pip install -e .`, `uv sync`, `poetry install`, and custom `[project.scripts]` commands), includes an isolated plugin test in `tests/test_plugin.py`, and generates bilingual READMEs plus scoped `AGENTS.md` files (`AGENTS.md`, `manuscript/AGENTS.md`, `src/AGENTS.md`).

## 4. Explore built-in extensions offline

Typeast bundles its own help topics inside the wheel:

```sh
typeast inspect                                # List all parsers, renderers, layouts, hooks & styles
typeast inspect renderers markdown             # Full English help for markdown
typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
typeast inspect pipeline examples/pages/report.md --json
```

## Entry points at a glance

- `typeast` / `python -m typeast` / `python -m typeast.workspace` — run workspace commands (`inspect`, `check`, `render`, `publish`, `verify`, `clean`).
- `python -m typeast.engine` — standalone low-level expansion and DOCX export without a workspace.
