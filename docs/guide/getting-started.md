# Quick Start

Typeast requires **Python 3.10 or later**. Installation automatically bundles Pandoc (`pypandoc-binary`) and the `typeast init` workspace starter (`cookiecutter`), so you can create and build your first Word document without cloning the repository.

## 1. Install Typeast

Install Typeast from PyPI (use `--pre` while `0.2.x` is in pre-release) using your preferred Python environment manager:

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
- **Standalone authoring**: Standard `venv` + `pip` or `uv tool install` gets you running with minimal setup—`typeast init` works out of the box with no extra install.
- **Team / plugin workspaces**: For projects with custom plugins or strict layout reproducibility, use **`uv`** or **`Poetry`** with a lockfile (`uv.lock` / `poetry.lock`).
- **Windows desktop Word automation**: `pip install --pre "typeast[word]"` adds `pywin32` (requires desktop Microsoft Word on Windows) for `word-update`, `close-output`, `export-pdf`, and Word pagination hooks. Basic DOCX generation works cross-platform without Word.
:::

## 2. Create and publish your first workspace (`typeast init`)

Run `typeast init` interactively, or pass explicit arguments for scripts and AI agents:

```sh
typeast init                                                  # Interactive prompts
typeast init my-report                                        # Non-interactive defaults (en, markdown)
cd my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

Open `output/main.docx` to view the generated Word document, and inspect `output/main.build.json` for timings and diagnostics (review local paths before sharing).

Keep the root of `manuscript/` clean with only `AGENTS.md` and `main.md` (freely renameable); place chapters under `manuscript/chapters/` and link them from `manuscript/main.md`. Shared styles live in `defaults.yml`.

### Choosing a starter and language

Passing any template argument (`project_slug`, `--starter`, `--lang`), `--no-input`, or `--json` skips interactive prompts automatically:

- `project_slug` — target directory name (default: `my-report`)
- `--lang` — `en` or `zh-CN` (shorthand `zh`)
- `--starter` — `markdown` (built-ins only, with an inactive local plugin ready to enable later) or `renderer` (enables a local plugin with a styled `reading-note` block)
- `-o` / `--output-dir` — parent directory (default: `.`)
- `--overwrite` — overwrite an existing target directory
- `--json` — emit structured JSON (`schema_version: 1`)

To create a workspace with the plugin starter non-interactively:

```sh
typeast init book-club --starter renderer --lang en
cd book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

The scaffold places `pyproject.toml` at the root (ready for `pip install -e .`, `uv sync`, `poetry install`, and custom `[project.scripts]` commands), includes an isolated plugin test in `tests/test_plugin.py`, and generates bilingual READMEs plus scoped `AGENTS.md` files (`AGENTS.md`, `manuscript/AGENTS.md`, `src/AGENTS.md`).

::: tip Trying the repository sample directly
If you are working inside a local Typeast Git checkout, you can also run `typeast check examples/pages/report.md` and `typeast publish examples/pages/report.md`.
:::

## 3. Explore built-in extensions offline

Typeast bundles its own help topics inside the wheel:

```sh
typeast inspect                                # List all parsers, renderers, layouts, hooks & styles
typeast inspect renderers markdown             # Full English help for markdown
typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
typeast inspect pipeline manuscript/main.md --json
```

## Entry points at a glance

- `typeast` / `python -m typeast` / `python -m typeast.workspace` — run workspace commands (`init`, `inspect`, `check`, `render`, `publish`, `verify`, `clean`).
- `python -m typeast.engine` — standalone low-level expansion and DOCX export without a workspace.
