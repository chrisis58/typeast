# Layout scopes

**English** · [简体中文](layout.zh-CN.md)

Bind a native Word layout callback with `layout`. In front matter it covers the current template, including an assembly's expanded subtree. The scope ends with that template.

```yaml
---
renderer: markdown
layout: page-layout
header:
  text: Example
page-numbering:
  format: upperRoman
  start: 1
---
```

The renderer and layout share the same ordinary fields through `ctx.meta`. Each reads its own settings with `ctx.meta.param(key, default)`. For example, `params.layout.page-layout.header` supplies a header default and a local `header` on a Div takes precedence. Use `ctx.meta.inject(key, default=...)` for a value shared with descendants.

A document-level Div can declare both `renderer` and `layout`. A renderer-bound Div can also set `layout` in its first `.yaml .typeast-params` block. Composition and Markdown export preserve the binding. A layout-only Div can contain ordinary Markdown, renderer Divs or nested layouts. It can also group [composition links](compose.md). Nested nodes inside table cells or renderer Divs cannot switch physical sections. Ordinary classes retain Pandoc semantics.

A Div such as `::: {#part .chapter layout="page-layout" lang="en"}` keeps its Pandoc ID, classes and ordinary attributes after rendering. The link `[Read the chapter](#part)` can target the resulting Word bookmark. Typeast consumes the `layout`, `renderer` and `render-disable-section` attributes. A container with no remaining attributes can be unwrapped.

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
---

[Cover](cover.md){.compose}

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: Example
  right: {title: true}
page-numbering:
  format: decimal
  start: 1
```

[First](one.md){.compose}

[Next](two.md){.compose}

:::
````

## Built-in page-layout

`header` accepts a `style` and one content mode. Use `text` for fixed text, `heading` for a Word STYLEREF field at levels 1–9, or `left` and `right` for tab-aligned content. The last mode needs page width and side margins. Either side accepts `{title: true}` to read `ctx.exports["header-title"]`. Custom renderers supply this key through `ctx.section.export`. See how the [Markdown renderer](markdown.md#section-output) selects the running title. Set text and style on one binding or nest separate bindings. The part's `docx.header-style` takes precedence.

For `page-numbering`, choose `decimal`, `upperRoman` or `lowerRoman` as `format`. An optional positive integer `start` applies upon entering a binding. Subsequent physical sections continue the count. Parts can override individual fields through `docx.page-numbering`. The entry defines document defaults. Move older layout group settings into the leading parameter block of each container and remove the old table.

## Write targets and conflicts

Import `LayoutTarget` from `typeast`. Use `writes=LayoutTarget.HEADER_STYLE` for style changes alone or `writes=(LayoutTarget.FOOTER, LayoutTarget.PAGE_NUMBERING)` for a numbered footer.

| Member | Path | Scope |
| --- | --- | --- |
| `HEADER` | `header` | Whole header |
| `HEADER_CONTENT` | `header.content` | Header text, images and fields |
| `HEADER_STYLE` | `header.style` | Header formatting |
| `FOOTER` | `footer` | Whole footer |
| `FOOTER_CONTENT` | `footer.content` | Footer text, images and fields |
| `FOOTER_STYLE` | `footer.style` | Footer formatting |
| `PAGE_NUMBERING` | `page-numbering` | Number format and starting value |
| `PAGE_SIZE` | `page-size` | Paper size and orientation |
| `PAGE_MARGINS` | `page-margins` | Margins |
| `COLUMNS` | `columns` | Text columns |

Combine enums with custom strings such as `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")`. Dotted paths are case-sensitive. Each segment accepts letters, digits, underscores and hyphens. Prefix independent features with your package name. For header content use `HEADER_CONTENT` or a subpath so other writers can detect overlap.

A pure function can compute `writes` from local parameters. Parsing and preflight may call it repeatedly. Equivalent enum and string values collapse to one path. Inspection and reports use strings.

On one scope chain, matching paths or parent and child paths trigger `layout_conflict`. For example, `header` conflicts with `header.style`, while `header.content` and `header.style` can coexist. Sibling scopes are independent. Depending on settings, `page-layout` declares `header.content`, `header.style`, `footer` and `page-numbering`. Undeclared writes bypass static checks. Declarations do not restrict native object access.

`typeast inspect layouts NAME` shows declared paths or `dynamic`. Use `typeast inspect pipeline entry.md --json` for resolved `writes` on each binding.

## Renderer sections and page breaks

After assembly, Typeast assigns ownership from the root down. Content callbacks run from children up. Layout containers do not own sections.

| `section_role` | Condition | Export destination |
| --- | --- | --- |
| `explicit` | First effective `section=True` on this branch | New section |
| `inherited` | An ancestor owns a section | That ancestor's section at any depth |
| `leaf` | No owner or independently sectioned child | Automatic continuous section |
| `container` | No owner and children need separate groups | None, `ctx.section is None` |

```text
markdown
├── chapter (section=True)        Section 1
│   └── note                      Section 1
│       └── figure                Section 1
└── group                         none
    ├── label                     Section 2, continuous by default
    └── label                     Section 3, continuous by default
```

`@renderer` defaults to `section=False`. Independent leaves can reuse export keys. Table cells, list items and footnotes inherit their enclosing section because they cannot contain document-level section breaks. Page breaks in cells or footnotes raise `invalid_page_boundary` at preflight. Consecutive unbound paragraphs in a layout form implicit Markdown groups with their own sections.

