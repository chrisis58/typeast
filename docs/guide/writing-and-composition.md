# Writing & Composition

Write chapters in ordinary Pandoc Markdown—with math, footnotes, tables, and relative images—and use lightweight conventions when you need multi-file assembly, automatic numbering, citations, or custom blocks.

## Everyday Markdown

Every file works out of the box with no boilerplate:

```markdown
---
title: Architecture Overview
---

# Architecture Overview

A paragraph with **emphasis**, math like $E = mc^2$, and relative images `![Diagram](assets/diagram.png)`.
```

- **Relative paths just work**: Images and local attachment links resolve relative to the Markdown file that declares them. Images are embedded directly in the DOCX (including images inside footnotes); attachment links are rebased automatically for every output path.
- **Crisp SVG diagrams**: Enable [`svg-rasterize`](/builtins/svg-rasterize) in `build.pre-render` to convert local `.svg` files into embedded PNGs at build time while keeping your vector sources untouched.

## Compose chapters with `.compose`

Assemble a multi-chapter document by placing `[Title](path.md){.compose}` links on their own paragraphs, separated by blank lines:

```markdown
[Introduction](chapters/intro.md){.compose #opening}

The following chapter describes our method.

[Methodology](chapters/methods.md){.compose}

[Results](chapters/results.md){.compose}
```

- **Reorder in seconds**: Move one line to reorganize whole chapters; nested composition is supported and cycles are caught at preflight.
- **Cross-file footnotes & link definitions**: Pandoc reads all composed Markdown chapters together, so footnotes and reference definitions work seamlessly across files.
- **Safe repeated includes & standalone previews**: Reusing the same chapter automatically deduplicates conflicting anchors, and any chapter can still be published on its own for a quick preview (`typeast publish manuscript/chapters/methods.md --profile draft`).

Place `.compose` links at document level or inside a layout Div (never inline or inside list items). See [Composition links](/builtins/compose) for full rules.

## Auto-numbered figures, tables & equations {#numbered-references}

Assign each target a clean Pandoc ID and enable [`numbered-references`](/builtins/numbered-references) in `build.post-parse`. Leave link text empty (`[](#energy)`) to auto-fill “Figure 1”, “Table 1”, or “Equation 1”, or supply custom text (`[energy relation](#energy)`):

```markdown
---
build:
  post-parse: [numbered-references]
---

See [](#setup), [](#runs) and [](#energy).

![Test setup](assets/setup.png){#setup}

| Run | Time (s) |
| --- | -------: |
| A   |        8 |

: Run times {#runs}

<div id="energy">

$$
E = mc^2
$$

</div>
```

- Reordering chapters updates every number automatically on rebuild—no prefix convention required.
- For display equations in VS Code, prefer `<div id="energy">` with blank lines around `$$ ... $$` (Pandoc fenced Divs `::: {#energy}` produce the same AST). Keep one display formula per container.

## Citations & automatic bibliography

Typeast runs Pandoc `--citeproc` automatically. Declare your BibTeX database and CSL style in `manuscript/defaults.yml` or entry front matter, and cite with `[@key]`:

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- **LaTeX-grade sorting & numbering in Word**: Switch between author-year and numeric citation-order styles (`[1], [2]`) by swapping `csl`—or per `--profile`.
- **Extensible beyond CSL**: Need bilingual grouping or strict citation checks? Inspect `Cite` nodes in a `@post_parse` hook and customize output with a `@renderer`.

## Complex HTML tables (`<table>`)

When Markdown pipe tables aren't enough, write raw HTML `<table>` blocks with `rowspan`, `colspan`, and percentage widths:

```html
<table>
  <colgroup>
    <col style="width: 25%" />
    <col style="width: 75%" />
  </colgroup>
  <thead>
    <tr><th>Field</th><th>Description</th></tr>
  </thead>
  <tbody>
    <tr>
      <td rowspan="2">Header</td>
      <td>Supports <strong>Markdown</strong>, math $x + y$, and citations inside cells.</td>
    </tr>
    <tr>
      <td>Handles <code>rowspan</code>, <code>colspan</code>, and percentage widths.</td>
    </tr>
  </tbody>
</table>
```

Typeast converts HTML tables into native Pandoc `Table` blocks before rendering while preserving Markdown formatting, math, footnotes, citations, and relative images inside cells.

## Pagination & CJK polish

- **Keep short blocks together (`::: keep-together`)**: Wrap a short callout, list, or figure+caption block so Word keeps it on one page without altering existing fonts or styles:

```markdown
::: keep-together
**Local notes**

Keep this heading and explanation together on the same page.
:::
```

- **Chinese/English spacing (`blank-compact`)**: Enable `post-parse: [blank-compact]` to remove stray spaces next to Han characters and Chinese punctuation while preserving English spacing, math, code, and your source files. See [`blank-compact`](/builtins/blank-compact).

## Custom renderer blocks (`::: {renderer="..."}`)

Invoke any plugin renderer anywhere in Markdown using a Pandoc fenced Div:

````markdown
::: {#tip .note renderer="callout" level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

Check cross-references before publishing.

:::
````

Simple text options go on the Div attributes; typed values (booleans, numbers, lists, mappings) go in a leading `{.yaml .typeast-params}` block. Inner bindings render before outer bindings. See [Composable Markdown parser](/builtins/composable-markdown) and [Markdown renderer](/builtins/markdown) for AST examples and advanced binding options.
