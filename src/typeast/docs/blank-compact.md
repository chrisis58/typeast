# Compact Chinese spacing

**English** · [简体中文](blank-compact.zh-CN.md)

Remove ordinary spaces next to Han characters or Chinese punctuation after parsing. Spaces inside English phrases and the original Markdown files stay intact.

```yaml
build:
  post-parse: [blank-compact]
```

Enable this hook on the entry or in workspace defaults. Each queued invocation processes the entire Pandoc AST, including all assembled parts.

## Check the result in a plugin

Register this callback with `engine.register(count_spaces)` and set `build.post-parse` to `[blank-compact, count-spaces]`. The second hook records the number of Pandoc `Space` nodes left in the document body.

```python
from typeast import PostParseContext, hook, nodes


@hook.post_parse("count-spaces")
def count_spaces(ctx: PostParseContext) -> None:
    ctx.report["spaces"] = sum(1 for _ in nodes(ctx.ast["blocks"], "Space"))
```
