<p align="center">
  <img src="https://raw.githubusercontent.com/chrisis58/typeast/main/docs/public/logo.svg" width="96" alt="Typeast logo" />
</p>

<h1 align="center">Type·ast</h1>

<p align="center">
  Extensible Markdown rendering and configurable Word (<code>.docx</code>) document builds.
</p>

<p align="center">
  <a href="https://pypi.org/project/typeast/"><img src="https://img.shields.io/pypi/v/typeast?include_prereleases" alt="PyPI version" /></a>
  <a href="https://pypi.org/project/typeast/"><img src="https://img.shields.io/pypi/pyversions/typeast" alt="Python versions" /></a>
  <a href="https://github.com/chrisis58/typeast/blob/main/LICENSE"><img src="https://img.shields.io/github/license/chrisis58/typeast" alt="License" /></a>
  <a href="https://chrisis58.github.io/typeast/"><img src="https://img.shields.io/github/actions/workflow/status/chrisis58/typeast/docs.yml?label=docs" alt="Docs status" /></a>
</p>

<p align="center">
  <strong>English</strong> ·
  <a href="https://github.com/chrisis58/typeast/blob/main/README.zh-CN.md">简体中文</a> ·
  <a href="https://chrisis58.github.io/typeast/">Documentation</a>
</p>

---

Typeast turns Markdown into editable Word documents. Your plugins and the built-in extensions use the same Python decorators for parsing (`@parser`), rendering (`@renderer`), and page layout (`@layout`).

