---
title: Cross-references across bid editions
description: A library bid keeps links accurate as chapters change, then gives the wide response matrix a landscape section with continuous page numbers.
---

# Cross-references across bid editions

The same passage appears as clause 6.1 in the [combined bid][Bid-pdf] and 1.1 in the [technical response][Technical-pdf]. In both documents, the R01 link opens that passage.

- **References follow the clause.** The author marks the response with [`req=R01`][answer]. Typeast assembles the chapters for each edition. The [bid plugin][bid-review] then derives the clause number and inserts the response text, number and link into the [response matrix][matrix].
- **Only the wide table uses landscape pages.** The combined bid switches from portrait on page 24 to landscape on pages 25 and 26. Page numbers continue across the section break, and all six column headings repeat on page 26.

The [buyer's brief][tender-brief], organizations and prices are fictional. The documents are in Chinese. The original manuscript, diagrams, data and plugin are available under the [MIT License][tender-license].

<!-- @include: @/.vitepress/tender.inc#preview -->

## Choose an edition

| Edition | Entry | Editable Word document | Word PDF preview |
| --- | --- | --- | --- |
| Combined bid | [main.md][combined] | [Library-Bid.docx][Bid-docx] | [26 pages][Bid-pdf] |
| Commercial offer | [commercial.md][commercial] | [Library-Price.docx][Price-docx] | [7 pages][Price-pdf] |
| Technical response | [technical.md][technical] | [Library-Technical.docx][Technical-docx] | [21 pages][Technical-pdf] |

The combined entry assembles four parts with [`.compose` links](../guide/writing-and-composition).

<!-- @include: @/.vitepress/tender.inc#combined -->

The commercial entry takes the first two parts. The technical entry takes the cover, technical chapters and response matrix. It can build even if the price CSV is absent. The local plugin numbers the included chapters, tables and figures in reading order.

## Reuse the layout

The bid uses [25 named Word styles][bid-styles]. Three [workspace rules][bid-format] handle the wide table. `transform::bid-volume` marks the section, `write::bid-table` sets the header row to repeat and `layout::bid-page` reads the section’s `wide` setting to choose its orientation.

The [book transfer diagram][transfer] and [recovery timeline][recovery] are editable SVGs. The [SVG hook](../builtins/svg-rasterize) renders them as PNGs for Word. `write::bid-figure` keeps each image with its caption. For a different treatment of figures and tables, see the [journal article](./article).

## Build locally

<!-- @include: @/.vitepress/tender.inc#versions -->

Use Python 3.10 or later, [uv](https://docs.astral.sh/uv/) and a Chinese font such as SimSun or Noto Serif CJK SC. Start in an empty directory.

```sh
<!-- @include: @/.vitepress/tender.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/commercial.md
uv run --locked typeast publish manuscript/technical.md
```

Open the files in `output/`. Building DOCX works without Word. To fill the page numbers in the contents, select all in desktop Word and press F9. The previews use the workspace's `pdf` profile with Word on Windows. Pagination can vary with the installed fonts.

## Try two edits

### Change a unit price

In [items.csv][items], change the P08 unit price from `1625.50` to `1625.75`. Publish `manuscript/commercial.md` again. Four training sessions add one yuan to the total. Check pages 3–5 of the new offer. The letter, opening sheet and itemized table should agree on CNY 151,713.00, up from 151,712.00.

The [`bid-data` parser][bid-data] calculates in integer fen and creates a Pandoc table. The [`bid-review` post-parse hook][bid-review] uses that total for the numeric and written amounts.

### Update a response

In [scope.md][answer], edit the sentence inside the brackets. Keep the requirement ID.

<!-- @include: @/.vitepress/tender.inc#answer -->

Publish `manuscript/technical.md` again. Row R01 of the [response matrix][matrix] now quotes your sentence and links to its clause. To see how the plugin detects omissions, remove `{.answer req=R01}` and run the following command.

```sh
uv run --locked typeast parse manuscript/technical.md
```

The hook checks responses against [requirements.csv][requirements] before Word rendering. Restore the marker before publishing.

<!-- @include: @/.vitepress/tender.inc#links -->
