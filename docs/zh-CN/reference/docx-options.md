# DOCX 配置与样式速查

整篇文档的 Word 排版设置在 `manuscript/defaults.yml`、YAML `include` 或入口 frontmatter 的顶层 `docx` 下维护。

## 文档级 `docx` 字段

| 字段 | 类型 / 取值 | 说明 |
| --- | --- | --- |
| `reference-doc` | `.docx` 文件路径 | 相对路径以入口 Markdown 所在目录为准，即使路径写在 YAML 预设中也一样。Typeast 会在参考文档的基础上应用已配置的样式和布局。 |
| `page-size` | `A4`、`A3`、`Letter` | 在 Pandoc 自动适配版心之前覆盖参考文档的纸张尺寸。 |
| `margin-cm` | 正数或四边映射 | 统一页边距，或[设置装订侧](#paper-margins)。 |
| `header-distance-cm` | 非负数 | 页眉距纸张顶边距离（厘米） |
| `footer-distance-cm` | 非负数 | 页脚距纸张底边距离（厘米） |
| `compress-images` | 布尔值 | 设为 `false` 请求 Word 保存时关闭自动图片压缩 |
| `initial-header-style` | 样式键字符串 | 为首个默认页眉应用已有段落样式（必要时创建空白页眉） |
| `header-style` | 样式键字符串 | 为页眉选择段落样式（部件 > 布局 `header.style` > 文档默认） |
| `page-numbering` | `{format, start}` | 文档或部件页码设置（`upperRoman`、`lowerRoman`、`decimal`，可选正整数 `start`） |
| `page-number-position` | `{relative-to: bottom-margin, offset-pt: N}` | 以原生 Word 页脚框架（`w:framePr`）将 `PAGE` 域锚定在下边距相对位置（正数向下、负数向上），保留在页脚正文内 |
| `defaults` | 映射 | 写入 `w:docDefaults`：`reset`、`font-east-asian`、`font-latin`、`language`、`language-east-asian` |
| `grid` | 映射 | 东亚文档网格：`type`（`default`、`lines`、`linesAndChars`、`snapToChars`）、`line-pitch-pt` |
| `typography` | 映射 | `punctuation-compression`（标点压缩，布尔值）、`balance-fullwidth-halfwidth`（全半角间距平衡，布尔值）、`compatibility-mode`（`11`/`12`/`14`/`15`） |
| `styles` | 按 Word 样式键映射 | 覆盖或新建段落、字符与表格样式 |

`parse` 会检查顶层键、映射结构和简单取值。页眉和页码字段由内置规则 `layout::page-defaults` 提供。`render` 和 `publish` 会核对最终匹配的 Layout、打开参考文档并解析样式。新增样式或更换模板后，请实际渲染验证。

- `defaults.reset: true` 先清空参考文档的 `w:docDefaults`，再写入指定的后备字体和语言，保留 `Normal` 样式。
- 配置了 `grid` 时，`type` 默认为 `lines`。`line-pitch-pt` 须为正数，换算后四舍五入至少为 1 缇（1/20 磅）。
- `page-number-position` 必须指定 `relative-to: bottom-margin`。`offset-pt` 可省略，默认为 `0`，须为有限数值。请按[下文](#paper-margins)设置纸张、页边距或参考文档。

## 纸张与装订边 {#paper-margins}

双面印刷可以分别指定上、下、内、外四边的页边距，单位为厘米。较宽的内边距会随奇偶页交替换边。Word 对整篇文档启用镜像页边距，奇偶页眉可以独立设置。

```yaml
docx:
  page-size: A4
  margin-cm: {top: 2, bottom: 2.5, inside: 3, outside: 1.5}
```

如果左右边距固定，使用 `{top: 2, bottom: 2.5, left: 3, right: 1.5}`，这会关闭镜像。映射必须按同一套命名填全四个正数。只写一个数值（如 `2`）仍会统一设置四边。如果不同 profile 分别使用镜像和固定边距，请把完整的四边配置分别写在各自的 profile 中。仅在一处覆盖几个字段会与继承的配置递归合并。

Writer 在 **Pandoc 放置图片前**确定版心。命中 Layout 规则或指定 `page-size`、`margin-cm`、`reference-doc` 中的任一项时，Writer 就会先取显式配置，缺项沿用参考 DOCX 首节的设置，再用[页面默认值](/zh-CN/builtins/layout#paper-defaults)补齐其余尺寸。未提供参考文档时，单独设置一项的效果如下。

| 唯一配置 | 纸张 | 左右页边距 | 版心宽度 |
| --- | --- | --- | --- |
| `margin-cm: 5` | Letter | 各 5 厘米 | 11.59 厘米 |
| `page-size: A4` | A4 | 各 3.175 厘米 | 14.65 厘米 |

默认值只用于缺失的尺寸。参考 DOCX 中值为零的页边距仍保留为零。横向页面请在模板中写明宽和高。Word 会分别补齐缺失的宽或高，仅标记横向并不会交换默认宽高。即使入口没有配置页面，Layout 仍可用 `ctx.document.add_table()` 新增表格。三项都未设置且没有命中 Layout 规则时，沿用 Pandoc 的默认行为。

Word 的装订线会在页边距之外预留空间。例如 A4 纸左右边距各 2 厘米，侧面装订线宽 2 厘米，版心宽度为 **15 厘米**。镜像页边距只交换内外侧，宽度不变。改为顶部装订时，装订线占用高度，版心宽度为 **17 厘米**。Pandoc 会按该宽度缩放宽图，内置页眉制表位和页码框也按所在节的同一规则定位。

Typeast 保留原参考文档和成品中的 Word 装订线设置。如果合并后的版心宽度或高度不大于零，Writer 会在转换 DOCX 前返回 `invalid_docx_option`。显式设置了页边距时，先检查 `docx.margin-cm`。否则请对照所选纸张检查 `docx.reference-doc`。在 Layout 中事后修改页边距不会让 Pandoc 重新缩放图片。

## 本地文件名 {#local-files}

在 `docx.reference-doc` 和顶层字段 `bibliography`、`csl`、`citation-abbreviations` 中，普通路径按磁盘上的实际文件名填写。`bibliography` 列表的每一项也遵循这个规则。使用 `file:` URI 时，Typeast 会将百分号编码解码一次。

| `bibliography` 的值 | 入口 Markdown 文件所在目录下实际读取的文件 |
| --- | --- |
| `"data%20set.bib"` | `data%20set.bib` |
| `"file:data%20set.bib"` | `data set.bib` |
| `"file:data%2520set.bib"` | `data%20set.bib` |

DOCX Writer 以入口文件所在目录为基准，解析 AST 中的相对图片路径和上述元数据路径。Pandoc 在独立的临时目录中运行。恢复快照时，即使原稿目录不存在，也可以读取迁移后的资源。普通超链接仍相对于输出位置处理。若找不到显式指定的参考文档，Writer 会报告 `invalid_resource`，并标明入口文件和 `docx.reference-doc` 字段。

快照采集指纹和 DOCX Writer 渲染时读取同一个文件。Typeast 只在把文件名传给 Pandoc 时转义字面上的百分号。`parse -o` 和快照的 `pandoc` 对象中保留元数据的原始写法。

### Word 自定义属性中的文献路径 {#citation-properties}

Pandoc 需要用解析后的路径读取本地文献资源，也可能把这个路径写入 Word 自定义属性。DOCX Writer 在执行 Write、Layout 和 `post-render` 前检查 `docProps/custom.xml` 中的 `bibliography`、`csl` 和 `citation-abbreviations`。只有属性名和属性值都与传给 Pandoc 的文件信息一致时，Writer 才会处理该属性。

- 相对路径和相对 `file:` URI 保留最终 AST 中的原始写法。从 Git 历史版本构建或在新工作区恢复快照时，`../refs/paper.bib` 仍保留相对写法，不会带上临时目录或宿主目录。
- 显式指定本机绝对路径或绝对 `file:` URI 时，Pandoc 仍会读取文件，Writer 在 DOCX 中省略对应属性。
- `bibliography` 列表中的文件全部交给 Pandoc 读取。如果 Pandoc 为列表生成空属性，Writer 会保留空值。其他自定义属性保持原值。

Pandoc 可能为 `build` 等顶层映射生成空文本属性。Writer 只清理这类占位属性，保留作者填写的标量值，包括显式空字符串。Pandoc 和插件仍可读取原始映射。

这项处理在生成 DOCX 时生效。已有文档需要从源稿重新构建。分享 AST 或快照前，请检查其中由你显式指定的绝对路径。

## 内嵌图片的描述

核心 DOCX Writer 在 `wp:docPr` 中保留作者的替代文字和标题。例如，`![网络结构图](figures/network.png)` 的替代文字仍是“网络结构图”。Pandoc 有时还会将图片来源复制到 `pic:cNvPr/@descr`。当该值与最终 AST 中的图片目标完全一致时，Typeast 会在应用版式和执行 `post-render` 前移除这个冗余属性。这项处理默认生效，覆盖本地路径、Git 快照临时路径和 SVG 栅格化产生的数据 URI。

这一步保留题注、其他描述、图片关联关系和内嵌图片的原始字节。图片内部的 EXIF、PNG 文本等元数据也会保留。对外分发文档前，请单独检查源图片。

## 图片显示警告 {#picture-warnings}

DOCX Writer 默认检查文档实际引用的内嵌图片。正文和脚注多次使用同一份媒体时只检查一次，无需注册 Hook 或增加配置。

- 空文件、无法解码的位图或 XML 有误的 SVG 可能产生 `invalid_image` 警告。例如，普通文本改名为 `photo.png` 后，在 Word 中可能显示为错误框。Typeast 会保留原始字节并允许发布。
- 对 PNG、JPEG、GIF、BMP、TIFF 和 WebP，解码器根据实际字节识别格式。可读取的 JPEG 即使命名为 `photo.png` 也能通过。SVG 检查 XML 结构和根元素。EMF、WMF 等其他格式只检查文件是否为空。
- 检查过程保留内嵌图片的字节和元数据。解码器认为不完整的图片，Word 有时仍能显示。请由作者在 Word 或导出的 PDF 中复核。

CLI 将警告写入 stderr。`--quiet` 隐藏终端提示，[构建报告](./build-report)仍保留警告。Pandoc 无法读取缺失的源文件、包内关系无效或扩展执行失败时，构建仍可能中止。

## 脚注中的图片 {#footnote-pictures}

行内脚注和引用式脚注都可以直接使用 Markdown 图片语法，无需注册 Hook 或增加配置。

```markdown
参见标定说明。[^setup]

[^setup]: 图中标出了标定点。![标定点位置](figures/marks.png)
```

Word 通过脚注部件自己的关系表查找内嵌图片。如果 Pandoc 只在主文档关系表中登记了图片，核心 Writer 会在应用版式和执行 `post-render` 前补齐脚注关系。重复引用会复用 DOCX 内已有的图片文件。脚注中已有的有效图片关系和超链接保持不变。

如果无法唯一确定安全的内部图片，Typeast 会以 [`invalid_docx`](../extending/word-and-postprocess#docx-integrity) 中止构建。这项检查在写出 DOCX 时执行，请使用 `render` 或 `publish` 验证结果。

## Word 原生图表 {#chart-relationships}

Write 规则和 DOCX Hook 可以通过原生文档包插入可编辑图表。图表所在的部件应通过内部关系指向图表。若图表声明了 `externalData`，数据关系应写在图表部件上。例如 `word/charts/chart1.xml` 中的目标 `../embeddings/Series.xlsx` 指向 `word/embeddings/Series.xlsx`。

执行 `render` 或 `publish` 时，Typeast 会检查正文、页眉、页脚、脚注、尾注和批注里的图表引用。图表、内嵌目标或内容类型声明缺失，图表 XML 损坏、关联不唯一时会返回 [`invalid_docx`](../extending/word-and-postprocess#docx-integrity)。从 `field` 定位受影响的部件。允许仅使用缓存值的图表。引擎不会访问外部工作簿链接。数据正确性和表格刷新效果需单独验收。

## 样式定义（`docx.styles.<key>`）

按 Word 样式名配置已有样式（如 `Normal`、`Body Text`、`Heading 1`、`Header`）；新建参考文档中不存在的样式时必须显式声明 `type: paragraph`、`type: character` 或 `type: table`。

### 元数据与继承

| 字段 | 取值 | 说明 |
| --- | --- | --- |
| `type` | `paragraph`、`character`、`table` | 新建样式时必填。为已有样式指定类型时，必须与原类型一致。 |
| `built-in` | 布尔值 | `true` 标记为 Word 内置样式，`false` 标记为自定义样式。省略时保留原有设置。 |
| `inherit` | 布尔值 | `false` 清除父样式继承。新建的段落样式默认继承 `Normal`。 |
| `display-name` | 字符串 | 重命名自定义样式在 Word 中的显示名，同时保持 YAML 与 Python 中的稳定样式键 |
| `retain-name-alias` | 布尔值 | 设为 `true` 后，重命名时会把旧名称加入 Word 样式的别名列表。 |

若只设置了 `display-name`，而文档中不存在对应样式，Typeast 会跳过该项。这样，共享预设就能为可选插件的样式指定显示名。字符样式不能设置段落属性，只有表格样式可以使用 `table` 配置。

`display-name` 不能为空，首尾不能留空白，名称中不能包含逗号、双引号、反斜杠、制表符或换行符。新名称不能与其他样式名或别名重复，比较时忽略大小写。Word 会本地化内置样式名，因此 Typeast 只允许重命名自定义样式。

合并 `docx.styles` 时，后层设置的 `font` 会清除前层的 `font-latin` 与 `font-east-asian`，同层显式设置的分项字体仍生效。行距、段间距和缩进切换单位时，新单位会替换旧单位。首行缩进和悬挂缩进也会相互替换。同一层只选一种写法。

### 字体与文字属性

| 字段 | 取值 | 说明 |
| --- | --- | --- |
| `font` | 字符串 | 同时设置西文与东亚字体 |
| `font-latin`、`font-east-asian` | 字符串 | 单独覆盖西文或东亚字体 |
| `size-pt` | 正数 | 同时设置常规文字（`w:sz`）和复杂文字（`w:szCs`）的字号，单位为磅。省略时沿用样式原有的字号。 |
| `bold` | 布尔值 | 是否加粗 |
| `small-caps` | 布尔值 | 将小写字母显示为小型大写字母，保留原文大小写 |
| `letter-spacing-pt` | 有符号数 | 以磅为单位加宽或收紧固定字距，精确到 1/20 磅，设为 0 可复位 |
| `font-color` | 带引号的 6 位十六进制 RGB（可选 `#`） | 固定字体颜色，覆盖参考文档颜色与主题明暗（如 `'000000'`） |
| `kerning-pt` | 非负数 | 开启字距调整的最小字号（磅） |

### 段落属性

字符样式不能设置段落布局。

| 字段 | 取值 | 说明 |
| --- | --- | --- |
| `alignment` | `left`、`center`、`right`、`justify` | 段落水平对齐 |
| `tab-stops` | 列表 | [制表位置、对齐方式和引导符](#tab-stops) |
| `line-spacing` / `line-spacing-pt` | 正数 | 倍数行距或固定磅值行距（二选一） |
| `space-before-pt` / `space-before-lines` | 非负数 | 段前间距（磅或行，单侧二选一） |
| `space-after-pt` / `space-after-lines` | 非负数 | 段后间距（磅或行，单侧二选一） |
| `first-line-chars` | 非负数 | 首行缩进字符数（`0` 取消；已知字号时自动写入磅值回退） |
| `left-indent-pt` / `left-indent-chars` | 非负数 | 左缩进（磅或字符） |
| `hanging-indent-pt` / `hanging-indent-chars` | 非负数 | 悬挂缩进（与首行缩进互斥） |
| `outline-level` | `1`–`9` 或 `body` | 大纲级别，使自定义标题样式可进入 Word 自动目录 |
| `numbering` | `false` | 清除继承的编号/项目符号，避免 Pandoc 重建编号后出现失效引用 |
| `page-break-before` | 布尔值 | 段前分页 |
| `keep-with-next` | 布尔值 | 与下段同页 |
| `keep-together` | 布尔值 | 段中不分页 |
| `widow-control` | 布尔值 | 孤行控制 |
| `snap-to-grid` | 布尔值 | 对齐到文档网格 |
| `border-bottom-pt` | 非负数 | 下边框宽度（磅，`0` 表示移除） |
| `border-bottom-space-pt` | `0`–`31` 整数 | 文字与下边框间距（与 `border-bottom-pt` 配合使用） |

### 字距与制表位 {#tab-stops}

```yaml
docx:
  styles:
    Issue Label:
      type: character
      small-caps: true
      letter-spacing-pt: 1.5
    Amount:
      type: paragraph
      tab-stops:
        - {position-pt: 34, alignment: decimal}
    Index Line:
      type: paragraph
      tab-stops:
        - {position-pt: 420, alignment: right, leader: dots}
```

索引段落中，在名称和页码之间写入一个实际的制表符。Word 表格中，只有数字的单元格可以直接按小数点制表位对齐。额外插入前导制表符可能使金额折行。

每个制表位都需要非负的 `position-pt`。Word 按 1/20 磅存储位置，舍入后不得重复。`alignment` 可选 `left`（默认）、`center`、`right`、`decimal`、`bar` 或 `clear`。`leader` 可选 `none`（默认）、`dots`、`dashes`、`lines`、`heavy` 或 `middle-dot`。显式列表替换该样式直接设置的制表位，写 `[]` 可移除这些设置。如需取消继承的某个制表位，在对应位置使用 `clear`。字符样式不支持制表位。

### 表格样式（`type: table`）

在 `table` 下声明原生 Word 表格样式：

```yaml
docx:
  styles:
    Three Line Table:
      type: table
      table:
        alignment: center
        vertical-alignment: center
        cell-padding-pt: 4
        body-row-min-height-cm: 0.6
        header-border-bottom-pt: 0.75
        allow-row-split: false
        borders:
          top: 1.5
          bottom: 1.5
          left: 0
          right: 0
          insideH: 0
          insideV: 0
```

- 在 Pandoc Table 上通过 `custom-style` 引用表格样式。
- `alignment` 可选 `left`、`center` 或 `right`，`vertical-alignment` 可选 `top`、`center` 或 `bottom`。`cell-padding-pt` 为非负数，`body-row-min-height-cm` 为正数，最小行高只作用于数据行。
- 表格边框宽度（含 `header-border-bottom-pt`）只能为 `0` 或 `0.25` 到 `12` 磅之间的值，含两端。
- `borders` 支持 `top`、`bottom`、`left`、`right`、`insideH`、`insideV`（磅，`0` 表示无边框）。
- [`write::table-header` 规则](../builtins/table-header) 按 `header-border-bottom-pt` 将表头底线画在最后一行重复表头下方；多行表头中子列拆分位置会自动补齐同宽分组线，并跳过纵向合并延续单元格。
- `allow-row-split: false` 禁止单行跨页断行。

在 Write 开始前，Writer 按 Word 表格样式的 `style_id` 记录 `body-row-min-height-cm`。Write 和 Layout 完成后，Writer 按每张表最终使用的样式 ID 补齐数据行的最小行高，新增行也适用。样式改名后仍保留原来的最小行高。其他 ID 的样式即使复用了旧名称，也不会继承这个值。Writer 跳过已不存在的样式 ID。

重复表头、显式行高和显式自动行高 `WD_ROW_HEIGHT_RULE.AUTO` 保持原样。插件将 `row.height` 设回 `None` 后，若未指定自动行高，该行会重新采用样式默认值。若此前指定了自动行高，可将 `row.height_rule` 也设回 `None`。

::: tip 原始 OpenXML 样式名解析
在原始 OpenXML 块的 `w:pStyle` 或 `w:rStyle` 中可以直接写样式名；写出后 Typeast 会将尚不是有效 ID 的名称自动解析为参考文档中的真实样式 ID。
:::
