# 将 SVG 插图嵌入 DOCX

[English](svg-rasterize.md) · **简体中文**

在 `pre-render` 阶段将引用的本地 SVG 转成内嵌 PNG，保留 Markdown 显式设置的尺寸。原始 SVG 保持不变。

```markdown
---
build:
  pre-render: [svg-rasterize]
---

![Flow](assets/flow.svg){width=12cm}
```

在入口或工作区默认配置里启用即可覆盖全部章节。每个队列项遍历一次完整 AST，同一本地文件只转换一次。报告中的 `references`、`converted` 和 `cache_hits` 分别记录 SVG 引用数、转换文件数和重复引用数。

`check` 停在解析阶段。要验证图片读取和转换，请执行 `render` 或 `publish`。
