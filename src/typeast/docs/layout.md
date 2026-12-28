# Layout scopes

**English** · [简体中文](layout.zh-CN.md)

The `page-layout` rule applies to `.page-layout`. Use a class in front matter for an entire file. The same selector still matches when a parent inserts the file through a [composition link](compose.md).

```markdown
---
classes: [page-layout]
header:
  text: Example
page-numbering:
  format: upperRoman
  start: 1
---
```

A rule reads ordinary fields through `ctx.meta` and its settings through `ctx.meta.param(key, default)`. For example, `params.layout.page-layout.header` supplies a default. A local `header` in a Div's parameter block can override it. Use `ctx.meta.inject(key, default=...)` for inherited values.

To limit the layout to part of the document, put the class on a fenced Div. Keep paragraphs and composition links at document level inside it.

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
---

[Cover](cover.md){.compose}

::: page-layout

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

Use `header.style` with one content mode. Set `text` for a fixed label, `heading` for a Word STYLEREF field at levels 1–9, or `left` and `right` for tab-aligned content. The last mode needs page width and side margins. Either side accepts `{title: true}`. The rule reads `ctx.exports["header-title"]` first and falls back to the [document title](running-title.md).

For `page-numbering` use `decimal`, `upperRoman` or `lowerRoman` as `format`. A positive `start` applies on first entering the scope. Subsequent physical sections continue the count. The `page-defaults` rule reads document defaults from `docx` on `:root`. Local `docx.header-style` and `docx.page-numbering` in composed sources can override the corresponding settings.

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

A pure function can compute `writes` from the local parameters. Preview and rendering may call it separately. Equivalent enum and string values collapse to a single path.

On one scope chain, matching paths or parent and child paths trigger `layout_conflict`. For example, `header` conflicts with `header.style`, while `header.content` and `header.style` can coexist. Sibling scopes are independent. Depending on settings, `page-layout` declares `header.content`, `header.style`, `footer` and `page-numbering`. Undeclared writes bypass static checks. Declarations do not restrict native object access.

Use `typeast inspect rules page-layout` to see declared paths or `dynamic`. Run `typeast inspect pipeline entry.md --explain .page-layout --json` to see preflight matches and layout targets.

## Sections and page breaks

A layout selector can match `:root` or a document-level Div nested only inside other Divs. A matching Div scopes a continuous section by default. `section=True` requests new pages at both edges. Use `page_break="before"`, `"after"`, `"all"` or `"none"` to choose the sides explicitly. Adjacent requests share a boundary. The engine avoids extra breaks at the beginning and end of the document.

The engine applies Write rules before it finalizes Word sections. For each physical section, Layout rules run from the outermost scope to the innermost. Each scope runs once per covered section. A child may create a nested section. Content after the child resumes the surrounding scope. Matching several rules on one Div shares the boundary.

## Read section data

```python
from typeast import LayoutTarget, layout, transform

@transform("Div.chapter")
def label(ctx):
    ctx.section.export("label", ctx.meta.get("title", ctx.path.stem))

@layout("Div.chapter", section=True, writes=LayoutTarget.HEADER)
def chapter_header(ctx):
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["label"]
    ctx.report["section"] = ctx.section_index
```

Register both functions with `engine.register(label, chapter_header)` in a plugin. Use `classes: [chapter]` on the chapter. The two declarations have different jobs and can be replaced independently.

- Transform submits JSON values through `ctx.section.export(key, value)` or `ctx.section.export(mapping)`. Contributions follow surviving nodes to their nearest section. Duplicate export keys in the same section fail the build. The export window closes before deferred callbacks.
- Layout receives a read-only snapshot through `ctx.exports`. Lists become tuples. Use `ctx.is_first` for one-time initialization and `ctx.section_index` for the zero-based physical section index.
- Edit the native python-docx `ctx.section` and `ctx.document` in place, return `None` and preserve the count and order of sections. Unlink the header or footer before changing an inherited story.
- `validate(params)` can reject invalid settings and `style_keys(params)` can request style dependencies. Both run during planning. Rule declarations also accept `styles`, `summary`, `docs` and `cli`.

## Build report

The `rules` array records Transform and Write invocations. The `layouts` array groups Layout calls by matched scope. Each record lists the source, physical sections, total callback time and nonempty per-section reports. For a physical index `i`, read `record.get("section_ids", {}).get(str(i), i)` to find the logical scope ID. On failure the record also includes `failed_section` and `error`.

If a Transform changes a container or its classes, run `typeast inspect pipeline entry.md --final --explain .page-layout --json`. It runs AST callbacks and layout parameter checks. The `layouts` list describes planned scopes and targets. Physical sections are determined after DOCX conversion. Layout can read `ctx.local` values set by Transform and Write on the same object. Layout calls on the same object share that dictionary across physical sections. After a move, the new position determines ancestry and section membership.
