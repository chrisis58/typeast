# 样式定义与页面布局

Typeast 将**全篇共享的 Word 样式与页面设置**（`docx` 配置与 `StyleSet`）和**按节生效的区域布局**（`@layout` 绑定，如内置 `page-layout`）清晰分层。

## 页面设置与文档默认值

在 `manuscript/defaults.yml` 或入口 frontmatter 的 `docx` 下统一配置纸张、页边距、默认字体、东亚网格和排版兼容性：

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

- 未指定 `reference-doc` 但设置了 `page-size` 时，Typeast 会先将纸张尺寸与页边距写入 Pandoc 空白参考文档的临时副本，确保图片与表格按真实版心计算宽度，构建后自动清理临时副本。
- 如需继承既有 Word 模板，可通过 `docx.reference-doc` 指定相对入口 Markdown 的 `.docx` 路径；Typeast 会在导出后继续应用声明的 `docx.styles`、页边距与布局。

完整属性列表见 [DOCX 配置与样式速查](/zh-CN/reference/docx-options)。

## 配置 Word 样式（`docx.styles`）

在 `docx.styles` 下按 Word 样式键覆盖内置样式或定义新样式：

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

### 指定固定字体颜色（`font-color`）

用**引号包围的六位十六进制 RGB 值**（可选 `#` 前缀）覆盖参考文档原有颜色及主题明暗设置：

```yaml
docx:
  styles:
    Heading 1:
      font-color: '000000'
```

省略 `font-color` 则保留原有样式颜色。

### 重命名自定义样式显示名

用 `display-name` 修改自定义样式在 Word 中显示的名称，而 YAML 配置与 Python 渲染器仍使用稳定的样式键；如需兼容旧名称查找，可加 `retain-name-alias: true`。

## 分节页眉与页码（`page-layout`）

在组合入口中用 `layout="page-layout"` Div 包裹不同章节区域（或在单模板 frontmatter 中设置 `layout: page-layout`），按节控制页眉和页码：

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
  styles:
    Header EN: {type: paragraph, font-latin: Times New Roman, size-pt: 10}
---

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: 技术报告
  right: {title: true}
  style: Header EN
page-numbering:
  format: decimal
  start: 1
```

[引言](chapters/intro.md){.compose}

[系统架构](chapters/architecture.md){.compose}

:::
````

- `header` 支持固定文字 `text`、Word `STYLEREF` 标题域 `heading`（1–9 级），或制表符左右对齐的 `left` / `right`；任一侧写 `{title: true}` 即读取 `ctx.exports["header-title"]`（内置 `markdown` 渲染器会自动导出）。
- `page-numbering` 支持 `format`（`decimal`、`upperRoman`、`lowerRoman`）和可选起始页码 `start`。
- 切换页眉内容或重启页码请使用同级作用域；嵌套作用域若声明了重叠的写入目标，预检会报 `layout_conflict`。

## 在模板元数据中切换页眉样式（`docx.header-style`）

任意模板都可通过 `docx.header-style` 选择已有的共享段落样式：

```yaml
renderer: markdown
docx:
  header-style: Header EN
```

组合构建中的页眉样式优先级（由低到高）：

1. **文档级 `docx.header-style`**（整篇默认值）
2. **外层布局的 `header.style`**（在作用域内覆盖文档默认值）
3. **当前部件的 `docx.header-style`**（优先级最高，且仅作用于当前部件）

核心规则：

- 样式的字体、字号和间距由 `docx.styles` 或参考 DOCX 定义；空值、非文本值、不存在的样式或非段落样式会明确报错。
- 仅切换页眉样式会完整保留原有页码格式、连续编号、继承编号和显式重启设置。
- 静态页眉切换样式时会建立分节边界，并保留原有页眉文字、域、媒体与关联关系；动态页眉按物理节读取标题。
- 单独导出时，`docx.header-style` 只修改现有页眉样式而不破坏原有内容；`docx.initial-header-style` 可用于为首页默认页眉设置样式（必要时创建空白页眉）。

## 渲染器分节与分页

Typeast 按“自顶向下分配节归属、自底向上执行渲染”的规则工作：

- `@renderer("chapter", section=True)` 创建独立逻辑节并覆盖全部后代，默认 `page_break="all"`（可选 `"before"`、`"after"`、`"all"`、`"none"`）。
- 未被显式节覆盖的叶节点各自获得连续节；无所属节的普通容器满足 `ctx.section is None`。
- 将独立节渲染器嵌入另一节内部时，可在该实例上设置 `render-disable-section=true` 取消独立节隔离及其隐含分页（显式 `page_break` 仍生效）。
- 相邻的分页请求自动合并为一个边界。

关于 `LayoutTarget`、`ctx.section.export` 和自定义 `@layout` 回调的完整契约，见 [`page-layout` 布局约定](/zh-CN/builtins/layout)。
