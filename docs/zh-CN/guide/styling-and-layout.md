# 样式定义与页面布局

先确定改动要影响哪些内容。全篇共用的样式放在 `docx.styles` 或参考 DOCX 中。个别段落和表格的格式交给 [Write 规则](../extending/extension-points#native-formatting)，各节的页眉和页码用 `page-layout` 设置。

## 页面设置与文档默认值

在 `manuscript/defaults.yml` 或入口 frontmatter 的 `docx` 下配置纸张、页边距、默认字体、东亚网格与排版兼容性：

```yaml
docx:
  page-size: A4
  margin-cm: 3
  header-distance-cm: 2.2
  footer-distance-cm: 2.2
  compress-images: false
  defaults:
    reset: true
    font-east-asian: 宋体
    font-latin: Times New Roman
    language: en-US
    language-east-asian: zh-CN
  grid:
    type: lines
    line-pitch-pt: 15.6
  typography:
    punctuation-compression: true
    balance-fullwidth-halfwidth: true
    compatibility-mode: 15
```

- 需要精确指定版心时，同时设置 `page-size` 和 `margin-cm`。只写一项时，Writer 会在 Pandoc 缩放图片前[补齐页面尺寸](/zh-CN/reference/docx-options#paper-margins)。
- 设置 `docx.reference-doc`（相对于入口目录）可基于已有 `.docx` 模板构建，已声明的 `docx.styles`、页边距与布局仍会继续生效。

[DOCX 配置与样式速查](/zh-CN/reference/docx-options)列出了 YAML 支持的选项。其他 Word 属性可以用 Write 规则直接设置。局部调整用 `run.font` 或 `paragraph.paragraph_format`。修改 `paragraph.style.font` 会改变共用样式的定义，可能影响其他章节的段落。

## 配置 Word 样式（`docx.styles`）

按样式键覆盖内置 Word 样式（`Normal`、`Heading 1`、`Header`）或创建自定义样式（声明 `type: paragraph | character | table`）：

```yaml
docx:
  styles:
    Normal:
      font-latin: Times New Roman
      font-east-asian: 宋体
      size-pt: 12
      line-spacing-pt: 20
      widow-control: false
      kerning-pt: 1
    Heading 1:
      bold: true
      size-pt: 16
      font-color: '000000'
      space-before-lines: 0.5
      space-after-lines: 0.5
      keep-with-next: true
    Header:
      type: paragraph
      built-in: true
      snap-to-grid: false
      border-bottom-pt: 0.5
      border-bottom-space-pt: 1
```

- 使用带引号的 6 位十六进制 RGB 值（如 `font-color: '000000'`）覆盖主题色，省略则继承原色。
- 使用 `display-name` 修改自定义样式在 Word 中的显示名，同时保持 YAML 与 Python 键不变（加 `retain-name-alias: true` 保留旧名别名）。

## 分节页眉与页码（`page-layout`）

用 [`.section`](/zh-CN/builtins/section) 标记独立节并搭配 `.page-layout`（若内部各章已有分节标记，外层只保留 `.page-layout`；入口写 `classes: [page-layout]` 可覆盖整篇正文）：

````markdown
::: {.section .page-layout}

```{.yaml .typeast-params}
header:
  left: 技术报告
  right: {title: true}
  style: Header
page-numbering:
  format: decimal
  start: 1
```

[引言](chapters/intro.md){.compose}

[系统架构](chapters/architecture.md){.compose}

:::
````

- **`header`**：可单设 `style`，或搭配一种内容模式——固定 `text`、Word STYLEREF 标题级别 `heading`（1–9），或左右对齐的 `left` / `right`（按[版心宽度](/zh-CN/builtins/layout#paper-defaults)定位）。`{title: true}` 优先读取当前节导出的 `header-title`，缺省时回退文档标题（见[页眉标题](/zh-CN/builtins/running-title)）。
- **`page-numbering`**：支持 `format`（`decimal`、`upperRoman`、`lowerRoman`）与可选起始页码 `start`。
- 切换页眉或重启页码请使用同级分节。嵌套布局写入同一目标报 `layout_conflict`，只覆盖部分节报 `partial_section`。

## 按章切换页眉样式（`docx.header-style`）

先在 `docx.styles` 或参考文档中定义段落样式（如 `Header EN`）：

```yaml
Header EN:
  type: paragraph
  font-latin: Times New Roman
  size-pt: 10
  alignment: right
```

再在子章节 frontmatter 中标记分节并指定样式（外层 Div 去掉 `.section`、保留 `.page-layout`）：

```yaml
classes: [section]
docx:
  header-style: Header EN
```

优先级：文档级 `docx.header-style` < 外层布局 `header.style` < 当前章节 `docx.header-style`。单文档首页默认页眉可使用 `docx.initial-header-style`。

## 复用已有的版式

例如，每期简报的页眉文字不同，但纸张、页边距和页码格式相同。把共用的设置保存在 [YAML 预设](./workspace-and-config#package-presets)里，在每期的 [`.page-layout`](/zh-CN/builtins/layout) 中填写当期页眉。

要把样式和自定义排版规则打包给其他工作区使用，参见[样式集](../extending/lifecycle-and-hooks#style-sets)和[渲染器](../extending/renderer)。
