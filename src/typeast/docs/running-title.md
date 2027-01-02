# Running title

**English** · [简体中文](running-title.zh-CN.md)

The `transform::running-title` Transform rule matches `:root` on leave. It looks for `header-title`, then `title`, then the first level-one heading. If there is no level-one heading it uses the first heading, or the entry filename without its extension. The rule stores the result in `ctx.state["typeast.title"]` for this build.

For each metadata key, the rule checks `params.transform.running-title` first and uses the document field if that parameter is absent. It accepts nonblank strings and numbers, skips booleans and structured data, and collapses spaces, tabs and line breaks. It also normalizes the document’s `header-title` in place when it is a string.

The built-in rule uses `when="leave"` to see changes made while visiting headings. A deferred edit runs later. For your own rules `when="enter"` is the default and runs before children. Type checkers read both values from the decorator's `Literal` annotation.

Run `typeast inspect renderer transform::running-title --json` for the registered selector and provider. The short name works when unique. CLI JSON uses `schema_version: 3` and always returns `detail.identifier` with the type prefix. In a build report, use that identifier to look up `renderer.definitions["transform::running-title"]` and its calls in `renderer.transform`.

```markdown
---
docx:
  page-size: A4
  margin-cm: 2.5
classes: [page-layout]
header-title: Field notes
header:
  right: {title: true}
---

# Observations from three sites
```

The [page layout rule](layout.md) reads an explicit `header-title` section export first. To give each chapter its own title, put `classes: [chapter, section]` and `title` in each chapter’s front matter. The [built-in Transform](section.md) marks the section. The rule below exports the title.

```python
from typeast import TransformContext, renderer, toolkit

@renderer.transform(".chapter")
def chapter_title(ctx: TransformContext) -> None:
    title = toolkit.text(ctx.meta["title"], "title", nonempty=True)
    ctx.section.export("header-title", title.strip())
```

Here `toolkit.text` accepts a chapter `title` supplied as text or a number and rejects blank strings and booleans. To read a Pandoc heading instead, use `toolkit.plain` on its inlines as the built-in rule does.

Register the function with `engine.register(chapter_title)` in the plugin's `install` method. A second export with the same key in a section is an error. For source syntax and composition see the [Composable Markdown parser](composable-markdown.md).

## Choose where to store a title

- Keep the document fallback in `ctx.state`. It resets on each build.
- Transform, deferred callbacks, Write and Layout on the same chapter Div can share `ctx.local`. Moving the object preserves state. New wrappers, replacements and `deepcopy` copies start empty even with the same ID.
- Use `ctx.section.export` for titles needed by other layouts in the section. Typeast collects exports from nodes retained in the final tree. Scheduled callbacks still run, but a replacement does not inherit a removed node’s exports.

Use `typeast inspect pipeline manuscript/main.md --final --explain "Div.chapter" --json` to check chapter matches and surviving section marks. This runs AST callbacks and omits local state and section export values from the results.
