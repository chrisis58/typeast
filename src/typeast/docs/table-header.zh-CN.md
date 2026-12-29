# 表头横线

[English](table-header.md) · **简体中文**

`write::table-header` 是匹配 `Table[custom-style]` 的 Write 规则。它根据 Pandoc 属性指定的表格样式读取 `header-border-bottom-pt`。没有设置这个选项时，规则不改动表格。

```yaml
docx:
  styles:
    Results:
      type: table
      table:
        header-border-bottom-pt: 0.75
```

给 Table 设置 `custom-style="Results"`，例如在匹配 `Table.results` 的 Transform 规则内添加属性。对于多级表头，父单元格下方的短横线标示列分组。底线沿最后一行表头绘制，并考虑纵向合并的单元格。

如需自定义表头，注册 `@renderer.write("Table.results", key="table.header")`，通过 `ctx.native` 修改 python-docx 的 Table。选择器匹配最终 AST。表格 ID 的语法见[解析器参考](composable-markdown.zh-CN.md)。

## 排查表格匹配

```sh
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
```

选择 `Table` 可以看到规则加上 `custom-style` 前后的同一张表。对照 `explain_post_parse` 和 `explain`，查看 `table-header` 是否入选以及 `reason`。`--final` 会执行 AST 回调，止于 Write 和 Layout 规划。

在原 Table 上修改属性，后续 Write 还能读取该表的 `ctx.local`。返回 `deepcopy(ctx.node)` 后，新表可凭复制的属性命中同一规则，但局部状态为空。用 `post_parse_index` 检查是否保留了原对象，新对象的值为 `null`。
