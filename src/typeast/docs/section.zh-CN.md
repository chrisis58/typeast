# 独立分节

[English](section.md) · **简体中文**

内置 Transform 规则 `transform::section` 只匹配 `Div.section`。用 `::: section` 包住一个章节或一组正文，即可让它独占一个 Word 节。Writer 默认在两侧连续分节。

当节首标题或容器带有书签时，Writer 将新分节符放在这些起始书签之前。目录链接和 `PAGEREF` 域可直接引用原 ID，无需在 Write 中移动书签。

```markdown
::: section

这段正文独占一节。

:::
```

标题、行内 Span 或图片上的 `section` 类名不会触发分节。共用同一 Word 节的普通章节可以使用 `.chapter`。需要设置独立节的布局时，加上 [`.page-layout`](layout.zh-CN.md)。

````markdown
前言。

::: {.section .page-layout page-break="before"}

```{.yaml .typeast-params}
header:
  text: 附录
```

附录正文。

:::

结束语。
````

附录另起一页，结束语通过连续分节恢复外层布局。相邻的分节请求共用一个边界，空范围和文档首尾不会额外分节。

## 组合章节

如果希望每章在[组合](compose.zh-CN.md)后另起一页，可在章节文件中写入以下 frontmatter。多章共用相同的页眉设置时，将 `.page-layout` 放在外层。

```yaml
---
classes: [chapter, section]
params:
  transform:
    section:
      page-break: before
---
```

入口的 `params.transform.section.page-break` 设置默认换页方式。Div 的 `page-break` 属性可覆盖入口默认值。如果同一个 Div 还设置了 `params.transform.section.page-break`，则以此专用参数为准。

如果需要内嵌章节，保留内容类 `chapter`，移除 `section` 及其参数。同一文件需要以两种方式使用时，可以只在组合位置的外层 Div 上写 `.section`。章节自身与包裹它的 Div 只标记一处。

| `page-break` | 范围开始处 | 范围结束处 |
| --- | --- | --- |
| `none`（默认） | 连续分节 | 连续分节 |
| `before` | 另起一页 | 连续分节 |
| `after` | 连续分节 | 另起一页 |
| `all` | 另起一页 | 另起一页 |

Div 与文档根之间只允许有其他 Div。在 frontmatter 中声明 `classes: [section]` 时，规则匹配包裹入口正文或组合子文稿的 Div。列表项、表格单元格和脚注内不能分节。相邻范围可以共用边界。独立节内可以有普通内容和布局规则，嵌套其他分节标记会触发 `section_overlap`。

## 自定义 Transform

可以通过公开接口为指定的选择器分节。在插件中调用 `engine.register(chapter)` 注册下列函数。使用这条规则的章节应省略 `.section`，避免重复标记同一节点。

Typeast 随包提供 `py.typed`。标注 `ctx: TransformContext` 后，编辑器可以根据 `Literal` 提示 `when` 的 `"enter"`、`"leave"` 和 `page_break` 的 `"none"`、`"before"`、`"after"`、`"all"`。调用时仍传普通字符串，Markdown 属性仍写作 `page-break`。Python 会照常执行运行时校验。

```python
from typeast import TransformContext, renderer

@renderer.transform("Div.chapter")
def chapter(ctx: TransformContext) -> None:
    ctx.section.mark(exclusive=True, page_break="before")
    ctx.section.export("header-title", ctx.meta.get("title", ctx.path.stem))
```

自定义 Transform 可以在 `:root` 或文档级 Div 上调用一次 `ctx.section.mark()`，默认参数为 `exclusive=False` 和 `page_break="none"`。自定义标记仅在双方都允许嵌套时才可包含彼此。内置规则固定使用 `exclusive=True`。与 `ctx.local` 和节导出数据一样，标记跟随移动后的原对象。删除或替换对象会丢弃原标记，副本从未标记状态开始。请在 Transform 回调内提交标记，进入 `defer` 后不能再提交。

Transform 或通过 `ctx.defer(callback)` 登记的回调失败时，Typeast 自动在诊断的 `origin` 中记录规则匹配，`path` 默认指向匹配节点的源文件。延迟回调失败时 `stage="defer"`。如果一个回调汇总多章标签，收集时将每个标签与 `ctx.path` 一起保存，报错时用 `raise DiagnosticError("duplicate_label", "标签重复", path=path, field="label")` 指出具体文件。`origin.identifier` 记录完整的 Renderer 标识。对于这条内置规则，`inspect pipeline --final --json` 的 `sections[].transform` 为 `transform::section`。

## 检查结果

```sh
typeast inspect renderer transform::section --builtins --lang zh-CN
typeast inspect pipeline manuscript/main.md --final --explain Div.section --json
```

核对分节标记时使用 `--final`。`typeast parse` 和默认预览都在 Transform 前停止。检查成功时，`coverage.executed` 包含 `transform` 和 `defer`，`sections` 列出保留的分节标记，`layouts` 列出布局计划。失败时请逐项查看 `diagnostics`。遇到 `section_overlap`，应解除互斥标记的嵌套。遇到 `partial_section`，可将 Layout 或局部节设置的范围边缘移到已有节边界，或者标记合适的 Div。原始内容中的原生分节要等 Writer 写出 DOCX 时才能确认。
