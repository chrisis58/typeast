# Layout 区域排版

[English](layout.md) · **简体中文**

`layout` 绑定一个原生 Word 排版回调。写在 frontmatter 时覆盖当前模板，组合模板的绑定覆盖展开后的子树。作为子模板引用时，作用域到该模板末尾结束。

```yaml
---
renderer: markdown
layout: page-layout
header:
  text: Example
page-numbering:
  format: upperRoman
  start: 1
---
```

同一处绑定的渲染器和布局通过 `ctx.meta` 读取相同的普通字段，用 `ctx.meta.param(key, default)` 读取各自的专用参数。例如 `params.layout.page-layout.header` 提供默认页眉，Div 上的局部 `header` 优先。共享给后代的值通过 `ctx.meta.inject(key, default=...)` 读取。

文档块级 Div 可以同时声明 `renderer` 和 `layout`。已经指定 `renderer` 的 Div 也可在首个 `.yaml .typeast-params` 块里设置 `layout`，组合引用与 Markdown 导出均保留该绑定。独立 Layout Div 可包住普通 Markdown、多个 Renderer Div 或其他 Layout 容器。也可用 Layout Div 包围[组合链接](compose.zh-CN.md)。表格单元格和 Renderer Div 内部的嵌套节点不能切换物理节。普通 class 仍保持 Pandoc 语义。

例如，`::: {#part .chapter layout="page-layout" lang="en"}` 在渲染后保留 Pandoc 的 ID、class 和普通属性。`[阅读本章](#part)` 可以跳转到 Word 中对应的书签。Typeast 会移除已消费的 `layout`、`renderer` 和 `render-disable-section` 属性。没有剩余属性的容器可以直接展开。

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
---

[Cover](cover.md){.compose}

::: {layout="page-layout"}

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

## 内置 page-layout

`header` 接受 `style` 和一种内容模式。`text` 是固定文字，`heading` 用 1–9 级 Word STYLEREF 域，`left` 和 `right` 使用左右制表位，需要页面宽度及左右边距。任一侧可用 `{title: true}`。动态标题读取 `ctx.exports["header-title"]`。自定义 Renderer 通过 `ctx.section.export` 提供该字段。内置 `markdown` 的取值规则见 [Markdown 正文](markdown.zh-CN.md)。一个绑定可同时设置文字和样式，也可以拆成分别负责内容和样式的嵌套绑定。部件的 `docx.header-style` 优先。

`page-numbering` 支持 `format` 为 `decimal`、`upperRoman` 或 `lowerRoman`，`start` 是可选的正整数。进入新的绑定时应用起始值，同一绑定内后续物理节连续编号。部件的 `docx.page-numbering` 可覆盖具体字段。文档默认页码由入口声明。将旧布局组的字段移到对应容器开头的参数块中，删除旧配置表。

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

`writes` 也接受按局部参数返回目标的纯函数。解析与预检可能重复调用它。枚举与同值字符串等价，重复路径只保留一次。`inspect` 和构建报告均输出字符串路径。

同一作用域链中，写入相同区域或其父子路径会触发 `layout_conflict`。例如 `header` 与 `header.style` 冲突，`header.content` 与 `header.style` 可以组合。兄弟作用域互不影响。`page-layout` 按配置声明 `header.content`、`header.style`、`footer` 和 `page-numbering`。不声明 `writes` 的回调无法参与静态冲突检查。这个约定不限制原生对象的访问权限。

使用 `typeast inspect layouts 名称` 查看静态声明，动态范围显示为 `dynamic`。用 `typeast inspect pipeline 入口.md --json` 查看每次绑定解析出的 `writes`。

## Renderer 分节与分页

先展开组合链接，再从入口沿 Renderer 调用树自顶向下确定每个分支的归属。内容回调仍从子节点向父节点执行。Layout 容器本身不占用节。

