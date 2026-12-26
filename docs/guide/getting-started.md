# Quick Start

Typeast requires **Python 3.10 or later**. Installation automatically bundles Pandoc (`pypandoc-binary`) and the `typeast init` workspace starter (`cookiecutter`), so you can create and build your first Word document without cloning the repository.

## 1. Set up uv

[Install uv](https://docs.astral.sh/uv/getting-started/installation/) and check that `uv --version` works. Use `uvx` for the initial command. Inside a workspace, `uv run` uses that workspace's Python environment, including its local plugins.

## 2. Create and publish a workspace

Run these commands from a directory where you want to create `my-report/`. The example uses the pre-release from PyPI.

```sh
uvx --prerelease=allow typeast init my-report
cd my-report
uv sync
uv run typeast check manuscript/main.md
uv run typeast publish manuscript/main.md
```

The first `uv sync` creates `.venv/` and `uv.lock`. Commit the lockfile alongside `pyproject.toml`. On another machine run `uv sync --locked`. To update the engine within the project's version range, use `uv lock --upgrade-package typeast` followed by `uv sync --locked`.

On Windows with desktop Word, `uv add "typeast[word]"` enables Word automation. Basic DOCX generation works without Word.

Open `output/main.docx` to view the generated Word document, and inspect `output/main.build.json` for timings and diagnostics (review local paths before sharing).

Keep the root of `manuscript/` clean with only `AGENTS.md`, `main.md` (freely renameable), and shared `defaults.yml`; place chapters under `manuscript/chapters/` and include them from `manuscript/main.md` using standalone `.compose` links.

For a complete manuscript, explore the [journal article example](./article-example). Its standalone workspace combines multiple Markdown sections, a bibliography and CSV data. You can download the result before building it yourself.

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
uvx --prerelease=allow typeast init book-club --starter renderer --lang en
cd book-club
uv sync
uv run typeast inspect renderers reading-note
uv run typeast publish manuscript/main.md
uv run python -m unittest discover -s tests -v
```

The starter includes `tests/test_plugin.py`, bilingual READMEs and scoped `AGENTS.md` files. For interactive setup, run `uvx --prerelease=allow typeast init` without a workspace name.

## 3. Explore built-in extensions offline

Typeast bundles its own help topics inside the wheel:

```sh
uv run typeast inspect                                # List all parsers, renderers, layouts, hooks & styles
uv run typeast inspect renderers markdown             # Full English help for markdown
uv run typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
uv run typeast inspect pipeline manuscript/main.md
uv run typeast inspect pipeline manuscript/main.md --json
```

Use `inspect pipeline` to check the document order and preview the hooks scheduled for publication. The terminal marks the boundary between the completed checks and the planned steps. Redirecting the result selects plain text. See [Result formatting](../reference/cli#result-formatting) to choose a format explicitly.

::: tip Using Typeast with AI coding agents
Inside an existing workspace, let your agent run `uv run typeast inspect --json`, `inspect pipeline --json`, and `check --json` for exact version- and plugin-aware schemas. For online docs, use the **Copy Markdown** button on any page or point your agent to [`llms.txt`](https://chrisis58.github.io/typeast/llms.txt) (per-page `.md` links) or [`llms-full.txt`](https://chrisis58.github.io/typeast/llms-full.txt).
:::

## Entry points at a glance

- `uv run typeast` / `uv run python -m typeast` / `uv run python -m typeast.workspace` — run workspace commands (`init`, `inspect`, `check`, `render`, `publish`, `verify`, `clean`).
- `uv run python -m typeast.engine` — standalone low-level expansion and DOCX export without a workspace.
