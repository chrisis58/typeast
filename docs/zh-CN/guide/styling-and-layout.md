# 样式定义与页面布局

Typeast 将**全篇共享的 Word 样式**（YAML 中的 `docx` 配置）与**按节生效的区域布局**（用 `page-layout` 控制页眉和页码）清晰分离。改一处样式定义，整篇文档保持统一。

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

- **无需提前准备 Word 模板**：仅配置 `page-size` 和页边距即可按真实版心自动计算图宽与表宽。
- **兼容既有 Word 模板**：通过 `docx.reference-doc`（相对入口 Markdown）引入机构 `.docx` 模板，Typeast 会在导出后继续叠加声明的 `docx.styles`、页边距与布局。

完整属性（含三线表样式、脚注图片与图片显示警告）见 [DOCX 配置与样式速查](/zh-CN/reference/docx-options)。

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

- **固定字体颜色（`font-color`）**：使用**带引号的 6 位十六进制 RGB**（如 `'000000'`）覆盖参考文档颜色及主题明暗；省略则继承原色。
- **自定义显示名（`display-name`）**：修改样式在 Word 中的显示名，同时保持 YAML 与插件中键名稳定（如需兼容旧名可加 `retain-name-alias: true`）。

## 分节页眉与页码（`page-layout`）

在组合入口中用 `::: {layout="page-layout"}` 包裹不同章节区域（或在单文件 frontmatter 中写 `layout: page-layout`），轻松实现摘要罗马页码、正文阿拉伯数字从 1 开始及动态章节页眉：

````markdown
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

- **`header`** 支持固定文本 `text`、Word `STYLEREF` 标题域 `heading`（1–9 级），以及左右制表对齐的 `left` / `right`（其中 `{title: true}` 自动读取当前章标题）。
- **`page-numbering`** 支持 `format`（`decimal`、`upperRoman`、`lowerRoman`）与可选起始页码 `start`。
- 切换页眉内容或重启页码请使用**同级**布局 Div；嵌套布局若写入同一目标，预检会立即报 `layout_conflict`。

## 按章切换页眉样式（`docx.header-style`）

任意章节都可以单独切换页眉段落样式（例如英文摘要切为英文页眉字体），且完整保留原有页码格式与连续编号：

```yaml
docx:
  header-style: Header EN
```

优先级由低到高为：文档级 `docx.header-style` < 外层布局 `header.style` < 当前章节 `docx.header-style`。样式本身在 `docx.styles` 或参考文档中定义；单文档可使用 `docx.initial-header-style` 设置首页默认页眉样式。

## 进阶：自定义分节布局与插件样式集

需要自定义 Word 侧栏、复杂页眉或可分发样式包时，可在插件中定义 `StyleSet`、声明独立逻辑节的 `@renderer(..., section=True)` 与自定义 `@layout`。详见[生命周期 Hook、样式集与打包](/zh-CN/extending/lifecycle-and-hooks)及 [`page-layout` 布局约定](/zh-CN/builtins/layout)。
