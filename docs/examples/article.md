---
title: Editable equations and tables in a journal article
description: A six-page paper aligns equation numbers in Word and shares a table style with a short math note, even when the tables come from different sources.
---

# Editable equations and tables in a journal article

[Six-page article PDF][paper-pdf] · [Editable DOCX][paper-docx] · [One-page note PDF][brief-pdf] · [Source][article-workspace]

The three equations on page 4 have different lengths, yet their numbers line up at the right margin. An editor can revise the formulas and change individual cells in the results table on page 5 directly in Word.

- **Equations and numbers align independently.** Pandoc writes native Word equations. The [article plugin][write] sets a centered tab stop halfway across the text area and a right-aligned stop at its edge for the number.
- **Table formatting survives a data change.** Typeast applies one plugin rule to both CSV and Markdown tables. When a new row is added, the bottom border moves to the new last row on the next build. The header repeats if the table spans pages.

<!-- @include: @/.vitepress/article.inc#preview -->

This is a new typesetting of a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [credits and changes][notice] describe the adaptation and third-party assets. The preview pages come from a PDF exported by desktop Word.

## Reuse one plugin for two manuscripts

The journal needs a sidebar. The one-page note uses the full text width. Both manuscripts share the equation and table rules, and only the article loads the journal’s page settings.

| Feature | Journal article | Math note |
| --- | --- | --- |
| Entry | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| Content | Four sections, two figures, three equations, a results table and 11 references | One equation, a CSV table and a Markdown table |
| Page setup | [`issue.yml`][issue] supplies the journal sidebar and wider left margin | Standard margins, no sidebar |
| Output | [DOCX][paper-docx] · [Six-page PDF][paper-pdf] | [DOCX][brief-docx] · [One-page PDF][brief-pdf] |
| Build summary | [MocoExtendProblem][pipeline] | [GridPaths][brief-pipeline] |

## Compose the manuscript

The [article entry][sections] puts each `.compose` link in its own paragraph. The `composable-markdown` parser inserts the linked content at that position. Move a link to reorder a whole section.

<!-- @include: @/.vitepress/article.inc#sections -->

For example, [`summary.md`][summary] declares `classes: [article-heading]` and `heading: Summary`. The `transform::article-heading` rule inserts a heading inside `Div.article-heading` and keeps the `#summary` bookmark on the container. All four headings share one Word section.

The [implementation section][image] assigns `#fig_files` to a figure. The [showcases section][equation] links to it with `[](#fig_files)` and refers to `[](#eq_bos)` before defining that equation.

<!-- @include: @/.vitepress/article.inc#equation -->

After composition, [`cross-references`][content] indexes targets across the AST, then fills empty links in a second pass. Reordering the sections recalculates the numbers. The plugin uses `fig_`, `tab_` and `eq_` to identify targets and checks their structure. For new projects that use arbitrary IDs, the built-in [`numbered-references`](/builtins/numbered-references) hook can handle numbering by structure instead.

The entry sets `bibliography: paper.bib`, `csl: ../apa.csl` and `link-citations: true`. Pandoc citeproc formats the `[@key]` citations and places 11 references in the `#refs` Div below the References heading.

## Turn CSV into a Word table

The [math note][brief] uses `[Small grid counts](counts.md){.compose}` to insert [this table template][table].

<!-- @include: @/.vitepress/article.inc#table -->

The first line of [`counts.csv`][counts] supplies the column names. The remaining four lines are data.

<!-- @include: @/.vitepress/article.inc#counts -->

