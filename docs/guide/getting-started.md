# Quick Start

Typeast requires **Python 3.10+** and includes Pandoc. Choose one environment and run `typeast init .` once in a new directory or an existing Python project.

## 1. Create and publish a workspace

Open the project root in a terminal or create a directory for the workspace.

```sh
mkdir my-report
cd my-report
```

**We recommend uv** for the shortest setup. Select the tab for your environment and run only that block. `init .` and the default entry require Typeast 0.2.0a3 or a development build. If your package index still serves 0.2.0a2, use the [local checkout instructions](#local-checkout).

::: code-group

```sh [uv (recommended)]
uvx typeast init .
uv run typeast publish
```

```sh [Conda]
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init .
typeast publish
```

```bash [venv · Bash / Zsh]
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init .
typeast publish
```

```powershell [venv · PowerShell]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init .
typeast publish
```

```sh [Poetry 2]
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init .
poetry run typeast publish
```

:::

Open `output/main.docx`. For subsequent builds, repeat just the last command in your tab.

- **[uv](https://docs.astral.sh/uv/getting-started/installation/)** runs `uvx` in an isolated tool environment. The first `uv run` creates and syncs `.venv` and writes `uv.lock`. Commit the lockfile and run `uv sync --locked` on other machines. To update the engine, run `uv lock --upgrade-package typeast` followed by `uv sync --locked`.
- **[Conda](https://docs.conda.io/projects/conda/en/stable/user-guide/tasks/manage-environments.html) and [venv](https://docs.python.org/3/library/venv.html)** use the same active environment for initialization and publication. If you already have one with Python and pip, start at `python -m pip install`.
- **[Poetry 2](https://python-poetry.org/docs/cli/#add)** installs and runs Typeast in the project environment. Skip `poetry init -n` if you already have a `pyproject.toml`. If you already added Typeast, start at `poetry run typeast init .`. Commit `poetry.lock`.

### Existing Python projects

`init .` appends `[tool.typeast]` to an existing `pyproject.toml`. It leaves comments, dependencies, the build backend and package discovery settings intact. Add Typeast with your project's package manager. For example, in an existing uv project, run `uv add "typeast>=0.2.0a3.dev0,<0.3"`, `uv run typeast init .` and `uv run typeast publish`.

If `[tool.typeast]` already exists, use the existing workspace. Conflicting manuscript or plugin files stop initialization before any files are written. See the [CLI reference](../reference/cli) for preserved files and the scope of `--overwrite`.

### Existing workspaces and local plugins {#local-plugins}

To try the local renderer on your first build, add `--starter renderer` to the initialization command. For example, use `poetry run typeast init . --starter renderer` with Poetry. The starter sets `path = "src"` in `[[tool.typeast.plugins]]` so Typeast loads the plugin directly. Both publishing and running `tests/test_plugin.py` work without installing the workspace package. See [workspace configuration](./workspace-and-config).

For a fresh clone, skip `init` and run these commands from the workspace root.

| Environment | Install dependencies | Publish |
| --- | --- | --- |
| uv | `uv sync --locked` with a checked-in `uv.lock` or `uv sync` otherwise | `uv run typeast publish` |
| Conda or venv | `python -m pip install -e .` in the active environment for projects using the template's packaging settings | `typeast publish` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish` |

For the remaining examples, replace `uv run` with `poetry run` for Poetry or omit it under Conda or venv.

### Run from a local checkout {#local-checkout}

If the engine checkout is at `../typeast`, choose one of these command groups in the workspace directory. Skip `poetry init -n` if `pyproject.toml` already exists.

::: code-group

```sh [uv]
uv run --project ../typeast typeast init .
uv add --editable ../typeast
uv run typeast publish
```

```sh [Poetry 2]
poetry init -n
poetry add ../typeast
poetry run typeast init .
poetry run typeast publish
```

:::

Under Conda or venv, replace the PyPI installation command above with `python -m pip install -e ../typeast`.

## 2. Build and edit the manuscript

Inspect `output/main.build.json` for timings and diagnostics. Review any local paths before sharing the report. Basic DOCX generation works without Word. For Word automation on Windows with desktop Word installed, use `uv add "typeast[word]"`, `poetry add "typeast[word]"` or `python -m pip install --pre "typeast[word]"`.

The starter sets `entry = "manuscript/main.md"` under `[tool.typeast]` in `pyproject.toml`. Update it if you rename the entry. Keep shared settings in `manuscript/defaults.yml` and link chapters under `manuscript/chapters/` from `main.md` using standalone `.compose` links.

```sh
uv run typeast check
uv run typeast inspect pipeline
uv run typeast render
uv run typeast publish manuscript/chapters/next-steps.md
```

The final command builds just one chapter. See [Workspace & Configuration](./workspace-and-config) for path resolution and the [CLI reference](../reference/cli) for all options.

For a complete manuscript, explore the [journal article example](./article-example). Its standalone workspace combines multiple Markdown sections, a bibliography and CSV data. You can download the result before building it yourself.

### Choosing a starter and language

Passing any template argument (`project_slug`, `--starter`, `--lang`), `--no-input`, or `--json` skips interactive prompts automatically:

- `project_slug` — directory name (default `my-report`) or `.` to initialize in place
- `--lang` — `en` or `zh-CN` (shorthand `zh`)
- `--starter` — `markdown` (built-ins only, with an inactive local plugin ready to enable later) or `renderer` (enables a local plugin with a styled `reading-note` block)
- `-o` / `--output-dir` — parent directory, or the destination itself for `init .`
- `--overwrite` — replace conflicting starter files. `init .` always keeps an existing `pyproject.toml` and its settings
- `--json` — emit structured JSON (`schema_version: 1`)

To try the local renderer, open a **new empty directory** and add `--starter renderer` to the initialization command. With uv, run the following commands.

```sh
uvx typeast init . --starter renderer
uv run typeast inspect renderers reading-note
uv run typeast publish
uv run python -m unittest discover -s tests -v
```

The starter includes `tests/test_plugin.py`, bilingual READMEs and scoped `AGENTS.md` files. For interactive setup, run `uvx typeast init` without a workspace name.

## 3. Explore built-in extensions offline

Typeast bundles its own help topics inside the wheel:

```sh
uv run typeast inspect                                # List all parsers, renderers, layouts, hooks & styles
uv run typeast inspect renderers markdown             # Full English help for markdown
uv run typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
uv run typeast inspect pipeline
uv run typeast inspect pipeline --json
```

Use `inspect pipeline` to check the document order and preview the hooks scheduled for publication. The terminal marks the boundary between the completed checks and the planned steps. Redirecting the result selects plain text. See [Result formatting](../reference/cli#result-formatting) to choose a format explicitly.

::: tip Using Typeast with AI coding agents
Inside an existing workspace, let your agent run `uv run typeast inspect --json`, `inspect pipeline --json`, and `check --json` for exact version- and plugin-aware schemas. For online docs, use the **Copy Markdown** button on any page or point your agent to [`llms.txt`](https://chrisis58.github.io/typeast/llms.txt) (per-page `.md` links) or [`llms-full.txt`](https://chrisis58.github.io/typeast/llms-full.txt).
:::

## Entry points at a glance

- `uv run typeast` / `uv run python -m typeast` / `uv run python -m typeast.workspace` — run workspace commands (`init`, `inspect`, `check`, `render`, `publish`, `verify`, `clean`).
- `uv run python -m typeast.engine` — standalone low-level expansion and DOCX export without a workspace.
