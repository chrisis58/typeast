# Styling & Page Layout

Choose the scope of a change first. Put shared styles in `docx.styles` or a reference DOCX, format individual paragraphs and tables with a [Write rule](../extending/extension-points#native-formatting), and use `page-layout` for section headers and page numbers.

## Page geometry & document defaults

Configure paper size, margins, default fonts, East Asian grid, and typography in `manuscript/defaults.yml` or entry front matter:

```yaml
docx:
  page-size: A4
  margin-cm: 3
  header-distance-cm: 2.2
  footer-distance-cm: 2.2
  compress-images: false
  defaults:
    reset: true
    font-east-asian: SimSun
    font-latin: Times New Roman
    language: en-US
    language-east-asian: zh-CN
  grid:
    type: lines
    line-pitch-pt: 15.6
  typography:
    punctuation-compression: true
    balance-fullwidth-halfwidth: true
    compatibility-mode: 15
```

- Set both `page-size` and `margin-cm` for a specific text width. When only one is set, the Writer fills in [missing page dimensions](/reference/docx-options#paper-margins) before Pandoc sizes images.
- Set `docx.reference-doc` (relative to the entry directory) to build on an existing `.docx` template; your `docx.styles`, margins, and layouts still apply on top.

The [DOCX options reference](/reference/docx-options) lists the settings available in YAML. A Write rule can set other Word properties directly. For a local exception, edit `run.font` or `paragraph.paragraph_format`. Editing `paragraph.style.font` changes the shared definition and can affect paragraphs in other chapters.

## Word styles (`docx.styles`)

Override built-in Word styles (`Normal`, `Heading 1`, `Header`) or create custom styles (`type: paragraph | character | table`) by key:

```yaml
docx:
  styles:
    Normal:
      font-latin: Times New Roman
      font-east-asian: SimSun
      size-pt: 12
      line-spacing-pt: 20
      widow-control: false
      kerning-pt: 1
    Heading 1:
      bold: true
      size-pt: 16
      font-color: '000000'
      space-before-lines: 0.5
      space-after-lines: 0.5
      keep-with-next: true
    Header:
      type: paragraph
      built-in: true
      snap-to-grid: false
      border-bottom-pt: 0.5
      border-bottom-space-pt: 1
```

- Use a quoted 6-digit RGB hex value (e.g. `font-color: '000000'`) to override theme colors; omit it to inherit.
- Use `display-name` to rename a custom style in Word while keeping a stable YAML/Python key (add `retain-name-alias: true` to preserve the old name as an alias).

## Section headers & page numbering (`page-layout`)

Mark an independent section with [`.section`](/builtins/section) and pair it with `.page-layout` (or put `.page-layout` on a wrapper around chapters that already mark their own sections, or `classes: [page-layout]` on the entry for the whole body):

````markdown
::: {.section .page-layout}

```{.yaml .typeast-params}
header:
  left: Technical Report
  right: {title: true}
  style: Header
page-numbering:
  format: decimal
  start: 1
```

[Introduction](chapters/intro.md){.compose}

[Architecture](chapters/architecture.md){.compose}

:::
````

- **`header`**: Set `style` alone or combine it with one content mode—fixed `text`, Word STYLEREF `heading` (1–9), or tab-aligned `left` / `right` (uses the [printable width](/builtins/layout#paper-defaults)). `{title: true}` reads the section's `header-title` export or falls back to the document title (see [Running title](/builtins/running-title)).
- **`page-numbering`**: Supports `format` (`decimal`, `upperRoman`, `lowerRoman`) and optional `start`.
- Use sibling sections to switch headers or restart numbering. Conflicting nested writes raise `layout_conflict`; partial section coverage raises `partial_section`.

## Switching header styles per chapter (`docx.header-style`)

Define a paragraph style (e.g. `Header EN`) under `docx.styles` or in `reference-doc`:

```yaml
Header EN:
  type: paragraph
  font-latin: Times New Roman
  size-pt: 10
  alignment: right
```

Then mark the composed chapter as its own section and select the style in its front matter (keeping `.page-layout` on the outer wrapper without `.section`):

```yaml
classes: [section]
docx:
  header-style: Header EN
```

Precedence: document `docx.header-style` < enclosing layout `header.style` < chapter `docx.header-style`. Use `docx.initial-header-style` for the initial default header of standalone documents.

## Reuse a layout

Suppose each newsletter issue has a different header but uses the same paper size, margins and page numbering. Keep the shared settings in a [YAML preset](./workspace-and-config#package-presets) and set the header in each issue’s [`.page-layout`](/builtins/layout).

To distribute styles and custom formatting rules to other workspaces, see [Style sets](../extending/lifecycle-and-hooks#style-sets) and [Renderer](../extending/renderer).
