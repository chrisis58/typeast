# Typeast

**English** · [简体中文](https://github.com/chrisis58/typeast/blob/main/README.zh-CN.md) · [Documentation Site](https://chrisis58.github.io/typeast/)

Typeast is an extensible Markdown rendering and configurable document build engine. It turns multi-chapter Markdown manuscripts into editable Microsoft Word (`.docx`) documents with reusable styles, section-scoped headers and page numbering, Git diff review, and structured build reports (`.build.json`).

One Python wheel provides the core renderer, workspace CLI, built-in extensions, packaged offline help, and the `typeast init` workspace scaffold. Domain-specific templates, styles, and validation rules live in plugins.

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
| [`typeast.workspace`](https://github.com/chrisis58/typeast/tree/main/src/typeast/workspace) | Workspace config, scaffolding (`init`), plugins, publishing, build reports, Word automation, CLI | `init_workspace`, `inspect_pipeline`, `check`, `render`, `publish` |
| [`typeast.builtins`](https://github.com/chrisis58/typeast/tree/main/src/typeast/builtins) | Built-in parsers, renderers, layouts, hooks, and default registration bundles | `RENDER_EXTENSIONS`, `WORKSPACE_EXTENSIONS`, `assemble` |

## Documentation

Browse the full searchable bilingual documentation at **[chrisis58.github.io/typeast](https://chrisis58.github.io/typeast/)** (or run `pnpm --dir docs dev` locally), or read the repository guides directly:

- **[Documentation Site (`docs/`)](https://github.com/chrisis58/typeast/tree/main/docs)** — Guides, configuration reference, DOCX style cheat sheet, Python API, and synced built-in docs.
- **[CLI Reference](https://github.com/chrisis58/typeast/blob/main/CLI.md)** — `init`, `inspect`, `check`, `render`, `publish`, `verify`, `clean`, and `.build.json` reports.
- **[Extension Guide](https://github.com/chrisis58/typeast/blob/main/EXTENDING.md)** — Step-by-step plugin tutorial covering renderers, publication checks, composition, and running headers.
- **[Rendering Engine Overview](https://github.com/chrisis58/typeast/blob/main/src/typeast/README.md)** — Pipeline stages, package entry points, and links to packaged built-in help in [`src/typeast/docs/`](https://github.com/chrisis58/typeast/tree/main/src/typeast/docs).

You can also read packaged built-in help offline from the CLI:

```sh
typeast inspect                                  # List all registered extensions
typeast inspect renderers markdown               # English help
typeast inspect renderers markdown --lang zh-CN  # Simplified Chinese help
typeast inspect pipeline manuscript/main.md --json
typeast check manuscript/main.md --json
```

## Quick start

Use Python 3.10 or later. Install Typeast from PyPI (Pandoc and the `typeast init` scaffold are bundled automatically), then initialize and publish a workspace (PowerShell shown below; on Linux/macOS activate with `source .venv/bin/activate`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init my-report
cd my-report
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

Open `output/main.docx` (and review local paths in `output/main.build.json` before sharing).

- `typeast` / `python -m typeast` runs workspace commands.
- `python -m typeast.engine` expands or exports a standalone template without a workspace.
- For Windows desktop Word automation (`word-update`, `close-output`, `export-pdf`), install Microsoft Word and run `python -m pip install --pre "typeast[word]"`. Basic DOCX builds work cross-platform without Word.
- From a local repository checkout, you can also run `typeast check examples/pages/report.md` and `typeast publish examples/pages/report.md`.

## Start a new workspace

`typeast init` supports interactive prompts as well as non-interactive flags for scripts and AI agents:

```sh
typeast init                                                      # Interactive prompts
typeast init my-report                                            # Non-interactive defaults (en, markdown)
typeast init book-club --starter renderer --lang en               # Active local plugin
typeast init book-club --starter renderer --lang zh-CN --json     # Machine-readable JSON output
```

When using `--starter renderer`, install the root workspace package in editable mode so local extensions and tests load cleanly:

```sh
cd book-club
python -m pip install -e .
typeast inspect renderers reading-note
typeast check manuscript/main.md
typeast publish manuscript/main.md
python -m unittest discover -s tests -v
```

### Recommended project layout

Typeast uses one unified layout where `pyproject.toml` lives at the root and manuscript (`manuscript/`) and plugin (`src/`) directories exist as needed:

```text
my-project/
├── pyproject.toml         # Dependencies, packaging (where = ["src"]), optional [project.scripts]
├── workspace.yml          # source-root: manuscript, output-dir: output, defaults, plugins
├── defaults.yml           # Shared docx page setup, styles, and build profiles
├── AGENTS.md              # Workspace hub pointing to manuscript/AGENTS.md and src/AGENTS.md
├── manuscript/            # [optional] Root keeps only AGENTS.md and main.md; content in subdirs
│   ├── AGENTS.md          # Authoring guidelines
│   ├── main.md            # Recommended main entry (freely renameable)
│   └── chapters/          # Chapter Markdown files and local assets
├── src/                   # [optional] Local plugin package, assets/, docs/
│   ├── AGENTS.md          # Plugin development & testing guidelines
│   └── <package>/
└── tests/                 # [optional] Isolated plugin regression tests
```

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
