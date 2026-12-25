# Quick Start

Typeast requires **Python 3.10 or later**. Installation automatically bundles Pandoc via `pypandoc-binary`, so you do not need to install Pandoc separately.

## 1. Install Typeast

Create a virtual environment and install Typeast from a local checkout (or directly from Git):

::: code-group

```powershell [Windows (PowerShell)]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
```

```bash [Linux / macOS]
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

:::

::: tip Optional extras
- **Workspace scaffolding**: `python -m pip install ".[templates]"` installs Cookiecutter for generating starter workspaces.
- **Windows desktop Word automation**: `python -m pip install ".[word]"` installs `pywin32` (requires desktop Microsoft Word on Windows) for `word-update`, `close-output`, `export-pdf`, and Word pagination hooks. Basic DOCX generation works on all platforms without Word.
:::

## 2. Build the sample workspace

From the repository root, preflight and publish the included sample manuscript:

```sh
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
typeast check pages/report.md
typeast publish pages/report.md
```

Open `output/report.docx`. Add chapters by copying `templates/chapter.md` into `pages/` and adding a link in `pages/report.md`. Shared styles live in `defaults.yml`.

### Choosing a starter and language

Omit `--no-input` to interactively choose:

- `project_slug` — target directory name (default: `my-report`)
- `language` — `en` or `zh-CN`
- `starter` — `markdown` (built-ins only, with an inactive plugin example ready to enable later) or `renderer` (enables a local plugin with a styled `reading-note` block)

To create a workspace with the plugin starter non-interactively:

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=en
cd ../book-club
python -m pip install -e ./plugin
typeast inspect renderers reading-note
typeast publish pages/report.md
```

Both starters include bilingual READMEs and an `AGENTS.md` tailored to the chosen language and starter so AI coding assistants can collaborate safely in the workspace.

## 4. Explore built-in extensions offline

Typeast bundles its own help topics inside the wheel:

```sh
typeast inspect                              # List all parsers, renderers, layouts, hooks & styles
typeast inspect renderers markdown           # Full English help for markdown
typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
typeast inspect pipeline examples/pages/report.md --json
```

## Entry points at a glance

- `typeast` / `python -m typeast` / `python -m typeast.workspace` — run workspace commands (`inspect`, `check`, `render`, `publish`, `verify`, `clean`).
- `python -m typeast.engine` — standalone low-level expansion and DOCX export without a workspace.
