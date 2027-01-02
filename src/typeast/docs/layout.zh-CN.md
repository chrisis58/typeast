# Layout 区域排版

[English](layout.md) · **简体中文**

`layout::page-layout` 规则匹配 `.page-layout`。在前置元数据里添加类名即可应用于整个文件。通过[组合链接](compose.zh-CN.md)插入这个文件时，选择器仍然匹配。

```markdown
---
classes: [page-layout]
header:
  text: Example
page-numbering:
  format: upperRoman
  start: 1
---
```

规则通过 `ctx.meta` 读取普通字段，用 `ctx.meta.param(key, default)` 读取专用参数。例如 `params.layout.page-layout.header` 提供默认值，Div 参数块里的局部 `header` 可以覆盖它。需要后代继承的值使用 `ctx.meta.inject(key, default=...)`。

以下示例将封面后的两章合为一个[独立节](section.zh-CN.md)，章内无需标记分节。若要每章独立分节，把 `.section` 移到各章，外层只保留 `.page-layout`。

````markdown
---
docx:
  page-size: A4
  margin-cm: {top: 2, bottom: 2.5, inside: 3, outside: 1.5}
---

[Cover](cover.md){.compose}

::: {.section .page-layout page-break="before"}

```{.yaml .typeast-params}
header:
  left: Example
  right: {title: true}
page-numbering:
  format: decimal
  start: 1
```

[First](one.md){.compose}

[Next](two.md){.compose}

:::
````

把 `LoadedSource` 传给 `engine.validate_parameters(source)`，无需解析正文即可检查页面设置。`typeast parse manuscript/main.md --json` 在 `post-parse` 后校验入口及组合来源的参数，可以发现 `docx.page-numbering.start` 小于 1 等错误。用 `typeast inspect pipeline manuscript/main.md` 预览 Layout 匹配，加 `--final` 可考虑 Transform 和延迟回调的改动。实际分节范围和样式是否可用由 Writer 检查。

如果参数检查由文档级 Layout 提供，先注册规则，再调用 `engine.register_parameter_check(check_options, root_layout=my_layout)`。只有在 `:root` 上胜出的规则才会执行关联检查。通过 `page.defaults` 这个键替换内置规则时，内置页面参数检查也会随之停用。

Transform、Write 或 Layout 回调调用 `ctx.warn()` 或失败时，Typeast 自动在诊断的 `origin` 中记录命中的规则与节点。对于 `defer`，记录的是登记回调的那次匹配。若 Layout 检查的数据来自另一章，插件可在收集时随值保存 `ctx.path`，报错时用 `raise DiagnosticError("invalid_label", "缺少标签", path=path, field="label")` 定位数据，同时保留 Layout 的匹配信息。

## 内置 page-layout

