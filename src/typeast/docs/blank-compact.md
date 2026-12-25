# Compact Chinese spacing

**English** · [简体中文](blank-compact.zh-CN.md)

Remove ordinary spaces next to Han characters or Chinese punctuation after parsing. Spaces inside English phrases and the original Markdown files stay intact.

```yaml
build:
  post-parse: [blank-compact]
```

Enable this hook on the entry or in workspace defaults. Each queued invocation processes the entire Pandoc AST, including all assembled parts.
