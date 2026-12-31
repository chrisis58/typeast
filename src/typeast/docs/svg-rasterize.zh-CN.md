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

`post-parse` 结束时，解析结果保留 SVG 引用。恢复完整快照时，`pre-render` 根据当前文件重新生成 PNG。若还要让图片与说明尽量同页，可用 [`write::keep-together`](keep-together.zh-CN.md) 调整 Word 段落。

Hook 和快照使用相同的本地图片路径。相对地址以 `ctx.resource_base` 为基准，不受命令运行目录影响。在入口文件中，`file:assets/plot%20A.svg?rev=2` 指向 `assets/plot A.svg`。如果文件名包含字面上的 `%20`，请写成 `file:assets/plot%2520A.svg`。

Hook 只扫描 `blocks` 中的 `Image` 节点，跳过远程 URL、数据 URI 和 `plot.svg#detail` 等带片段的目标。`parse` 与默认管线预览都在此 Hook 之前停止。`typeast inspect pipeline manuscript/main.md --final` 会在内存中执行转换。要核对嵌入的图片，请运行 `render` 或 `publish`。

## 指定 PNG 分辨率

在 SVG 根元素的 `metadata` 下放一个 `raster` 元素。命名空间 URI 必须为 `urn:typeast:svg`，前缀可以自选。

```xml
<svg xmlns="http://www.w3.org/2000/svg" xmlns:ta="urn:typeast:svg" viewBox="0 0 800 400">
  <metadata><ta:raster width="1600" docx-width="12cm"/></metadata>
  <rect width="800" height="400" fill="steelblue"/>
</svg>
```

此例生成 1600 × 800 像素的 PNG。`width` 和 `height` 使用正整数，单独指定一项会保留原始宽高比，同时指定两项会固定两个方向的像素数。Markdown 中未指定的显示尺寸可由 `docx-width` 和 `docx-height` 补足。显示尺寸须为正数，单位可用 `cm`、`mm`、`in`、`pt` 或 `px`。只设置显示尺寸时，栅格化分辨率仍为 `intrinsic`。

命名空间不符、Typeast 的 `raster` 位置不正确或属性名无法识别时，Hook 会提示并忽略相应设置，其他有效设置仍生效。重复声明 Typeast 栅格化参数，或为已识别的尺寸属性提供非法值，会导致构建失败。

`svg-rasterize` 调用 [`ctx.warn()`](extension-points.md#callback-warnings) 时，警告码为 `ignored_raster_settings`，`stage` 为 `pre-render`，`field` 为 `metadata.raster`。用 `path` 定位 SVG，查看 `hint` 中的修复建议。同一文件被引用多次时只检查一次。运行 `typeast inspect pipeline manuscript/main.md --final --json` 即可在写入 DOCX 前看到警告。快速预览会在此 Hook 之前停止。`render --json` 和 `publish --json` 同样返回该警告，指定 `--quiet` 时也会保留。

在 `.build.json` 顶层 `warnings` 可查到同样的结构化信息。再到 `hooks.pre-render` 中找到 `svg-rasterize.report.images`。每个文件记录来源 `source` 和实际 PNG 像素宽高 `width`、`height`。`settings` 为 `metadata` 表示采用指定像素尺寸，为 `intrinsic` 表示沿用 SVG 自身尺寸。分辨率不符合预期时，可查看该图的 `warnings`。
