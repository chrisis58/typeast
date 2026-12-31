# Independent sections

**English** · [简体中文](section.zh-CN.md)

The built-in `transform::section` Transform matches `Div.section`. Use `::: section` to give a chapter or a group of blocks its own Word section. By default the Writer places continuous section breaks at the edges.

When a section opens with a bookmarked heading or container, the Writer puts the new break before its opening bookmarks. Links and `PAGEREF` fields can target the original ID without moving bookmarks in Write.

```markdown
::: section

This content occupies its own section.

:::
```

A heading, span or image with the class `section` keeps its normal behavior. Use `.chapter` for ordinary chapters that share a Word section. Add [`.page-layout`](layout.md) to format the marked section.

````markdown
Introduction.

::: {.section .page-layout page-break="before"}

```{.yaml .typeast-params}
header:
  text: Appendix
```

Appendix content.

:::

Closing remarks.
````

The appendix starts on a new page. Closing remarks return to the surrounding layout with a continuous break. Adjacent requests share one boundary. The Writer skips empty ranges and avoids extra breaks at the start and end of the document.

## Compose chapters

Give each chapter the following front matter to request a new page whenever a parent [composes](compose.md) it. Keep a shared `.page-layout` on the parent if multiple chapters use the same header settings.

```yaml
---
classes: [chapter, section]
params:
  transform:
    section:
      page-break: before
---
```

Set a document default with `params.transform.section.page-break` in the entry. A local `page-break` attribute overrides that default. If the same Div also sets `params.transform.section.page-break`, the namespaced value wins.

For an inline excerpt, keep the content class `chapter` and omit `section` and its parameters. For a file used both ways, put `.section` on the wrapping Div at the composition site instead. Mark only one of the two ranges.

| `page-break` | At the start | At the end |
| --- | --- | --- |
| `none` (default) | Continuous | Continuous |
| `before` | New page | Continuous |
| `after` | Continuous | New page |
| `all` | New page | New page |

The Div must be at document level, possibly inside other Divs. Front matter `classes: [section]` marks the Div that wraps the entry or a composed source. A list item, table cell or note cannot host a Word section. Siblings may share an edge. An exclusive range may contain ordinary content and layout rules, but nesting another section mark raises `section_overlap`.

## Write your own Transform

Use the public API for custom selectors. Register this function with `engine.register(chapter)` in a plugin. Use it on chapters without `.section` to avoid marking a node twice.

Typeast ships `py.typed`. With `ctx: TransformContext`, an editor can suggest `Literal` values for `when` (`"enter"` or `"leave"`) and `page_break` (`"none"`, `"before"`, `"after"` or `"all"`). Pass ordinary strings. In Markdown the attribute is `page-break`. Python still validates the arguments at runtime.

```python
from typeast import TransformContext, renderer

@renderer.transform("Div.chapter")
def chapter(ctx: TransformContext) -> None:
    ctx.section.mark(exclusive=True, page_break="before")
    ctx.section.export("header-title", ctx.meta.get("title", ctx.path.stem))
```

A custom Transform can call `ctx.section.mark()` once on `:root` or a document-level Div. The defaults are `exclusive=False` and `page_break="none"`. Custom marks may nest only when both allow nesting. The built-in rule sets `exclusive=True`. Like `ctx.local` and section exports, a mark follows the original object if it moves. Removing or replacing it drops its mark. A copy starts unmarked. Submit marks during Transform, before `defer`.

If a Transform or its `ctx.defer(callback)` fails, Typeast adds the rule match to the diagnostic's `origin` and uses the matched source as the default `path`. A deferred failure has `stage="defer"`. For one callback checking many chapters, save each label with `ctx.path`. Report the offending file with `raise DiagnosticError("duplicate_label", "Repeated label", path=path, field="label")`. Read `origin.identifier` for the full Renderer identifier. For the built-in rule, `sections[].transform` in `inspect pipeline --final --json` is `transform::section`.

## Inspect the result

```sh
typeast inspect renderer transform::section --builtins
typeast inspect pipeline manuscript/main.md --final --explain Div.section --json
```

Use `--final` to check marks. Both `typeast parse` and the default preview stop before Transform. On success, `coverage.executed` includes `transform` and `defer`, `sections` lists the surviving marks and `layouts` describes the plan. Read all `diagnostics` on failure. For `section_overlap` remove the nested exclusive mark. For `partial_section` move the edge of a Layout or local setting to a section boundary, or mark the appropriate Div. The Writer checks native sections in raw content when creating the DOCX.
