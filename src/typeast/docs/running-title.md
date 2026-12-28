# Running title

**English** · [简体中文](running-title.zh-CN.md)

The `running-title` Transform rule matches `:root` on leave. It looks for `header-title`, then `title`, then the first level-one heading. If there is no level-one heading it uses the first heading, or the entry filename without its extension. Structured metadata stays intact. The rule stores a fallback in `ctx.state["typeast.title"]` for this build.

```markdown
---
classes: [page-layout]
header-title: Field notes
header:
  right: {title: true}
---

# Observations from three sites
```

The [page layout rule](layout.md) reads an explicit `header-title` section export first. To give each chapter its own title, load a plugin containing both rules below and put `classes: [chapter]` and `title` in each chapter's frontmatter.

```python
from typeast import layout, transform

@transform("Div.chapter")
def chapter_title(ctx):
    ctx.section.export("header-title", ctx.meta["title"])

@layout("Div.chapter", section=True)
def chapter_page(ctx):
    pass
```

Register both functions with `engine.register(chapter_title, chapter_page)` in the plugin's `install` method. A second export with the same key in a section is an error. For source syntax and composition see the [Composable Markdown parser](composable-markdown.md).
