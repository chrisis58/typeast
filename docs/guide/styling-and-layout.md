# Styling & Page Layout

Typeast separates **document-wide Word styling** (`docx` configuration and `StyleSet` definitions) from **section-scoped layout rules** (`@layout` bindings such as `page-layout`).

## Page geometry & document defaults

Configure paper size, margins, document defaults, East Asian grid, and typography in `manuscript/defaults.yml` or entry front matter:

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

- When `page-size` is set without `reference-doc`, Typeast applies the page dimensions and margins to a temporary copy of Pandoc's reference DOCX so images and tables size accurately, then cleans up the temporary file.
- Set `docx.reference-doc` (relative to the entry Markdown) if you want to start from an existing corporate or institutional `.docx` template; Typeast still applies declared `docx.styles`, margins, and layouts afterward.

See the [DOCX Configuration & Styles Reference](/reference/docx-options) for every supported property.

## Configuring Word styles (`docx.styles`)

Override built-in or custom Word styles by key under `docx.styles`:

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

### Fixed font colors (`font-color`)

Use `font-color` with a **quoted** six-digit hexadecimal RGB value (optional `#` prefix) to assign a fixed text color that overrides reference-doc colors and theme tints/shades:

```yaml
docx:
  styles:
    Heading 1:
      font-color: '000000'
```

Omit `font-color` to inherit the existing style color.

### Renaming display names

Use `display-name` to rename a custom style as shown in Word while keeping the stable key in YAML and Python renderers. Set `retain-name-alias: true` if older lookups still reference the original name.

## Section-scoped headers & page numbering (`page-layout`)

Wrap sections of an assembly (or declare `layout: page-layout` in front matter) to control running headers and page numbering per section:

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
  styles:
    Header EN: {type: paragraph, font-latin: Times New Roman, size-pt: 10}
---

::: {layout="page-layout"}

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

- `header` supports fixed `text`, Word `STYLEREF` `heading` (levels 1–9), or tab-aligned `left` and `right` fields where `{title: true}` reads `ctx.exports["header-title"]` (exported automatically by the built-in `markdown` renderer).
- `page-numbering` supports `format` (`decimal`, `upperRoman`, `lowerRoman`) and optional `start`.
- Use sibling layout scopes to change header content or restart page numbering; overlapping write targets in nested scopes trigger a `layout_conflict` preflight error.

## Header styles in front matter (`docx.header-style`)

Any template can select an existing shared paragraph style for its header:

```yaml
renderer: markdown
docx:
  header-style: Header EN
```

Precedence for header styles in an assembly:

1. **Document-level `docx.header-style`** (lowest priority, default across the document)
2. **Enclosing layout's `header.style`** (overrides document default for that scope)
3. **Current part's `docx.header-style`** (highest priority, applies only to that part)

Key rules:

- Define the style's actual font, size, and spacing in `docx.styles` or the reference DOCX. Empty, non-text, missing, or non-paragraph selections fail clearly.
- Switching header style alone preserves page-number format, continuation, inherited numbering, and explicit restarts.
- Static headers create a section boundary when their style changes while preserving header text, fields, media, and relationships. Dynamic headers read one title per physical section.
- Standalone exports apply `docx.header-style` to existing reference headers without altering their content. Use `docx.initial-header-style` to style (and create if blank) the document's initial default header.

## Renderer sections & page breaks

Typeast assigns logical section ownership from the root down and executes renderers from children up:

- `@renderer("chapter", section=True)` owns a logical section covering all descendants; its default `page_break` is `"all"` (`"before"`, `"after"`, `"all"`, or `"none"`).
- Uncovered leaves automatically receive continuous sections; ordinary containers without a section have `ctx.section is None`.
- Set `render-disable-section=true` on an embedded instance to opt out of its explicit section isolation and implicit page breaks (explicit `page_break` settings still apply).
- Consecutive page-break requests merge into a single boundary.

For full contract details on `LayoutTarget`, `ctx.section.export`, and custom `@layout` callbacks, see [`page-layout` & Layout Scopes](/builtins/layout).
