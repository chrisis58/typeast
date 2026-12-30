# 同页组

[English](keep-together.md) · **简体中文**

`write::keep-together` 是匹配 `Div.keep-together` 的 Write 规则。把相关段落放在一个围栏 Div 中即可，无需注册插件或添加构建队列项。

```markdown
::: keep-together

一段简短的观测结果。

与这次观测对应的说明。

:::
```

转换为 DOCX 后，规则为组内段落开启“段中不分页”，并为末段之前的段落开启“与下段同页”。如果组末是表格，最后一行的所有段落都视为末段。规则还会请求保持表格行完整。嵌套时先处理内层，最终由外层决定同页范围。内容超过一页时，实际分页由 Word 决定。

若组中有 SVG 插图，可以在 `pre-render` 运行 [`svg-rasterize`](svg-rasterize.zh-CN.md) 准备图片。分页由这条 Write 规则在每次渲染时处理，完整解析快照只需保留 Div 的结构和类名。

单独构建子章节和组合全文都会应用这条规则。插件可以用 `@renderer.write(".appendix Div.keep-together", key="pagination.keep-together")` 局部覆盖它，通过 `ctx.elements` 遍历范围内的原生段落和表格。

用 `typeast inspect pipeline manuscript/main.md --final --explain "Div.keep-together" --json` 检查最终 AST 上的 `ancestors`、候选规则和覆盖原因。`--final` 执行 AST 回调，不会写入 Word。若 Transform 用新的同页组包裹原节点，新 Div 的 `ctx.local` 从空字典开始，内部保留的原节点各自延续原有状态。
