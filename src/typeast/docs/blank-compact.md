# Compact Chinese spacing

**English** · [简体中文](blank-compact.zh-CN.md)

Remove ordinary spaces next to Han characters or Chinese punctuation after parsing. Spaces inside English phrases and the original Markdown files stay intact.

```yaml
build:
  post-parse: [blank-compact]
```

Enable this hook on the entry or in workspace defaults. It processes the assembled body, including headings, table cells and image alt text. It also compacts strings in `keywords` lists on the entry and composed sources. It leaves other metadata, code and the contents of math expressions alone.

For example, `中文 API guide` becomes `中文API guide`. The hook removes ordinary spaces on either side of Han characters or Chinese punctuation, including across bold text and link labels. Line breaks and nonbreaking spaces are preserved.

## Check the result in a plugin

Register this callback with `engine.register(count_spaces)` and set `build.post-parse` to `[blank-compact, count-spaces]`. The second hook records the number of Pandoc `Space` nodes left in the document body.

```python
from typeast import PostParseContext, hook, nodes


@hook.post_parse("count-spaces")
def count_spaces(ctx: PostParseContext) -> None:
    ctx.report["spaces"] = sum(1 for _ in nodes(ctx.ast["blocks"], "Space"))
```