| `section_role` | 条件 | 写入目标 |
| --- | --- | --- |
| `explicit` | 当前分支第一个有效的 `section=True` | 当前节点新建的节 |
| `inherited` | 已有上级节 | 所属祖先的节，任意深度均可写入 |
| `leaf` | 尚无上级节，且没有可单独分节的子 Renderer | 自动建立的连续节 |
| `container` | 尚无上级节，且还要向下分组 | 无，`ctx.section is None` |

```text
markdown
├── chapter (section=True)        节 1
│   └── note                      节 1
│       └── figure                节 1
└── group                         无
    ├── label                     节 2，默认连续
    └── label                     节 3，默认连续
```

`@renderer` 默认 `section=False`。普通叶子各自有节，可以写入相同的键。表格单元格、列表项、脚注等无法插入文档级分节符的位置沿用所属节，不能声明独立节。表格单元格和脚注内也不能请求分页，预检会给出 `invalid_page_boundary`。布局内无绑定的 Markdown 段落按连续内容分组，由隐式 `markdown` 写入各自的节。自定义容器自己生成的前后文字沿用本层 Layout，不能读取子节点的输出。容器在 DOCX 渲染时应保留子节点的分节和分页标记，删除或复制标记都会导致写出失败。需要让整个子树共享数据时在父 Renderer 上声明 `section=True`。

| `page_break` | 内容前 | 内容后 |
| --- | --- | --- |
| `"none"` | 不要求换页 | 不要求换页 |
| `"before"` | 换页 | 不要求换页 |
| `"after"` | 不要求换页 | 换页 |
| `"all"` | 换页 | 换页 |

省略时，独立节默认 `"all"`，普通内容默认 `"none"`。独立节不换页的一侧使用连续分节。普通内容可以单独分页。相邻请求合并，任一侧要求分页即换页。文档开头和末尾不插入额外分隔。段落样式及 Word 自动分页仍可能让内容另起一页。

同一分支已进入显式节时，后代再次要求独立节会在预检时报错。要在已有节中复用该渲染器，可以在这次绑定上取消声明。

```markdown
::: {renderer="chapter" render-disable-section="true"}
嵌入的内容
:::
```

`render-disable-section` 默认是 `false`，可写在 Div 属性、`.yaml .typeast-params`、模板 frontmatter 和所选 profile 中。只取消当前实例的显式独立节和隐含分页，显式 `page_break` 不变。该实例重新按树分组，因此没有上级节的叶子仍会建立连续节。它是引擎参数，不传给 Renderer 或 Layout。`inspect renderers 名称` 显示注册时的默认值，`inspect pipeline 入口.md --json` 的 `bindings` 记录各 Div 生效的 `section`、`page_break`、`section_role` 和 `section_id`。

Layout 按覆盖的物理节逐节执行。多个连续节可以共用一页，即使页眉页脚不同，引擎也不会据此强制换页或报冲突。需要换页时由 Renderer 声明 `page_break`。同一节的 Layout 写入范围仍须互不冲突。

## 从 Renderer 读取输出

Renderer 用 `ctx.section.export(key, value)` 或 `ctx.section.export(mapping)` 提交排版数据，只返回 Pandoc 块列表。`typeast.RendererResult` 对应块列表类型。旧版返回 `(blocks, exports)` 的回调需要迁移。

```python
from typeast import LayoutContext, LayoutTarget, RendererContext, RendererResult, layout, renderer

@renderer("chapter", section=True, page_break="all")
def chapter(ctx: RendererContext) -> RendererResult:
    ctx.section.export("header-title", ctx.meta["short-title"])
    return ctx.blocks

@layout("running-title", writes=LayoutTarget.HEADER)
def running_title(ctx: LayoutContext):
    story = ctx.section.header
    story.is_linked_to_previous = False
    story.paragraphs[0].text = ctx.exports.get("header-title", "")
```