只写 `header.style` 可调整已有页眉的样式。要写入内容，请从以下三种模式中选一种，样式可选。`text` 指定固定文字，`heading` 使用 1–9 级 Word STYLEREF 域，`left` 和 `right` 用制表位对齐左右内容。制表位按[版心宽度](#paper-defaults)定位。任一侧可以写 `{title: true}`，规则先读取 `ctx.exports["header-title"]`，再回退到[文档标题](running-title.zh-CN.md)。

`page-numbering` 的 `format` 可取 `decimal`、`upperRoman` 或 `lowerRoman`。可选的正整数 `start` 在首次进入作用域时生效，后续物理节连续编号。`layout::page-defaults` 规则匹配 `:root` 并读取 `docx` 下的文档默认值。被组合文稿可用局部 `docx.header-style` 和 `docx.page-numbering` 覆盖对应设置。

同一份组合稿可以覆盖多个已标记的节。其 `docx.page-numbering.start` 在每次引用时只生效一次。某章单独指定页码起始值后，后续章节从该章继续编号。再次引用整组章节时，重新应用整组的起始值。

### 纸张与页边距默认值 {#paper-defaults}

命中 Layout 规则或指定 `docx.page-size`、`docx.margin-cm`、`docx.reference-doc` 中的任一项时，Writer 会在 Pandoc 缩放图片前确定页面尺寸。显式配置优先，缺项取自参考 DOCX 的首节。仍缺失的尺寸按 Letter 纸张（21.59 × 27.94 厘米）、左右各 3.175 厘米、上下各 2.54 厘米逐项补齐。使用横向模板时，请写明纸张的宽和高。

未配置页面的 Layout 也可以用 `ctx.document.add_table()` 新增表格。三项都未设置且没有命中 Layout 规则时，沿用 Pandoc 的默认行为。

页眉右制表位和相对 `bottom-margin` 定位的页码框使用所在节的版心宽度。侧面装订线只扣除一次，镜像页边距也遵循这一规则。顶部装订线占用版心高度。若版心宽度或高度不足，请查看 `invalid_docx_option` 诊断。

## 写入范围与冲突

从 `typeast` 导入 `LayoutTarget` 声明标准写入范围。只改页眉样式时用 `writes=LayoutTarget.HEADER_STYLE`，同时生成页脚与页码时用 `writes=(LayoutTarget.FOOTER, LayoutTarget.PAGE_NUMBERING)`。

| `LayoutTarget` 成员 | 路径 | 写入范围 |
| --- | --- | --- |
| `HEADER` | `header` | 整个页眉 |
| `HEADER_CONTENT` | `header.content` | 页眉文字、图片和域等内容 |
| `HEADER_STYLE` | `header.style` | 页眉样式 |
| `FOOTER` | `footer` | 整个页脚 |
| `FOOTER_CONTENT` | `footer.content` | 页脚文字、图片和域等内容 |
| `FOOTER_STYLE` | `footer.style` | 页脚样式 |
| `PAGE_NUMBERING` | `page-numbering` | 页码格式和起始值 |
| `PAGE_SIZE` | `page-size` | 纸张尺寸和方向 |
| `PAGE_MARGINS` | `page-margins` | 页边距 |
| `COLUMNS` | `columns` | 分栏 |

扩展可混用枚举和自定义字符串，例如 `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")`。路径区分大小写，用点分隔，每段由字母、数字、下划线或连字符组成。独立功能建议用包名作前缀。如果实际修改的是页眉内容，应声明 `HEADER_CONTENT` 或其子路径，确保能与其他页眉写入者检测冲突。

`writes` 可以是根据局部参数计算目标的纯函数。规则预览和实际渲染可能分别调用它。枚举与同值字符串等价，重复路径只保留一次。

同一作用域链中，写入相同区域或其父子路径会触发 `layout_conflict`。例如 `header` 与 `header.style` 冲突，`header.content` 与 `header.style` 可以组合。兄弟作用域互不影响。`page-layout` 按配置声明 `header.content`、`header.style`、`footer` 和 `page-numbering`。不声明 `writes` 的回调无法参与静态冲突检查。这个约定不限制原生对象的访问权限。

用 `typeast inspect renderer layout::page-layout` 查看声明的写入路径或 `dynamic`。用 `typeast inspect pipeline entry.md --explain .page-layout --json` 预览匹配的作用域。预览中的 `layout_conflict` 记入 `warnings`，两项声明均可查看。无效的 Layout 参数记入 `diagnostics` 并使检查失败。加上 `--final` 后，变换后的 AST 上若存在写入冲突，检查也会失败。`coverage.planned` 中的 `layout` 表示尚未执行原生回调。

## 分节与分页

Layout 选择器可以匹配 `:root` 或仅嵌套在其他 Div 内的文档级 Div。匹配范围必须覆盖**完整的节**。Layout 和局部 `docx` 设置都不会自动分节。如果范围从节中间开始或结束，`partial_section` 会指出相应的 Div 或子文稿。可调整范围以对齐现有节边界，或者在 Transform 中标记分节。

Pandoc 可能在入口 Div 前生成标题块。要把标题块也纳入布局，可用 `:root` 选择整篇文档。要给正文单独设置布局，可在正文上标记 `.section`。

`defer` 结束后，引擎根据最终 AST 确定保留的 [Transform 分节标记](section.zh-CN.md)和导出数据的归属。Write 回调完成原生对象编辑后，Writer 建立 Word 物理节，按实际内容复核范围。每一节内，Layout 由外向内执行，每个覆盖该节的作用域执行一次。同一布局可跨多个节，多条规则匹配同一 Div 时共用范围。

## 读取节数据

用 `TransformContext` 标记逻辑节，用 `LayoutContext` 修改生成的 Word 节。类型检查器能区分两种 `ctx.section` 对象。`writes` 支持标准 `LayoutTarget` 值、`"project.banner"` 等插件自定义名称，也支持根据参数计算写入目标的回调。

```python
from typeast import LayoutContext, LayoutTarget, TransformContext, renderer

@renderer.transform("Div.chapter")
def label(ctx: TransformContext) -> None:
    ctx.section.mark(page_break="before")
    ctx.section.export("label", ctx.meta.get("title", ctx.path.stem))

@renderer.layout("Div.chapter", writes=LayoutTarget.HEADER)
def chapter_header(ctx: LayoutContext) -> None:
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["label"]
    ctx.report["section"] = ctx.section_index
```

在插件内调用 `engine.register(label, chapter_header)`，章节文件写 `classes: [chapter]`。本例由自定义规则标记分节。如果已使用内置的 `.section` 标记该节点，请省略 `ctx.section.mark(...)`。

- Transform 通过 `ctx.section.export(key, value)` 或 `ctx.section.export(mapping)` 提交 JSON 值。数据跟随保留下来的节点归入最近的节。同一节内重复导出同名键会报错。延迟回调开始前，导出窗口已关闭。
- Layout 通过 `ctx.exports` 读取只读快照，列表会转成元组。`ctx.is_first` 标识首次进入作用域，`ctx.section_index` 是从零开始的物理节序号。
- 直接修改 python-docx 的 `ctx.section` 和 `ctx.document`，返回 `None` 并保持节的数量与顺序。修改继承的页眉页脚前先断开与前一节的链接。
- `validate(params)` 校验参数，`style_keys(params)` 请求样式依赖，两者在规划时执行。规则还支持声明 `styles`、`summary`、`docs` 和 `cli`。

## 构建报告

版本 3 的构建报告在 `renderer.definitions` 中按完整标识存放每个实际执行的定义。用 `renderer.transform` 或 `renderer.write` 中每次调用的 `identifier` 查找对应定义。Layout 用作用域的键查找，例如 `renderer["definitions"]["layout::page-layout"]`。`typeast_version` 记录引擎版本。

`renderer.layout` 按匹配的作用域汇总调用。例如 `scope["layout::page-layout"]` 包含来源、物理节序号和回调总耗时。非空的 `report` 按物理节序号字符串存放各节统计。没有统计时省略 `report`。物理节 `i` 对应的逻辑节 ID 用 `record.get("section_ids", {}).get(str(i), i)` 读取。

如果 Layout 回调失败，`engine.trace.layouts` 中的内存记录会包含 `failed_section` 和 `error`。构建在渲染阶段中止，不会生成新的发布报告。请先读本次诊断，避免把旧报告当作本次结果。

如果 Transform 调整了容器或类名，用 `typeast inspect pipeline entry.md --final --explain .page-layout --json` 检查最终 AST。查询会执行 AST 回调和布局参数检查，`sections` 列出保留的分节标记，`layouts` 列出布局作用域及写入目标。实际物理节在生成 DOCX 后确定。Layout 可以读取同一节点上 Transform 和 Write 留下的 `ctx.local`。同一节点上的 Layout 跨物理节调用时共用这个字典。移动节点后，祖先与所属节按新位置确定。
