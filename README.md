<p align="center">
  <img src="https://raw.githubusercontent.com/chrisis58/typeast/main/docs/public/logo.svg" width="96" alt="Typeast logo" />
</p>

<h1 align="center">Type·ast</h1>

<p align="center">
  Write in Markdown. Generate editable Word documents with reusable Python rules.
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

> **Typeast is in alpha.** Some APIs may change in ways that break existing projects. By default, we maintain documentation only for the latest version. For help, [contact the maintainers on GitHub Issues](https://github.com/chrisis58/typeast/issues).

![A parser converts Markdown to a Pandoc AST. A renderer turns the AST into a DOCX reading card. Hooks can run before and after parsing and rendering.](https://raw.githubusercontent.com/chrisis58/typeast/main/docs/public/images/markdown-to-docx.svg)

The body of this reading card is just `**Dune**`. A Transform rule adds “This week”, a Write rule styles it and a Layout rule puts “Book club” in the header.

[Run this example](https://chrisis58.github.io/typeast/extending/architecture#reading-card) · [Explore the pipeline and extension points](https://chrisis58.github.io/typeast/extending/architecture#five-stage-pipeline) · [Renderer](https://chrisis58.github.io/typeast/extending/renderer)

## Quick start

With Python 3.10+ and [uv](https://docs.astral.sh/uv/getting-started/installation/), run these commands in an empty directory.

```sh
uvx typeast init .
uv run typeast publish manuscript/main.md
```

Open `output/main.docx`. Edit `manuscript/chapters/overview.md` and rerun the second command to update the document. To stop the same build earlier, replace `publish` with [`parse`](https://chrisis58.github.io/typeast/reference/cli#parse) for quick feedback and optional Pandoc JSON export, or `render` for an intermediate DOCX.

[Conda, venv and Poetry instructions](https://chrisis58.github.io/typeast/guide/getting-started) · [Choose a workspace template](https://chrisis58.github.io/typeast/guide/workspace-and-config#starters)

## [Examples](https://chrisis58.github.io/typeast/examples/)

All [five workspaces](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc) pin [Typeast 0.2.0a13](https://pypi.org/project/typeast/0.2.0a13/) from PyPI.

### Journal article

The [journal article](https://chrisis58.github.io/typeast/examples/article) centers equations, aligns their numbers at the right margin and formats CSV data as a table. Editors can still change the formulas and cells directly in Word.

<p align="center">
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-1.png" alt="Title page and journal sidebar" /></a>
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-4.png" alt="Three numbered equations" /></a>
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/pages/paper-5.png" alt="Plot and results table" /></a>
</p>

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.docx) · [Preview PDF](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pdf) · [Build summary](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/preview/MocoExtendProblem.pipeline.md)

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/article/NOTICE.md)

### Community library bid

The [bid](https://chrisis58.github.io/typeast/examples/tender) reuses the same technical chapters in two editions. When clause 6.1 becomes clause 1.1 in the technical volume, the response matrix updates the number and links to the same passage.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/docx/Library-Bid.docx) · [Preview PDF](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/Library-Bid.pdf) · [Response matrix](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/tender/preview/pages/matrix.png)

### PackBox Studio user manual

The [user manual](https://chrisis58.github.io/typeast/examples/manual) uses one Markdown file for two layouts. Switching to the print profile keeps a folding diagram and its caption on the same page without adding a page break to the manuscript.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-User-Manual.docx) · [Word PDF, 30 pages](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-User-Manual.pdf) · [Print PDF, 31 pages](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/preview/PackBox-Studio-Print.pdf) · [Source and MIT notices](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/manual/NOTICE.md)

### Monthly report

The [earnings report](https://chrisis58.github.io/typeast/examples/report) draws its lead paragraph, bar chart and table from the same data. Select the chart in Word to inspect the monthly figures in its embedded worksheet.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report) · [June DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-06.docx) · [June PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-06.pdf) · [May PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/preview/Real-Earnings-2025-05.pdf) · [Data sources](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/report/NOTICE.md)

### Arithmetic exam

One [question bank](https://chrisis58.github.io/typeast/examples/exam) supplies a standard booklet, a large-print booklet and a teacher key. Question 20 gets a multiplication grid in the standard booklet and a full page in large print.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam) · [Standard DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024.docx) · [Large-print PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024-Large.pdf) · [Teacher key PDF](https://raw.githubusercontent.com/chrisis58/typeast-examples/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/preview/KS2-Arithmetic-2024-Key.pdf) · [Source and licence](https://github.com/chrisis58/typeast-examples/blob/8edf4289af14a4d34cb22ffb38407da93fedb1fc/exam/NOTICE.md)

## Guides

[What is Typeast?](https://chrisis58.github.io/typeast/guide/what-is-typeast) · [Compose chapters](https://chrisis58.github.io/typeast/guide/writing-and-composition) · [Reuse YAML presets](https://chrisis58.github.io/typeast/guide/workspace-and-config#package-presets) · [Build a plugin](https://chrisis58.github.io/typeast/extending/plugin-tutorial)

**Agent Native** — Read the [AI agent workflow](https://chrisis58.github.io/typeast/guide/working-with-agents), fetch the [docs index](https://chrisis58.github.io/typeast/llms.txt) or [full guide](https://chrisis58.github.io/typeast/llms-full.txt), and run `typeast parse manuscript/main.md --json`. Authors can [review the changes in Word](https://chrisis58.github.io/typeast/builtins/git-review).

## Contributing

[Design principles](https://chrisis58.github.io/typeast/contributing/design-principles) · [Contribution guide](https://github.com/chrisis58/typeast/blob/main/CONTRIBUTING.md)

## License

Licensed under the [Apache License 2.0](https://github.com/chrisis58/typeast/blob/main/LICENSE) ([Copyright 2026 Typeast Contributors](https://github.com/chrisis58/typeast/blob/main/NOTICE)). Dependencies retain their own licenses; when redistributing [Pandoc](https://pandoc.org/) bundled with `pypandoc-binary`, follow its GPL terms.