1. **Parse the data.** [`csv-table`][parser] reads the CSV beside the template, parses the caption as Markdown and returns a Pandoc `Table`. It registers the CSV with `ctx.resources.add(source, field="source")`. A [full parse snapshot](../reference/python-api#restore-parse) records its SHA-256. If the file changes, restoring the snapshot warns and keeps the parsed rows. Parse again to use the new values.
2. **Set column widths.** [`transform::data-table`][content] matches `Div.data-table` and sets column proportions on the enclosed `Table`. The note uses equal widths. The [journal template][costs] supplies five weights and asks the parser to treat the first column as math with `math-columns: [1]`.
3. **Format the Word table.** After Pandoc creates the native table, [`write::article-table`][write] receives it as `ctx.native`. The rule draws three horizontal lines and repeats the header on subsequent pages.

<!-- @include: @/.vitepress/article.inc#write -->

The CSV table matches both selectors in this rule. Typeast runs the rule once for that table. The ordinary Markdown table matches only `Div.article Table` and gets the same formatting. The [note’s build summary][brief-pipeline] shows two calls, one per table. The reported row counts include the headers.

## Fit a figure to the text column

The [first figure][image] requests `width="200pt"`. The second figure has no explicit size and fills the 385.9-point column beside the journal sidebar. Both keep their proportions.

Before Pandoc sizes the images, [`local-images`][content] sets the margins from [`provide.page`][issue] and supplies the column width only when both dimensions are absent. Pandoc can round the available width down to a whole point. For a single full-width figure, [`write::figure-alt`][write] restores that fraction in the Word drawing frame and the picture while preserving the description.

## Follow the article build

The [workspace configuration][article-project] loads `articlekit::Plugin` through `[[tool.typeast.plugins]]`. [`Plugin.install`][register] registers the parser, hooks and [renderer rules](../extending/renderer). Both manuscripts share the hook order in [`defaults.yml`][defaults].

Both entries declare `classes: [article]`. [`transform::article`][content] matches `Div.article` and passes the title, authors and affiliations to the Word section with `ctx.section.export("article", data)`. [`layout::article-page`][layout] matches `:root`, reads `ctx.exports` and reads the publication details with `ctx.meta.inject("publication")`. Only the journal entry includes `issue.yml`.

The [article build summary][pipeline] records the work at each stage.

| Stage | What ran |
| --- | --- |
| PARSE | `author-index` maps four authors to two affiliations. `composable-markdown` and `csv-table` assemble the article. `cross-references` resolves seven links. [`article-resources`][register] records the artwork and fonts used by this build. |
| Pre-render and Transform | `local-images` checks two images and sizes one. Transform rules export article data, add four headings and set column widths. `transform::running-title` records the default title for the build. |
| Write and Layout | `write::figure-alt` preserves alternative text for two figures. `write::article-table` formats one table. `layout::article-page` places the byline and sidebar, the journal logo in the header and `short-title` in the footer. |
| Post-render | `print-styles` formats prose, code, equations and references. `embed-fonts` embeds six font faces. |
| PUBLISH | [`check-links`][release] validates 20 internal links. After publication, `build-notes` verifies the saved DOCX and writes a `.pipeline.md` summary with its SHA-256. |

The plugin’s Markdown summary omits local paths. The standard [`.build.json` report](../reference/build-report) records renderer executions under `renderer.transform`, `renderer.write` and `renderer.layout`.

### Which files does a restored snapshot need?

During `post-parse`, `article-resources` finds articles with `ctx.view.select("Div.article")` and records the journal logo, link icon and ORCID icon when the layout uses them. It records the six font files only when the post-render queue includes `embed-fonts`. The `draft` profile and `--skip-hook embed-fonts` both omit the fonts.

To restore a [full snapshot](../reference/python-api#restore-parse) in another directory, install the plugin and copy `pyproject.toml` and the listed resources, keeping their relative paths. The snapshot already contains the text and table data, so you can leave the Markdown files behind. If a logo or font changes, Typeast warns and renders with the current file.

## Build locally

<!-- @include: @/.vitepress/article.inc#versions -->

Use [uv](https://docs.astral.sh/uv/) with Python 3.10 or newer. The pinned commit and lockfile below reproduce the example environment. Building DOCX files works without Word.

```sh
<!-- @include: @/.vitepress/article.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

Open `output/paper/MocoExtendProblem.docx` and `output/brief/GridPaths.docx`. The reference files in `preview/` stay untouched.

### Inspect a change

```sh
uv run --locked typeast parse manuscript/paper/index.md
uv run --locked typeast inspect pipeline manuscript/paper/index.md --final
```

`parse` stops after post-parse processing and validation. `inspect pipeline --final` also runs pre-render hooks, Transform and deferred callbacks. It previews Write and Layout matches without creating a DOCX. You can run `publish` directly when you need the finished document.

### Change one row

After verifying the originals, append `5,10,252` to `manuscript/brief/counts.csv` and render a separate draft.

```sh
uv run --locked typeast render manuscript/brief/index.md --profile draft -o output/brief/changed.docx
```

Table 1 now has five data rows. Table 2 still has two, and all four internal links keep their targets. Remove the added line before running the original checks again.

### Export a PDF

On Windows with desktop Word, install the optional `word` dependencies and use the `pdf` profile to run [`export-pdf`](../builtins/export-pdf).

```sh
uv run --locked --extra word typeast publish manuscript/paper/index.md --profile pdf
```

## Extend the example

Read the installed plugin’s help from the workspace.

```sh
uv run --locked typeast inspect parsers csv-table
uv run --locked typeast inspect hooks article-resources
uv run --locked typeast inspect renderer transform::data-table
uv run --locked typeast inspect renderer write::article-table
uv run --locked typeast inspect renderer layout::article-page
```

To support a new data format, return a Pandoc `Table` and keep the `data-table` class to reuse the same width and border rules. See [Build a Plugin](../extending/plugin-tutorial), the [Python API](../reference/python-api) and the [examples repository][examples].

<!-- @include: @/.vitepress/article.inc#links -->
