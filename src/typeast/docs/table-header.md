# Table header rules

**English** · [简体中文](table-header.zh-CN.md)

The `table-header` Write rule matches `Table[custom-style]`. It reads `header-border-bottom-pt` from the table style named by the Pandoc attribute. Without that option it leaves the table alone.

```yaml
docx:
  styles:
    Results:
      type: table
      table:
        header-border-bottom-pt: 0.75
```

Assign `custom-style="Results"` to the Table, for example in a Transform rule that selects `Table.results`. For a multi-level header, a short line marks a parent cell above its child columns. The bottom rule follows the final header row and respects vertical merges.

To implement a different policy, register `@write("Table.results", key="table.header")` and edit `ctx.native`, a python-docx Table. The selection is made on the final AST. See [the parser reference](composable-markdown.md) for table IDs.
