# 表头横线

[English](table-header.md) · **简体中文**

`write::table-header` 是匹配 `Table[custom-style]` 的 Write 规则。它根据 Pandoc 属性指定的表格样式读取 `header-border-bottom-pt`。没有设置这个选项时，规则不改动表格。

```markdown
---
docx:
  styles:
    Results:
      type: table
      table:
        header-border-bottom-pt: 0.75
---

| 编号 | 数值 |
| --- | ----: |
| A   |    42 |

: 实验结果 {#runs .results custom-style="Results"}
```

题注末尾的属性直接设置表格的 ID、类名和 `custom-style`。两个表头单元格的底线宽度为 0.75 磅。线宽可设为 0.25 至 12 磅，设为 `0` 可取消底线。也可以在 Transform 中为 Table 设置 `custom-style`。

对于多级表头，父单元格下方的短横线标示列分组。底线沿最后一行表头绘制，并考虑纵向合并的单元格。

如需自定义表头，注册 `@renderer.write("Table.results", key="table.header")`，通过 `ctx.native` 修改 python-docx 的 Table。选择器匹配最终 AST。表格 ID 的语法见[解析器参考](composable-markdown.zh-CN.md)。

## 排查表格匹配

```sh
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
```

即使 Transform 增删了 `custom-style`，查询 `Table` 也能找到这张表。在 `explain_post_parse` 和 `explain` 中查看候选的 `selected` 和 `reason`。预览中若最高优先级并列，相应候选会标为 `reason: equal_priority`，这个键没有胜出者。默认预览请查看 `warnings`。加上 `--final` 后，最终 AST 上的并列冲突记入 `diagnostics`。要验证实际的 Word 表头效果，请运行 `render`。

在原 Table 上修改属性，后续 Write 还能读取该表的 `ctx.local`。返回 `deepcopy(ctx.node)` 后，新表可凭复制的属性命中同一规则，但局部状态为空。用 `post_parse_index` 检查是否保留了原对象，新对象的值为 `null`。
