# Embed SVG illustrations in DOCX

**English** · [简体中文](svg-rasterize.zh-CN.md)

During `pre-render`, convert local SVG references to embedded PNG images. Explicit Markdown dimensions take precedence. Source SVG files stay intact.

```markdown
---
build:
  pre-render: [svg-rasterize]
---

![Flow](assets/flow.svg){width=12cm}
```

Enable this hook on the entry or in workspace defaults to process every chapter. Each queued invocation scans the entire AST once and converts each local file once. The report counts references in `references`, unique conversions in `converted` and repeated uses in `cache_hits`.

Use `render` or `publish` to test image loading and conversion. `check` stops after parsing.
