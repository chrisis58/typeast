# Styling & Page Layout

Typeast separates **document-wide Word styling** (`docx` settings in YAML) from **section-scoped layout rules** (`page-layout` for headers and page numbering). Update one style definition and every chapter stays consistent.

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

- **No reference DOCX required**: When you set `page-size` without `reference-doc`, Typeast applies your page geometry automatically so figures and tables size to the true text width.
- **Bring an existing Word template**: Set `docx.reference-doc` (relative to the entry Markdown) to inherit a corporate or institutional `.docx`; Typeast still applies your declared `docx.styles`, margins, and layouts afterward.

See the [DOCX Configuration & Styles Reference](/reference/docx-options) for every supported field (including table styles, footnote pictures, and picture display warnings).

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

- **Fixed colors (`font-color`)**: Use a **quoted** 6-digit hex RGB value (e.g. `'000000'`) to override reference-doc colors and theme tints; omit it to inherit.
- **Friendly Word display names (`display-name`)**: Rename how a custom style appears in Word while keeping its stable key in YAML and plugins (add `retain-name-alias: true` if older lookups still use the old name).

## Section headers & page numbering (`page-layout`)

Use [`.section`](/builtins/section) to mark one section. Add `.page-layout` on the same Div to format it. For a group of chapters with their own section marks, keep only `.page-layout` on the wrapper. Use `classes: [page-layout]` on the entry for the whole body. If Pandoc generates a separate title block, see [Layout scopes](/builtins/layout) for how to include or separate it.

````markdown
::: {.section .page-layout}

```{.yaml .typeast-params}
header:
  left: Technical Report
  right: {title: true}
  style: Header EN
page-numbering:
  format: decimal
  start: 1
```

[Introduction](chapters/intro.md){.compose}

[Architecture](chapters/architecture.md){.compose}

:::
````

- **`header`** supports fixed `text`, Word STYLEREF `heading` at levels 1–9, or tab-aligned `left` and `right` fields. A `{title: true}` field uses the section’s `header-title` export or the document title. See [Running title](/builtins/running-title) for per-chapter titles.
- **`page-numbering`** supports `format` (`decimal`, `upperRoman`, `lowerRoman`) and optional `start`.
- Use sibling sections to switch headers or restart numbering. Nested layouts that write the same target fail with `layout_conflict`. A layout that covers only part of a section fails with `partial_section`.

## Switching header styles per chapter (`docx.header-style`)

To change the header style for a composed chapter, give it a section boundary and set its local style.

```yaml
classes: [section]
docx:
  header-style: Header EN
```

Precedence from lowest to highest: document-level `docx.header-style` < enclosing layout's `header.style` < chapter's `docx.header-style`. Define the style's typography under `docx.styles` (or in `reference-doc`). For standalone documents, `docx.initial-header-style` styles the initial default header.

## Custom section layouts & plugin styles

Plugins can define `StyleSet` bundles. To start a chapter on a new page, call `ctx.section.mark(page_break="before")` in a Transform on `Div.chapter`. See [Selectors and rules](/extending/rules), [Style sets](/extending/lifecycle-and-hooks) and [Layout scopes](/builtins/layout).
