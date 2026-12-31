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

### Journal article

This [six-page journal article](https://chrisis58.github.io/typeast/examples/article) combines Markdown sections, figures, BibTeX and CSV. Download the DOCX to edit its equations and results table in Word.

<p align="center">
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-1.png" alt="Title page and journal sidebar" /></a>
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-4.png" alt="Three numbered equations" /></a>
  <a href="https://chrisis58.github.io/typeast/examples/article"><img width="31%" src="https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/pages/paper-5.png" alt="Plot and results table" /></a>
</p>

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/article-v0.3.0/article) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/article-v0.3.0/article/preview/MocoExtendProblem.docx) · [Preview PDF](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/MocoExtendProblem.pdf) · [Build summary](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/preview/MocoExtendProblem.pipeline.md)

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes](https://github.com/chrisis58/typeast-examples/blob/article-v0.3.0/article/NOTICE.md)

### Community library bid

The [bid example](https://chrisis58.github.io/typeast/examples/tender) builds a 26-page combined bid, a commercial offer and a technical response without prices from one set of chapters. Change a training fee and check the updated total in three places.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/docx/Library-Bid.docx) · [Preview PDF](https://github.com/chrisis58/typeast-examples/blob/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/Library-Bid.pdf) · [Response matrix](https://raw.githubusercontent.com/chrisis58/typeast-examples/aa413726e82bd6e0fdca66a8ccca14ee9da2e213/tender/preview/pages/matrix.png)

### PackBox Studio user manual

The [manual example](https://chrisis58.github.io/typeast/examples/manual) builds two editions from one Markdown file and nine illustrations. Edit a figure caption without changing the alternative text, or check how the print layout keeps the illustration and caption on the same page.

[Example workspace](https://github.com/chrisis58/typeast-examples/tree/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual) · [Download DOCX](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-User-Manual.docx) · [Word PDF, 30 pages](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-User-Manual.pdf) · [Print PDF, 31 pages](https://raw.githubusercontent.com/chrisis58/typeast-examples/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/preview/PackBox-Studio-Print.pdf) · [Source and MIT notices](https://github.com/chrisis58/typeast-examples/blob/62f837e144bbbf3ebfada6f07647698ee0a864c0/manual/NOTICE.md)

## Guides

[What is Typeast?](https://chrisis58.github.io/typeast/guide/what-is-typeast) · [Compose chapters](https://chrisis58.github.io/typeast/guide/writing-and-composition) · [Reuse YAML presets](https://chrisis58.github.io/typeast/guide/workspace-and-config#package-presets) · [Build a plugin](https://chrisis58.github.io/typeast/extending/plugin-tutorial)

**Agent Native** — Read the [AI agent workflow](https://chrisis58.github.io/typeast/guide/working-with-agents), fetch the [docs index](https://chrisis58.github.io/typeast/llms.txt) or [full guide](https://chrisis58.github.io/typeast/llms-full.txt), and run `typeast parse manuscript/main.md --json`. Authors can [review the changes in Word](https://chrisis58.github.io/typeast/builtins/git-review).

## Contributing

[Design principles](https://chrisis58.github.io/typeast/contributing/design-principles) · [Contribution guide](https://github.com/chrisis58/typeast/blob/main/CONTRIBUTING.md)

## License

Licensed under the [Apache License 2.0](https://github.com/chrisis58/typeast/blob/main/LICENSE) ([Copyright 2026 Typeast Contributors](https://github.com/chrisis58/typeast/blob/main/NOTICE)). Dependencies retain their own licenses; when redistributing [Pandoc](https://pandoc.org/) bundled with `pypandoc-binary`, follow its GPL terms.
