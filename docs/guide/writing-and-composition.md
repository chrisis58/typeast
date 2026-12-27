# Writing & Composition

Typeast builds on Pandoc Markdown so authors can write ordinary Markdown for prose while using structured conventions for multi-file assembly, reusable blocks, tables, and pagination hints.

## Single-file templates

The [Markdown parser](/builtins/markdown-parser) reads each source and the [Markdown renderer](/builtins/markdown) passes its blocks through by default. The parser reference pairs source examples with their ASTs. A single file can start like this.

```markdown
---
title: Architecture Overview
---

# Architecture Overview

A paragraph with **emphasis**, equations like $E = mc^2$, and relative images `![Diagram](assets/diagram.png)`.
```

- Image and attachment paths resolve relative to the declaring Markdown file.
- Local attachment links are automatically rebased relative to each DOCX destination (including `-o` and `--keep-intermediate`), while the attachment files stay in place.
- Images are embedded directly into the DOCX. Enable [`svg-rasterize`](/builtins/svg-rasterize) in `build.pre-render` to embed local `.svg` illustrations as crisp PNGs.

## Compose chapters in Markdown

The default `markdown` parser expands `[Title](path.md){.compose}` in place. Each link needs a paragraph of its own, with blank lines between paragraphs. No front matter is required.

```markdown
[Introduction](chapters/intro.md){.compose #opening}

The following chapter describes our method.

[Methodology](chapters/methods.md){.compose}

[Results](chapters/results.md){.compose}
```

- Use relative `.md` paths from the current file. An optional `#id` names a specific instance. Child templates may include other chapters. Cycles are reported.
- Ordinary Markdown links and lists keep their meaning. Place composition links at document level or in a layout Div. Inline and list-item composition links are errors.
- **Cross-file references & footnotes**: The entry and its nested Markdown templates are read together by Pandoc so footnotes and reference link definitions (e.g. `[fig]: plot.png` in one file referenced from another) work seamlessly across files.
- **Repeated templates & anchors**: If a template is included multiple times, the first instance keeps explicit anchors like `#intro`; later instances automatically prefix conflicting anchors (e.g. `#part-chapter-2--intro`) and update internal links. Duplicate global IDs across distinct templates raise a clear error listing both files.
- **Standalone child previews**: Every child chapter remains a valid Markdown template that can be rendered or published on its own for quick previews.

See the full built-in help for [composition links](/builtins/compose).

## Reference figures, tables and equations {#numbered-references}

Give each object a stable ID. The optional [`numbered-references` hook](/builtins/numbered-references) identifies its type from the combined Pandoc AST. A name such as `energy` is sufficient. After moving the formula to another chapter, rebuild to update `[](#energy)`. Use `[energy relation](#energy)` to keep your own link text.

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

Prefer the HTML Div for formulas when writing in VS Code. Leave a blank line between each tag and the math. Pandoc's fenced Div (`::: {#energy}` … `:::`) produces the same result. Keep only one display formula inside the Div. The `.equation` class is optional.

The hook fills the three links with “Figure 1”, “Table 1” and “Equation 1”. Renderers can use the same numbers to style captions and equations. The default Markdown renderer preserves your original captions and math.

## Binding custom renderers in the body

Invoke any registered renderer inside Markdown using a Pandoc fenced Div with `renderer="..."`:

````markdown
::: {#tip .note renderer="callout" level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

Check cross-references before publishing.

:::
````

- Simple string parameters can be written as Div attributes; booleans, numbers, lists, and nested mappings go into a leading `{.yaml .typeast-params}` code block.
- Inner bindings render before outer bindings.
- Only the `renderer` attribute triggers dispatch; ordinary classes and later YAML blocks stay regular Markdown content.

See [Markdown renderer](/builtins/markdown) for local profiles, subtree `provide`, and `typeast.context.source`.

## Keeping short blocks together (`keep-together`)

Wrap short paragraphs, lists, images, equations, or small tables in a `::: keep-together` fence to ask Word to keep the block on a single page:

```markdown
::: keep-together
**Local notes**

Keep this heading and explanation together on the same page.
:::
```

- Supported across all templates with no extra front matter or plugin setup.
- Use more colons on the outer fence (e.g. `::::`) when nesting fenced blocks.
- Preserves existing fonts, indents, numbering, and heading styles while applying Word's `keepLines` and `keepNext` constraints up to the outer boundary.
- Best suited for short callouts or figure+caption groups—content taller than one page, explicit page breaks, section breaks, and heading page-break rules may still split it. Markdown previews do not simulate Word pagination.

## HTML tables (`<table>`)

Complex tables with merged cells or explicit column widths can be written as raw HTML `<table>` blocks directly inside Markdown:

```html
<table>
  <colgroup>
    <col style="width: 25%" />
    <col style="width: 75%" />
  </colgroup>
  <thead>
    <tr>
      <th>Field</th>
      <th>Description</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td rowspan="2">Header</td>
      <td>Supports <strong>Markdown</strong>, math $x + y$, and citations inside cells.</td>
    </tr>
    <tr>
      <td>Handles <code>rowspan</code>, <code>colspan</code>, and percentage column widths.</td>
    </tr>
  </tbody>
</table>
```

Typeast converts HTML `<table>` elements into native Pandoc `Table` blocks before renderer dispatch while preserving Markdown syntax, citations, math, footnotes, links, and relative images inside cells. Code block examples containing HTML remain untouched.

## Citations & automatic bibliography sorting

Typeast runs Pandoc `--citeproc` during DOCX generation. Declare your BibTeX/CSL files in the entry front matter (or `manuscript/defaults.yml`) and cite entries in Markdown with `[@key]`:

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- **LaTeX-style automatic sorting & numbering**: Choose an author-year CSL for alphabetical sorting or a numeric CSL (such as IEEE or GB/T 7714) for citation-order numbering (`[1], [2]`)—reordering chapters updates every citation and reference automatically, and you can switch styles per `--profile`.
- **Extensible beyond CSL**: For institution-specific rules (such as bilingual reference grouping, strict missing/unused citation checks, or custom citation formatting), inspect or transform `Cite` nodes in a `@post_parse` hook and output custom bibliography blocks with a `@renderer`.

## Chinese/English spacing (`blank-compact`)

For mixed Chinese and English manuscripts, enable [`blank-compact`](/builtins/blank-compact) in `build.post-parse`:

```yaml
build:
  post-parse: [blank-compact]
```

It strips ordinary spaces adjacent to Han characters and Chinese punctuation in visible text and standard `keywords` metadata while preserving English word spacing, inline math, code, link targets, and your original source files.