A custom container's leading and trailing content uses its current layout. It cannot read child exports. Preserve child section and page markers exactly once when rendering DOCX. Removing or duplicating them breaks writing. For shared subtree data set `section=True` on the parent.

| `page_break` | Before | After |
| --- | --- | --- |
| `"none"` | No request | No request |
| `"before"` | Break | No request |
| `"after"` | No request | Break |
| `"all"` | Break | Break |

An isolated section defaults to `"all"`, ordinary content to `"none"`. A section boundary without a requested break is continuous. Ordinary content can request a page break independently. Adjacent requests merge if either side asks for a break. The engine adds no extra separator at the start or end. Paragraph styles and Word pagination may still move content.

A second explicit section inside an explicit ancestor fails preflight. To reuse an isolated renderer inside another section, disable isolation for that instance.

```markdown
::: {renderer="chapter" render-disable-section="true"}
Embedded content
:::
```

`render-disable-section` defaults to `false`. Set it in Div attributes, a `.yaml .typeast-params` block, front matter or the selected profile. It cancels only explicit isolation and its implicit breaks. An explicit `page_break` stays in effect. Normal grouping still gives an uncovered leaf a continuous section. Typeast consumes the flag. Use `inspect renderers NAME` for registered defaults and `inspect pipeline entry.md --json` for effective `section`, `page_break`, `section_role` and `section_id` in `bindings`.

Layouts run per physical section. Continuous sections may share a page even with different headers or footers. Request a page change via `page_break`. Layout writes must still be disjoint within a section.

## Read renderer output

Renderers submit data with `ctx.section.export(key, value)` or `ctx.section.export(mapping)` and return only a Pandoc block list (`typeast.RendererResult`). Update callbacks that return a pair of blocks and exports.

```python
from typeast import LayoutContext, LayoutTarget, RendererContext, RendererResult, layout, renderer

@renderer("chapter", section=True, page_break="all")
def chapter(ctx: RendererContext) -> RendererResult:
    ctx.section.export("header-title", ctx.meta["short-title"])
    return ctx.blocks

@layout("running-title", writes=LayoutTarget.HEADER)
def running_title(ctx: LayoutContext):
    story = ctx.section.header
    story.is_linked_to_previous = False
    story.paragraphs[0].text = ctx.exports.get("header-title", "")
```

- In `RendererContext`, `ctx.section` writes to a logical section. In `LayoutContext` it is a native Word section, with logical data in `ctx.exports`.
- Export only during your callback. Values are copied on submission. Use string-keyed mappings, lists, strings, finite numbers, booleans or `None`. Failed calls discard pending contributions.
- Keys merge per section. Duplicates report both sources even for identical values. Parents cannot read child exports.
- Guard reusable containers with `if ctx.section is not None` to avoid `missing_section`.
- Each layout reads an immutable snapshot. Mappings are read-only and lists become tuples. Only renderers export data.
- Local `ctx.meta` and shared `ctx.meta.inject(key, default=...)` do not override exports. Each render computes its own runtime data.
- The `renderers` tree in `.build.json` retains each call's `exports`. Use `report` for diagnostics and statistics. Keep sensitive data out of both, including data removed later during publication.

## Develop a layout

```python
from typeast import LayoutContext, LayoutTarget, layout

@layout("label", writes=(LayoutTarget.HEADER,), summary="Write a section label.")
def label(ctx: LayoutContext) -> None:
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.meta.param("text", ctx.meta.get("text"))
    ctx.report["section"] = ctx.section_index
```

Register with `engine.register(label)` or load an extension file. Bind with `::: {layout="label" text="Notes"}`. Attributes are strings. Put booleans, lists and nested objects in the first `.yaml .typeast-params` block. Avoid duplicate keys across the two sources. The entry selects local profiles and controls all queues. `ctx.meta.inject("theme.color", default="black")` reads at the binding. `provide` applies to descendants.

- `@layout` accepts `cli`, `summary`, `docs` and `styles`. Use `validate(params)` for preflight checks and `style_keys(params)` to activate sets referenced by parameter values.
- CONTENT renders blocks and records boundaries. WRITE runs Pandoc and creates physical sections in memory. LAYOUT visits each section in order, from outer to inner scopes. Each binding runs once per covered section. Repeated bindings count independently. Preflight, expansion and AST-only rendering skip native layouts. `post-render` receives the formatted DOCX.
- Modify native python-docx objects `ctx.document` and `ctx.section` in place and return `None`. Preserve section count and order. Unlink headers or footers from the previous section when necessary. `ctx.is_first` marks the first call for that binding. `ctx.section_index` is zero-based. Use `ctx.path`, `ctx.meta` and `ctx.styles` for the source, parameters and resolved styles.
- Log with `ctx.log.info(...)` and record per-section data in `ctx.report`. Use `typeast inspect layouts` and `typeast inspect layouts page-layout --json` for discovery. Pipeline inspection lists logical bindings and targets. Physical section counts are available after writing.

## Build report

`engine.trace.layouts` and the `layouts` array in `.build.json` summarize executed bindings in declaration order. Each occurrence has its own `source`, zero-based physical `sections`, cumulative `elapsed_seconds` and `report`. For `label` covering sections 1 and 2, the report is `{"1": {"section": 1}, "2": {"section": 2}}`. Empty sections are omitted. An empty report remains `{}`.

Map a physical index to a renderer's logical `section_id` with `record.get("section_ids", {}).get(str(index), index)`. Only differing IDs need an entry. A null value means no logical section. Successful records omit status. On failure the in-memory trace retains `status`, `failed_section`, `error` and earlier reports.
