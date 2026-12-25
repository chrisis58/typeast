# Typeast

**English** · [简体中文](https://github.com/chrisis58/typeast/blob/main/README.zh-CN.md) · [Documentation Site](https://chrisis58.github.io/typeast/)

Typeast is an extensible Markdown rendering and configurable document build engine. It turns multi-chapter Markdown manuscripts into editable Microsoft Word (`.docx`) documents with reusable styles, section-scoped headers and page numbering, Git diff review, and structured build reports (`.build.json`).

One Python wheel provides the core renderer, workspace CLI, built-in extensions, and packaged offline help. Domain-specific templates, styles, and validation rules live in plugins.

## Why Typeast

- **Content and layout stay separate** — Write chapters, tables, equations, and citations in plain Markdown while centralizing paper size, margins, typography, styles, and page numbering in YAML and Python `StyleSet` definitions.
- **Multi-file composition and profiles** — Assemble chapters in list order with `composable-markdown`, share settings via YAML `include` and scoped `provide`/`inject`, and switch workflows (`draft`, `preview`, `interactive`, `pdf`) with `--profile`.
- **Built for Git and AI collaboration** — Plain-text manuscripts work cleanly with version control and AI coding agents. Use `typeast check --json` for structured diagnostics and `git-review` to compare changes against any Git commit directly inside Word.
- **Extensible 5-stage pipeline** — Extend parsing (`@parser`), AST rendering (`@renderer`), native Word section layouts (`@layout`), six lifecycle hook stages (`@pre_parse` … `@post_publish`), and Windows desktop Word automation.

![Typeast rendering pipeline](https://raw.githubusercontent.com/chrisis58/typeast/main/src/typeast/docs/pipeline.svg)

## Architecture

| Package | Responsibilities | Common entry points |
| --- | --- | --- |
| [`typeast.engine`](https://github.com/chrisis58/typeast/tree/main/src/typeast/engine) | Markdown, Pandoc AST, DOCX writing, extension contracts, execution traces | `RenderEngine`, `renderer`, `post_parse`, `layout` |
| [`typeast.workspace`](https://github.com/chrisis58/typeast/tree/main/src/typeast/workspace) | Workspace config, plugins, publishing, build reports, Word automation, CLI | `inspect_pipeline`, `check`, `render`, `publish` |
| [`typeast.builtins`](https://github.com/chrisis58/typeast/tree/main/src/typeast/builtins) | Built-in parsers, renderers, layouts, hooks, and default registration bundles | `RENDER_EXTENSIONS`, `WORKSPACE_EXTENSIONS`, `assemble` |

## Documentation

Browse the full searchable bilingual documentation at **[chrisis58.github.io/typeast](https://chrisis58.github.io/typeast/)** (or run `pnpm --dir docs dev` locally), or read the repository guides directly:

- **[Documentation Site (`docs/`)](https://github.com/chrisis58/typeast/tree/main/docs)** — Guides, configuration reference, DOCX style cheat sheet, Python API, and synced built-in docs.
- **[CLI Reference](https://github.com/chrisis58/typeast/blob/main/CLI.md)** — `inspect`, `check`, `render`, `publish`, `verify`, `clean`, and `.build.json` reports.
- **[Extension Guide](https://github.com/chrisis58/typeast/blob/main/EXTENDING.md)** — Step-by-step plugin tutorial covering renderers, publication checks, composition, and running headers.
- **[Rendering Engine Overview](https://github.com/chrisis58/typeast/blob/main/src/typeast/README.md)** — Pipeline stages, package entry points, and links to packaged built-in help in [`src/typeast/docs/`](https://github.com/chrisis58/typeast/tree/main/src/typeast/docs).

You can also read packaged built-in help offline from the CLI:

```sh
typeast inspect                                  # List all registered extensions
typeast inspect renderers markdown               # English help
typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
typeast inspect pipeline examples/pages/report.md --json
typeast check examples/pages/report.md --json
```

## Quick start

Use Python 3.10 or later. Install from PyPI (use `--pre` for pre-releases) or from a local checkout:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
```

On Linux and macOS, activate with `source .venv/bin/activate`. To try the repository sample workspace from a local checkout:

```sh
python -m pip install .
typeast check examples/pages/report.md
typeast publish examples/pages/report.md
```

Installation bundles Pandoc via `pypandoc-binary`. The [sample workspace](https://github.com/chrisis58/typeast/blob/main/examples/workspace.yml) reads the chapters listed in [report.md](https://github.com/chrisis58/typeast/blob/main/examples/pages/report.md) and writes `examples/output/report.docx` and `examples/output/report.build.json` (review local paths in the report before sharing).

- `typeast` / `python -m typeast` runs workspace commands.
- `python -m typeast.engine` expands or exports a standalone template without a workspace.
- For Windows desktop Word automation (`word-update`, `close-output`, `export-pdf`), install Microsoft Word and run `python -m pip install "typeast[word]"` (or `python -m pip install ".[word]"` in a local checkout). Basic DOCX builds work cross-platform without Word.

## Start a workspace with Cookiecutter

From a Typeast checkout in an active Python 3.10+ environment, scaffold a standalone workspace next to the repository:

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input
cd ../my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

Open `output/main.docx`. Add chapters as `.md` files under `manuscript/chapters/`, link them from `manuscript/main.md` (the recommended main entry, keeping `manuscript/` root clean with only `AGENTS.md` and `main.md`), and adjust shared styles in `defaults.yml`.

Omit `--no-input` to pick a directory name (`project_slug`), sample language (`en` or `zh-CN`), and starter (`markdown` for built-ins only, or `renderer` for an active local plugin):

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=en
cd ../book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

The generated workspace places `pyproject.toml` at the root (ready for `pip install -e .`, `uv sync`, `poetry install`, and custom `[project.scripts]` commands), separates manuscripts (`manuscript/`) from plugin code (`src/`) and tests (`tests/`), and includes bilingual READMEs plus scoped `AGENTS.md` guides (`AGENTS.md`, `manuscript/AGENTS.md`, `src/AGENTS.md`).

## Build and test

Tests run against the installed wheel (Git review tests require Git):

```sh
python -m pip install "setuptools>=77.0.3" "setuptools-scm>=8" wheel
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall dist/typeast-*.whl
python -m unittest discover -s tests -v
```

Rebuild and reinstall the wheel after source changes. On Windows with Word and `.[word]` installed, set `TYPEAST_TEST_WORD=1` to run opt-in desktop Word PDF export tests.

To preview or build the VitePress documentation site locally (requires Node.js 20+ and pnpm):

```sh
pnpm --dir docs install
pnpm --dir docs dev    # Local preview with hot reload
pnpm --dir docs build  # Sync src/typeast/docs/ and build static site
```

## License

Typeast is licensed under the [Apache License 2.0](https://github.com/chrisis58/typeast/blob/main/LICENSE) (`Apache-2.0`).

[Copyright 2026 Typeast Contributors](https://github.com/chrisis58/typeast/blob/main/NOTICE)

Dependencies retain their own licenses. When redistributing [Pandoc](https://pandoc.org/) bundled with `pypandoc-binary`, follow its GPL terms.
