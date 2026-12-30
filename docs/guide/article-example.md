---
title: Build a journal article
description: Explore an editable six-page Word article, trace a CSV table through the Typeast pipeline and reuse the same plugin for a short note.
---

# Build a journal article

[Get DOCX][paper-docx] · [Get PDF][paper-pdf] · [View source][workspace]

Open page 4 to see three numbered equations, then page 5 to see the plot and results table. In the Word document you can edit the equations and table cells directly. Select a page to enlarge it, then use the arrow keys to browse.

<!-- @include: @/.vitepress/article.inc#preview -->

This is a new typesetting of a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [credits and changes][notice] describe the adaptation and third-party assets. The preview pages come from a PDF exported by desktop Word.

::: info Reproducing the published article
The preview uses the example repository’s `article-v0.1.0` tag with Typeast `0.2.0a2`. Keep its lockfile to reproduce the output. The notes below explain how to implement the same tasks with [current selector rules](../extending/renderer).
:::

## Compose the manuscript

The [entry file][sections] lists one link per paragraph. The current `composable-markdown` parser inserts each chapter at the link position. Reorder the links to reorder whole sections.

<!-- @include: @/.vitepress/article.inc#sections -->

The [implementation section][image] gives its figure the anchor `#fig_files`. The [showcases section][equation] refers to it with `[](#fig_files)` and defines the first equation below.

<!-- @include: @/.vitepress/article.inc#equation -->

After composition, the article’s `cross-references` hook resolves forward links such as `[](#eq_bos)` across the combined AST. It recalculates labels when you reorder sections. Each equation stays editable in Word.

::: tip Built-in numbering for new projects
The article’s `cross-references` hook uses ID prefixes. For a new manuscript, add [`numbered-references`](/builtins/numbered-references) to `build.post-parse`. It detects figures, tables and equations by structure and fills empty links to IDs such as `#files` or `#energy`. The plugin still controls caption and equation layout.
:::

The entry sets `bibliography: paper.bib`, `csl: ../apa.csl` and `link-citations: true`. Pandoc citeproc formats the `[@key]` citations and all 11 references. A `post-parse` hook or a Transform rule on `Cite` can implement additional policies.

## Turn CSV into a Word table

The [short math note][brief] inserts [a table template][table] with `[Small grid counts](counts.md){.compose}`. The pinned template uses `renderer: data-table`. The following adaptation uses `classes: [data-table]` with a selector such as `.data-table Table`. Both need the example plugin’s `csv-table` parser.

```md
---
parser: csv-table
classes: [data-table]
source: counts.csv
anchor: tab_paths
---

Shortest routes from one corner to the opposite corner.
```

The first line of [counts.csv][counts] supplies the column names. The remaining lines are data.

<!-- @include: @/.vitepress/article.inc#counts -->

1. The [`csv-table` parser][parser] reads the CSV beside the template and parses the caption as Markdown. It produces a Pandoc `Table`.
2. The [table code][content] assigns equal widths in the note. The [paper’s table template][costs] supplies five weights and treats the first column as math. In a new plugin, a Transform rule can set the width specifications on the `Table`.
3. The DOCX writer creates a Word table. The `print-styles` hook formats it alongside tables written in Markdown.

## Reuse the layout

| Feature | Journal article | Math note |
| --- | --- | --- |
| Entry | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| Content | Four sections, two figures, three equations and 11 references | One equation, a CSV table and a Markdown table |
| Page setup | [`issue.yml`][issue] supplies publication details for the sidebar | The entry inherits the ordinary page margins |
| Output | [DOCX][paper-docx] · [PDF, 6 pages][paper-pdf] | [DOCX][brief-docx] · [PDF, 1 page][brief-pdf] |

Both entries share the [page layout][layout]. Adding `include: issue.yml` supplies the paper’s journal details. With current rules a Transform can export the byline and affiliations via `ctx.section.export(...)` and a Layout can read `ctx.exports` for that section.

## Follow the build

The [original plugin][register] registers the extensions. [`defaults.yml`][defaults] schedules lifecycle hooks. Current workspaces load plugins in `[[tool.typeast.plugins]]` and use selectors to match nodes.

For a new plugin, use `@renderer.transform("Div.chapter", when="leave")` to add headings after the contents are ready. Use `@renderer.write(".data-table Table")` for native Word borders and `@renderer.layout("Div.article")` for running page elements.

If articles in a collection need different headers, mark each article with [`.section`](/builtins/section). The same `@renderer.layout("Div.article")` can then format each complete Word section.

The [published build log][pipeline] records what ran for this specific article.

| Stage | Work done for the paper |
| --- | --- |
| Pre-parse hook | `author-index` assigns four authors to two affiliations. |
| Parsers | `markdown` reads four sources. `csv-table` reads three data rows and five columns. |
| Post-parse hook | `cross-references` indexes two figures, three equations and one table, then resolves seven links. |
| Pre-render hook | `local-images` checks two figures and scales the one with no explicit size. |
| Content | Add headings, set table widths and export article metadata. |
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
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

Open `output/paper/MocoExtendProblem.docx` and `output/brief/GridPaths.docx`. The files in `preview/` stay untouched. Compare `inspect pipeline` against the `.pipeline.md` summary beside each published file.

::: info Pinned snapshot vs. latest Typeast
The tag uses `markdown` and named renderers. In current projects use `composable-markdown`, classes and [selector rules](../extending/renderer). The `.pipeline.md` summary comes from the example’s `build-notes` hook. A standard Typeast publication writes a [`.build.json` report](../reference/build-report).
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

Run `uv run --locked typeast inspect parsers csv-table` to read the plugin's help. For a new input format, keep the `Table` output and reuse the rules that match `Table`. Follow [Build a Plugin](../extending/plugin-tutorial) and the [Python API](../reference/python-api) for the parser contract. The [examples repository][examples] tracks the latest workspaces on `main`.

<!-- @include: @/.vitepress/article.inc#links -->
