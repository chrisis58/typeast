---
title: Build a journal article
description: Explore an editable six-page Word article, trace a CSV table through the Typeast pipeline and reuse the same plugin for a short note.
---

# Build a journal article

[Get DOCX][paper-docx] · [Get PDF][paper-pdf] · [View source][workspace]

Open page 4 to see three numbered equations, then page 5 to see the plot and results table. In the Word document you can edit the equations and table cells directly. Select a page to enlarge it, then use the arrow keys to browse.

<!-- @include: @/.vitepress/article.inc#preview -->

This is a new typesetting of a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [credits and changes][notice] describe the adaptation and third-party assets. The preview pages come from a PDF exported by desktop Word.

## Compose the manuscript

The [entry file][sections] sets `renderer: article` and `layout: article-page`. Each link below occupies a paragraph. The built-in `composable-markdown` parser expands the links in place, so you can reorder whole sections in one file.

<!-- @include: @/.vitepress/article.inc#sections -->

The [implementation section][image] gives its figure the anchor `#fig_files`. The [showcases section][equation] refers to it with `[](#fig_files)` and defines the first equation below.

<!-- @include: @/.vitepress/article.inc#equation -->

After parsing, the article's `cross-references` hook walks the combined Pandoc AST—resolving forward references like `[](#eq_bos)` and renumbering automatically whenever you reorder sections, while keeping every equation editable in Word.

::: tip Built-in numbering for new projects
This example uses its own prefix-based `cross-references` hook. For new manuscripts, enable the built-in [`numbered-references`](/builtins/numbered-references) hook instead—it detects figures, tables, and equations from AST structure and works with plain IDs like `#files` or `#energy`.
:::

Citations follow the same LaTeX-like workflow: declaring `bibliography: paper.bib`, `csl: ../apa.csl`, and `link-citations: true` lets Typeast's built-in Pandoc `--citeproc` format `[@key]` citations and sort all 11 references automatically. Swap `csl` for citation-order numbering (`[1], [2]`), or plug in `@post_parse` / `@renderer` extensions when institutional rules go beyond CSL.

## Turn CSV into a Word table

The [short math note][brief] uses a small dataset that is easy to change. Its body contains `[Small grid counts](counts.md){.compose}`. The [table template][table] chooses a parser and renderer for just that block.

<!-- @include: @/.vitepress/article.inc#table -->

The first line of [counts.csv][counts] supplies the column names. The remaining lines are data.

<!-- @include: @/.vitepress/article.inc#counts -->

1. The [`csv-table` parser][parser] reads the CSV beside the template and parses the caption as Markdown. It produces a Pandoc `Table`.
2. The [`data-table` renderer][renderer] assigns column widths to that table. The note uses equal widths. The [paper's table template][costs] supplies five weights and treats the first column as math.
3. The DOCX writer creates a Word table. The `print-styles` hook formats it alongside tables written in Markdown.

## Reuse the layout

| Feature | Journal article | Math note |
| --- | --- | --- |
| Entry | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| Content | Four sections, two figures, three equations and 11 references | One equation, a CSV table and a Markdown table |
| Page setup | [`issue.yml`][issue] supplies publication details for the sidebar | The entry inherits the ordinary page margins |
| Output | [DOCX][paper-docx] · [PDF, 6 pages][paper-pdf] | [DOCX][brief-docx] · [PDF, 1 page][brief-pdf] |

Both entries select `article` and [`article-page`][layout]. The renderer exports the byline and affiliations for the current Word section. The layout reads these exports and the injected page settings. Adding `include: issue.yml` to the paper supplies the journal information without changing the note.

## Follow the build

[`Plugin.install`][register] registers the available extensions. The manuscript selects parsers, renderers and layouts. [`defaults.yml`][defaults] schedules the hooks.

<!-- @include: @/.vitepress/article.inc#register -->

The [published build log][pipeline] records what actually ran. Nested blocks render before their parent.

| Stage | Work done for the paper |
| --- | --- |
| Pre-parse hook | `author-index` assigns four authors to two affiliations. |
| Parsers | `composable-markdown` composes the sections. `csv-table` reads three rows and five columns. |
| Post-parse hook | `cross-references` resolves seven links to figures, equations and the table. |
| Pre-render hook | `local-images` checks two figures and scales the one with no explicit size. |
| Renderers | `section` adds headings, `markdown` renders the implementation fragment, `data-table` sets widths and `article` exports the metadata. |
| Layout | `article-page` places the byline, sidebar and running page elements. |
| Post-render hooks | `print-styles` formats the text, math, tables and references. `embed-fonts` embeds six font faces. |
| Pre-publish hook | `check-links` validates 20 internal links in the DOCX. |
| Post-publish hook | `build-notes` verifies the saved document and writes the pipeline summary. |

## Build locally

Use [uv](https://docs.astral.sh/uv/) with Python 3.10+. The commands below check out the pinned example tag (`typeast` locked to `0.2.0a2`) that produced the previews above. Building DOCX files does not require Word.

```sh
<!-- @include: @/.vitepress/article.inc#clone -->
uv sync --locked
uv run --locked typeast inspect pipeline manuscript/paper/index.md
uv run --locked typeast check manuscript/paper/index.md
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

Open `output/paper/MocoExtendProblem.docx` and `output/brief/GridPaths.docx`. Compare `inspect pipeline` against the `.pipeline.md` summary beside each published file.

::: info Pinned snapshot vs. latest Typeast
This checkout pairs its plugin code with its lockfile for reproducibility. For new workspaces on the latest Typeast, see [Metadata & CLI Options](../extending/metadata-and-cli) and use `--skip-hook git-review` to skip Git review for a single run.
:::

### Change one row

After verifying the originals, append `5,10,252` to `manuscript/brief/counts.csv`. Render a separate draft so you can compare both versions.

```sh
uv run --locked typeast render manuscript/brief/index.md --profile draft -o output/brief/changed.docx
```

Table 1 now has five data rows. Table 2 still has two, and all four internal references keep their targets. Remove the added line before running the original checks again.

### Export a PDF

On Windows with desktop Word, the optional `word` dependencies and `pdf` profile enable [`export-pdf`](../builtins/export-pdf).

```sh
uv run --locked --extra word typeast publish manuscript/paper/index.md --profile pdf
```

## Extend the example

Run `uv run --locked typeast inspect parsers csv-table` to read the plugin's help. For a new input format, keep the `Table` output and reuse `data-table`. Follow [Build a Plugin](../extending/plugin-tutorial) and the [Python API](../reference/python-api) for the parser contract. The [examples repository][examples] tracks the latest workspaces on `main`.

<!-- @include: @/.vitepress/article.inc#links -->
