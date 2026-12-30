# Table header rules

**English** · [简体中文](table-header.zh-CN.md)

The `write::table-header` Write rule matches `Table[custom-style]`. It reads `header-border-bottom-pt` from the table style named by the Pandoc attribute. Without that option it leaves the table alone.

```markdown
---
docx:
  styles:
    Results:
      type: table
      table:
        header-border-bottom-pt: 0.75
---

| Run | Value |
| --- | ----: |
| A   |    42 |

: Results {#runs .results custom-style="Results"}
```

The caption attributes set the table ID, class and `custom-style` directly. The two header cells get a 0.75 pt bottom border. Use `0` to suppress it or a width from 0.25 to 12 pt. A Transform can also set `custom-style` before Write. For a multi-level header, a short line marks a parent cell above its child columns. The bottom rule follows the final header row and respects vertical merges.

To implement a different policy, register `@renderer.write("Table.results", key="table.header")` and edit `ctx.native`, a python-docx Table. The selection is made on the final AST. See [the parser reference](composable-markdown.md) for table IDs.

## Diagnose a table match

```sh
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
```

Query `Table` to see the table even if a Transform adds or removes `custom-style`. In `explain_post_parse` and `explain`, look for the `selected` flag and the `reason` for each candidate. A preview tie gives each leading candidate `reason: equal_priority` with no winner for that key. Check `warnings` in the default preview. With `--final`, a tie on the final tree appears in `diagnostics`. Run `render` to test the actual Word table header.

Editing attributes on the original Table keeps its `ctx.local` available to Write. Returning `deepcopy(ctx.node)` copies the attributes, so the same rule can match the new table with empty local state. Check `post_parse_index` for object continuity. It is `null` for a new object.