![Markdown to Pandoc AST to DOCX. The renderer adds a label and the layout adds a header. Hooks can run before and after parsing and rendering.](https://raw.githubusercontent.com/chrisis58/typeast/main/docs/public/images/markdown-to-docx.svg)

The Markdown body of this reading card is just `**Dune**`. A custom renderer adds “This week” above the book title. A built-in layout then adds the “Book club” header. The four orange dots mark where [hooks](https://chrisis58.github.io/typeast/extending/lifecycle-and-hooks#lifecycle-hook-stages) can run before and after parsing and rendering.

[Run this example](https://chrisis58.github.io/typeast/extending/architecture#reading-card) · [Full rendering pipeline and extension points](https://chrisis58.github.io/typeast/extending/architecture#five-stage-pipeline)

## Real-world example

This [six-page journal article](https://chrisis58.github.io/typeast/guide/article-example) combines Markdown sections, figures, BibTeX and CSV. Download the DOCX to edit its equations and results table in Word. The same plugin also typesets a one-page math note.

<p align="center">
  <a href="https://chrisis58.github.io/typeast/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-1.png" alt="Title page and journal sidebar" /></a>
  <a href="https://chrisis58.github.io/typeast/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-4.png" alt="Three numbered equations" /></a>
  <a href="https://chrisis58.github.io/typeast/guide/article-example"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/pages/paper-5.png" alt="Plot and results table" /></a>
</p>

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/article-v0.1.0/article) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.1.0/article/preview/MocoExtendProblem.docx) · [Preview PDF](https://github.com/chrisis58/typeast-examples/blob/article-v0.1.0/article/preview/MocoExtendProblem.pdf)

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes](https://github.com/chrisis58/typeast-examples/blob/article-v0.1.0/article/NOTICE.md)

## Highlights

- **Content and layout stay separate** — Write plain Markdown while centralizing page setup, fonts, tables, running headers, and page numbering in YAML and Python `StyleSet` definitions.
- **Multi-file composition & profiles** — Insert chapters with standalone `[Introduction](intro.md){.compose}` paragraphs, share settings via YAML `include` and `provide`/`inject`, and switch `draft` / `preview` / `interactive` / `pdf` workflows with `--profile`.
- **Built for Git & AI collaboration** — Track Markdown in Git, automate checks with `typeast check --json`, and review changes in Word with `git-review`. Typeast writes a `.build.json` report alongside each published document.
- **Extensible rendering** — Add parsers, renderers, layouts, and hooks in Python. Install `typeast[word]` for optional desktop Word automation on Windows.

## Quick start

In a new project directory, use [uv](https://docs.astral.sh/uv/) to create the workspace and publish your first Word document. Typeast includes Pandoc. These commands require Typeast 0.2.0a3 or a development build. See [Quick Start](https://chrisis58.github.io/typeast/guide/getting-started) to run from a local checkout or enable a local plugin.

```sh
uvx typeast init .
uv run typeast publish
```

You can also choose one of these setups.

<details>
<summary>Conda</summary>

```sh
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init .
typeast publish
```

</details>

<details>
<summary>venv + pip</summary>

**Bash / Zsh**

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init .
typeast publish
```

**PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init .
typeast publish
```

</details>

<details>
<summary>Poetry 2</summary>

Skip `poetry init -n` if the project already has a `pyproject.toml`. If Typeast is already a dependency, start at the third command.

```sh
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init .
poetry run typeast publish
```

`init .` appends `[tool.typeast]` to an existing `pyproject.toml`, preserving dependencies, comments and packaging settings. Add `--starter renderer` to the Typeast initialization command to try a local renderer. Typeast loads it from `src/` without installing the workspace package.

</details>

The starter sets `entry = "manuscript/main.md"` under `[tool.typeast]` in `pyproject.toml`. Open `output/main.docx` to see the result. Pass another Markdown file to build a single chapter. Shared styles and profiles live in `manuscript/defaults.yml`.

Run `uv run typeast inspect pipeline` to see the document order and scheduled hooks before publishing. `inspect`, `check`, `init` and `clean` use Rich on terminals and plain text in pipes. See [Result formatting](https://chrisis58.github.io/typeast/reference/cli#result-formatting) for `--format` and `--json`.

`publish`, `render` and `verify` show live progress on an interactive terminal. Use `--progress plain` for line-by-line logs or `--quiet` to keep only results and errors. See [Build progress](https://chrisis58.github.io/typeast/reference/cli#build-progress).

## Documentation

Full searchable bilingual documentation lives at **[chrisis58.github.io/typeast](https://chrisis58.github.io/typeast/)**:

- [What is Typeast?](https://chrisis58.github.io/typeast/guide/what-is-typeast) · [Quick Start](https://chrisis58.github.io/typeast/guide/getting-started)
- [Workspace & Project Layout](https://chrisis58.github.io/typeast/guide/workspace-and-config) · [Writing & Composition](https://chrisis58.github.io/typeast/guide/writing-and-composition) · [Styling & Page Layout](https://chrisis58.github.io/typeast/guide/styling-and-layout)
- [Built-in Extensions](https://chrisis58.github.io/typeast/builtins/) (also readable offline via `typeast inspect renderers markdown`, or with `--lang zh-CN` for Chinese)
- [Rendering Pipeline](https://chrisis58.github.io/typeast/extending/architecture) · [Build a Plugin](https://chrisis58.github.io/typeast/extending/plugin-tutorial) · [Lifecycle Hooks & Packaging](https://chrisis58.github.io/typeast/extending/lifecycle-and-hooks)
- [CLI Reference](https://chrisis58.github.io/typeast/reference/cli) · [Build Report & Diagnostics](https://chrisis58.github.io/typeast/reference/build-report) · [DOCX Style Options](https://chrisis58.github.io/typeast/reference/docx-options) · [Python API](https://chrisis58.github.io/typeast/reference/python-api)
- **For AI agents**: [llms.txt](https://chrisis58.github.io/typeast/llms.txt) (index) · [llms-full.txt](https://chrisis58.github.io/typeast/llms-full.txt) (complete plain-Markdown bundle)

## Contributing

See [CONTRIBUTING.md](https://github.com/chrisis58/typeast/blob/main/CONTRIBUTING.md) for local wheel builds, running the test suite, and previewing the documentation site.

## License

Licensed under the [Apache License 2.0](https://github.com/chrisis58/typeast/blob/main/LICENSE) ([Copyright 2026 Typeast Contributors](https://github.com/chrisis58/typeast/blob/main/NOTICE)). Dependencies retain their own licenses; when redistributing [Pandoc](https://pandoc.org/) bundled with `pypandoc-binary`, follow its GPL terms.