- 在 `RendererContext` 中，`ctx.section` 是逻辑节的写入接口。在 `LayoutContext` 中，`ctx.section` 是原生 Word 节，`ctx.exports` 提供对应逻辑节的数据。
- Renderer 只能在自己的回调期间写入。值在提交时复制，支持字符串键映射、列表、字符串、有限数字、布尔值与 `None`。调用失败时丢弃本次数据。
- 同一节内所有 Renderer 的数据按键合并。重复键将报告两个来源，即使值相同也会拒绝。父节点只能写入，无法读取子节点已提交的数据。
- 没有所属节的容器调用 `ctx.section.export` 会得到 `missing_section` 诊断。既可作为容器又可单独使用的 Renderer 可以先检查 `if ctx.section is not None`。
- 每个 Layout 通过 `ctx.exports` 读取当前节的只读快照。映射只读，列表变为元组。`ctx.section` 是可供排版的原生 Word Section。Layout 没有数据写入接口。
- `ctx.meta` 与 `ctx.meta.inject(key, default=...)` 读取局部参数和共享配置。两者均不覆盖节数据。每次渲染都会重新计算运行时数据。
- `.build.json` 的 `renderers` 调用树保留每次调用的 `exports`。`report` 继续记录诊断和统计。导出数据应避免包含敏感信息，尤其是发布前才脱敏的内容。

## 开发扩展

```python
from typeast import LayoutContext, LayoutTarget, layout

@layout("label", writes=(LayoutTarget.HEADER,), summary="Write a section label.")
def label(ctx: LayoutContext) -> None:
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.meta.param("text", ctx.meta.get("text"))
    ctx.report["section"] = ctx.section_index
```

用 `engine.register(label)` 注册，也可通过扩展文件发现。用 `::: {layout="label" text="Notes"}` 绑定。简单属性为字符串，布尔值、列表和嵌套对象可用第一个 `.yaml .typeast-params` 块声明。两种来源不能重复定义同一参数。局部 profile 由入口选择，局部 build 不调度。`ctx.meta.inject("theme.color", default="black")` 按绑定处读取共享值。`provide` 对后代生效。

- `@layout` 接受 `summary`、`docs`、`styles`。`validate(params)` 可在预检时检查参数。可用 `style_keys(params)` 返回参数引用的 Word 样式键，以激活相关样式集。Layout 对每个覆盖的物理节执行一次。
- CONTENT 渲染内容并记录边界。WRITE 经 Pandoc 生成 DOCX，在内存中建立物理节。LAYOUT 按物理节顺序从外向内调用，每个绑定在覆盖的每个物理节上执行一次。重复绑定独立计数。`check`、展开和纯 AST 渲染不调用原生 Layout。`post-render` 收到已经排版的 DOCX。
- `ctx.document`、`ctx.section` 是原生 python-docx 对象。直接修改当前节，返回 `None`，保持节的数量和顺序。修改页眉页脚前按需断开与上一节的链接。`ctx.is_first` 标记本次绑定的首次调用，`ctx.section_index` 从零开始。`ctx.path`、`ctx.meta`、`ctx.styles` 提供来源、局部参数和样式。具体 Word 排版操作由各扩展实现。
- `ctx.log.info(...)` 与 `ctx.report` 记录本节的调用。`typeast inspect layouts` 查询清单，`typeast inspect layouts page-layout --json` 查看详情。`inspect pipeline` 列出逻辑绑定和写入范围，物理节数在写出后确定。

## 构建报告

`engine.trace.layouts` 和 `.build.json` 的 `layouts` 按声明顺序汇总实际执行的绑定。重复声明同一个 Layout 会生成多条记录。每条记录包含来源 `source`、从零开始的 Word 物理节数组 `sections`、累计耗时 `elapsed_seconds` 和 `report`。例如上面的 `label` 覆盖节 1、2 时，`report` 为 `{"1": {"section": 1}, "2": {"section": 2}}`。未写入的节不占用报告项，全部为空时保留 `{}`。

按 `record.get("section_ids", {}).get(str(index), index)` 查找对应的逻辑节，可关联 Renderer 的 `section_id`。仅当编号不一致时才写入映射，`null` 表示没有对应的逻辑节。成功时省略状态。失败中止发布时，内存记录保留 `status`、`failed_section`、`error` 和已有报告。
