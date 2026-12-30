# Keep a group together

**English** · [简体中文](keep-together.zh-CN.md)

The `write::keep-together` Write rule matches `Div.keep-together`. Put related paragraphs in one fenced Div. No plugin registration or build queue entry is needed.

```markdown
::: keep-together

A short observation.

The explanation that belongs with it.

:::
```

Pandoc creates a Div. After conversion the rule sets Word's keep-lines setting on its paragraphs and keeps each paragraph with the next, stopping at the end of the group. If the group ends in a table, all paragraphs in its last row are terminal. The rule also requests that rows stay intact. Nested groups run first, so the outer group determines where the chain ends. Word still decides pagination if the group is longer than a page.

For an SVG in the group, [`svg-rasterize`](svg-rasterize.md) can prepare the image in `pre-render`. The full parse snapshot preserves the Div and its class. This Write rule applies pagination to the Word objects on each render.

The rule works in a chapter and in an assembled document. A plugin can replace it for a subset of groups using `@renderer.write(".appendix Div.keep-together", key="pagination.keep-together")`. Use `ctx.elements` to visit the native paragraphs and tables in the range.

Use `typeast inspect pipeline manuscript/main.md --final --explain "Div.keep-together" --json` to inspect the final `ancestors`, candidates and override reasons. This runs AST callbacks without writing a DOCX. When a Transform wraps existing nodes in a new group, the Div starts with empty `ctx.local` and each retained child keeps its own state.
