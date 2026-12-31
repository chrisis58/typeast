# Writing & Composition

Write chapters in ordinary Pandoc Markdown—with math, footnotes, tables, and relative images—and layer on `.compose` links, automatic numbering, citations, or semantic classes as needed.

## Everyday Markdown

Start with a heading and body text (front matter is optional):

```markdown
# Architecture Overview

A paragraph with **bold text** and inline math such as $E = mc^2$.

![Diagram](assets/diagram.png)
```

- **Relative paths**: Images and local attachments resolve relative to the declaring Markdown file. Images (including those in footnotes) are embedded in the DOCX; attachment links are rebased for the actual output directory.
- **SVG diagrams**: Enable [`svg-rasterize`](/builtins/svg-rasterize) in `build.pre-render` to embed local `.svg` files as crisp PNGs while keeping vector sources intact.

## Compose chapters with `.compose`

Place `[Title](path.md){.compose}` on its own paragraph, separated by blank lines:

```markdown
[Introduction](chapters/intro.md){.compose #opening}

The following chapter describes our method.

[Methodology](chapters/methods.md){.compose}

[Results](chapters/results.md){.compose}
```

- **Reorder & nest**: Move one line to reorder chapters; compositions can nest and cycles are detected automatically.
- **Cross-file definitions**: Pandoc reads composed Markdown together, so footnotes and reference link definitions work across files.
- **Repeated chapters & standalone previews**: Re-including the same file automatically deduplicates its anchors and internal links (keep explicit IDs unique across distinct files). Preview a self-contained chapter anytime with `typeast render manuscript/chapters/methods.md -o output/methods-preview.docx`.

Keep only `.compose` and an optional `#id` on the link, at document level or inside Divs. Write the actual heading in the child file. See [Composition links](/builtins/compose).

## Auto-numbered figures, tables & equations {#numbered-references}

Assign each target a Pandoc ID and enable [`numbered-references`](/builtins/numbered-references) in `build.post-parse`. Leave link text empty (`[](#energy)`) to auto-fill “Figure 1”, “Table 1”, or “Equation 1”, or write custom text (`[energy relation](#energy)`):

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

- Counts figures, tables, and equations independently in document order and fills empty links (captions, equations, and custom labels stay untouched). No ID prefix is required.
- For display equations in VS Code, prefer `<div id="energy">` with blank lines around `$$ ... $$` (equivalent to `::: {#energy}`). Put one display equation per container.

## Citations & automatic bibliography

During DOCX conversion, Typeast runs Pandoc `--citeproc`. Declare your BibTeX file and optional CSL style in `manuscript/defaults.yml` or entry front matter, and cite with `[@key]`:

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- Paths resolve relative to the entry directory (even when set in a shared YAML file). Omit `csl` to use Pandoc's default style.
- For custom citation policies, inspect references in a `post-parse` hook or `@renderer.transform("Cite")`.

## Complex HTML tables (`<table>`)

Use HTML `<table>` blocks when you need `rowspan`, `colspan`, or percentage column widths:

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

HTML tables convert into native Pandoc `Table` blocks before rendering while preserving cell Markdown, math, footnotes, citations, and relative images.

## Pagination & CJK polish

- **Keep short blocks together (`::: keep-together`)**: Ask Word to keep a short callout, list, or figure+caption on one page (groups taller than one page may still split):

```markdown
::: keep-together
**Local notes**

Keep this heading and explanation together on the same page.
:::
```

- **CJK spacing (`blank-compact`)**: Add `blank-compact` to `build.post-parse` to remove stray spaces beside Han characters and Chinese punctuation without touching English phrases, math, code, or source files. See [`blank-compact`](/builtins/blank-compact).

## Select content with classes

If your project defines a style for `.callout`, mark a reminder with a fenced Div like this one. The block has an ID, `#tip`, and two classes, `.note` and `.callout`.

````markdown
::: {#tip .note .callout level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

Check cross-references before publishing.

:::
````

Put strings such as `level="warning"` in Div attributes. Put booleans, numbers, lists and mappings in the opening `{.yaml .typeast-params}` block. Unmatched classes stay in the document structure. See [Composable Markdown](/builtins/composable-markdown) for the syntax and [Renderer](../extending/renderer) to define formatting for a class.
