# Layout scopes

**English** · [简体中文](layout.zh-CN.md)

The `layout::page-layout` rule applies to `.page-layout`. Use a class in front matter for an entire file. The same selector still matches when a parent inserts the file through a [composition link](compose.md).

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

To keep the cover separate, mark the following group as one [independent section](section.md). In this example both chapters are ordinary content. For separate chapters, move `.section` from the group to each chapter and leave `.page-layout` on the group.

````markdown
---
docx:
  page-size: A4
  margin-cm: {top: 2, bottom: 2.5, inside: 3, outside: 1.5}
---

[Cover](cover.md){.compose}

::: {.section .page-layout page-break="before"}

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

Use `engine.validate_parameters(source)` with a `LoadedSource` to check page settings without parsing the body. `typeast parse manuscript/main.md --json` checks the entry and composed sources after `post-parse`. It can flag `docx.page-numbering.start` below one. To preview Layout matches, run `typeast inspect pipeline manuscript/main.md`. Use `--final` to account for Transform and deferred edits. The Writer checks actual section coverage and style availability.

To tie a check to a document-wide Layout, register the rule first and call `engine.register_parameter_check(check_options, root_layout=my_layout)`. Only the winning rule at `:root` applies its check. Replacing the built-in `page.defaults` rule also disables its page option checks.

When a Transform, Write or Layout callback calls `ctx.warn()` or fails, Typeast automatically reports the matched rule and node in `origin`. For `defer` this is the match that registered the callback. If a Layout reports a value collected in another chapter, keep `ctx.path` with the value at collection time and use `raise DiagnosticError("invalid_label", "Missing label", path=path, field="label")`. This locates the data while keeping the Layout match.

## Built-in page-layout

Set `header.style` alone to format an existing header. To write content, choose one mode and optionally add a style. Set `text` for a fixed label, `heading` for a Word STYLEREF field at levels 1–9, or `left` and `right` for tab-aligned content. The last mode uses the [printable width](#paper-defaults). Either side accepts `{title: true}`. The rule reads `ctx.exports["header-title"]` first and falls back to the [document title](running-title.md).

For `page-numbering` use `decimal`, `upperRoman` or `lowerRoman` as `format`. A positive `start` applies on first entering the scope. Subsequent physical sections continue the count. The `layout::page-defaults` rule reads document defaults from `docx` on `:root`. Local `docx.header-style` and `docx.page-numbering` in composed sources can override the corresponding settings.

A composed source can cover several marked sections. Its `docx.page-numbering.start` takes effect once per occurrence. If another chapter overrides the start, the rest of the group continues from that chapter. Composing the group a second time applies its start again.

### Paper and margin defaults {#paper-defaults}

The Writer resolves page dimensions before Pandoc sizes images when a Layout rule matches or you set `docx.page-size`, `docx.margin-cm` or `docx.reference-doc`. Explicit settings take priority. Missing values come from the first section of the reference DOCX. Any dimensions still missing use Letter paper (21.59 × 27.94 cm), 3.175 cm side margins and 2.54 cm top and bottom margins. For landscape pages, set both width and height in the template.

Even without page settings, a Layout can call `ctx.document.add_table()` using the resolved width. If no Layout matches and all three settings are absent, Pandoc keeps its usual defaults.

The right header tab and the page number frame anchored to `bottom-margin` use the section’s printable width. A side gutter reduces this width once, even with mirrored margins. A top gutter reduces printable height. If either dimension leaves no room for content, check `invalid_docx_option`.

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

Run `typeast inspect renderer layout::page-layout` to see declared paths or `dynamic`. Use `typeast inspect pipeline entry.md --explain .page-layout --json` to preview the matched scopes. A preview `layout_conflict` appears in `warnings` and both declarations stay visible. Invalid Layout parameters go into `diagnostics` and fail the inspection. With `--final`, an overlap on the transformed tree also fails. Check `coverage.planned` before assuming any native Layout code ran.

## Sections and page breaks

A Layout selector may match `:root` or a document-level Div nested only inside other Divs. Its range must cover **whole sections**. Layouts and local `docx` settings never split a section. For a range that cuts through a section, `partial_section` identifies the offending Div or composed file. Align the range with existing marks or mark it in Transform.

Pandoc may generate a title block before the entry Div. For a layout that also covers that title, target `:root`. To style the body separately, mark the body with `.section`.

After `defer`, the final AST determines which [Transform marks](section.md) survive and which exports belong together. After Write callbacks edit the native objects, the Writer establishes physical Word sections and checks coverage against the actual content. Each Layout runs once per covered section, from outermost to innermost. One layout can span multiple sections. Several rules on one Div share the same range.

## Read section data

Use `TransformContext` to mark a section and `LayoutContext` to edit the resulting Word section. A type checker can distinguish the two `ctx.section` objects. `writes` accepts standard `LayoutTarget` values, plugin-defined names such as `"project.banner"` and callbacks that calculate targets from options.

```python
from typeast import LayoutContext, LayoutTarget, TransformContext, renderer

@renderer.transform("Div.chapter")
def label(ctx: TransformContext) -> None:
    ctx.section.mark(page_break="before")
    ctx.section.export("label", ctx.meta.get("title", ctx.path.stem))

@renderer.layout("Div.chapter", writes=LayoutTarget.HEADER)
def chapter_header(ctx: LayoutContext) -> None:
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["label"]
    ctx.report["section"] = ctx.section_index
```

Register both functions with `engine.register(label, chapter_header)` in a plugin. Use `classes: [chapter]` on the chapter. This example declares its own mark. Omit `ctx.section.mark(...)` if the built-in `.section` already marks that node.

- Transform submits JSON values through `ctx.section.export(key, value)` or `ctx.section.export(mapping)`. Contributions follow surviving nodes to their nearest section. Duplicate export keys in the same section fail the build. The export window closes before deferred callbacks.
- Layout receives a read-only snapshot through `ctx.exports`. Lists become tuples. Use `ctx.is_first` for one-time initialization and `ctx.section_index` for the zero-based physical section index.
- Edit the native python-docx `ctx.section` and `ctx.document` in place, return `None` and preserve the count and order of sections. Unlink the header or footer before changing an inherited story.
- `validate(params)` can reject invalid settings and `style_keys(params)` can request style dependencies. Both run during planning. Rule declarations also accept `styles`, `summary`, `docs` and `cli`.

## Build report

A schema 3 build report stores each executed Renderer once in `renderer.definitions`. Look up each call in `renderer.transform` or `renderer.write` by its `identifier`. For Layout, use the scope key, for example `renderer["definitions"]["layout::page-layout"]`. The installed engine version is `typeast_version`.

`renderer.layout` groups calls by matched scope. A record such as `scope["layout::page-layout"]` contains the source, physical section indices and total callback time. Its optional `report` maps physical index strings to nonempty per-section statistics. For index `i`, use `record.get("section_ids", {}).get(str(i), i)` to find the logical section ID.

If a Layout callback fails, the in-memory record in `engine.trace.layouts` includes `failed_section` and `error`. Rendering stops before publication writes a new build report. Check the current diagnostic before opening an existing report.

If a Transform changes a container or its classes, run `typeast inspect pipeline entry.md --final --explain .page-layout --json`. It runs AST callbacks and layout parameter checks. The `sections` list describes surviving marks. The `layouts` list describes planned scopes and write targets. Physical sections are determined after DOCX conversion. Layout can read `ctx.local` values set by Transform and Write on the same object. Layout calls on the same object share that dictionary across physical sections. After a move, the new position determines ancestry and section membership.
