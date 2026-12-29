# Table header rules

**English** · [简体中文](table-header.zh-CN.md)

The `write::table-header` Write rule matches `Table[custom-style]`. It reads `header-border-bottom-pt` from the table style named by the Pandoc attribute. Without that option it leaves the table alone.

```yaml
docx:
  styles:
    Results:
      type: table
      table:
        header-border-bottom-pt: 0.75
```

Assign `custom-style="Results"` to the Table, for example in a Transform rule that selects `Table.results`. For a multi-level header, a short line marks a parent cell above its child columns. The bottom rule follows the final header row and respects vertical merges.

To implement a different policy, register `@renderer.write("Table.results", key="table.header")` and edit `ctx.native`, a python-docx Table. The selection is made on the final AST. See [the parser reference](composable-markdown.md) for table IDs.

## Diagnose a table match

```sh
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
```

Query `Table` to see the table before and after a rule sets `custom-style`. Compare `explain_post_parse` with `explain` to check whether `table-header` won and read its `reason`. The `--final` option runs AST callbacks and stops after planning Write and Layout.

Editing attributes on the original Table keeps its `ctx.local` available to Write. Returning `deepcopy(ctx.node)` copies the attributes, so the same rule can match the new table with empty local state. Check `post_parse_index` for object continuity. It is `null` for a new object.
