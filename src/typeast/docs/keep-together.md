# Keep a group together

**English** · [简体中文](keep-together.zh-CN.md)

The `keep-together` Write rule matches `Div.keep-together`. Put related paragraphs in one fenced Div. No plugin registration or build queue entry is needed.

```markdown
::: keep-together

A short observation.

The explanation that belongs with it.

:::
```

Pandoc creates a Div. After conversion the rule sets Word's keep-lines setting on its paragraphs and keeps each paragraph with the next, stopping at the end of the group. It also prevents table rows from splitting. Word still decides pagination if the group is longer than a page.

The rule works in a chapter and in an assembled document. A plugin can replace it for a subset of groups using `@write(".appendix Div.keep-together", key="pagination.keep-together")`. Use `ctx.elements` to visit the native paragraphs and tables in the range.
