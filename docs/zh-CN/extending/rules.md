# 选择器与规则

一个插件可以注册多条规则。每条规则由选择器、执行阶段与 Python 函数组成。文档可以同时使用内置规则和多个工作区插件。普通段落即使没有匹配任何规则，Pandoc 也能照常写入 Word。

## 选择内容

```markdown
---
classes: [chapter]
---

# Methods {#methods}

::: {.note tone="quiet"}

Measure the sample twice.

:::
```

| 选择器 | 匹配对象 |
| --- | --- |
| `:root` | 整份 Pandoc 文档，每次构建一个 |
| `*` | 除文档本身外的所有内容节点 |
| `Header#methods` | 带指定原生 ID 的标题 |
| `Div.note[tone="quiet"]` | 同时带指定类名和字符串属性的 Div |
| `.chapter Para` | 章节下任意深度的段落 |
| `.chapter > Para` | 章节的直接子段落 |
| `Table[custom-style], Figure` | 任一条件命中即执行，每条规则对每个节点只执行一次 |

Pandoc 类型名区分大小写。支持类型、ID、类名、属性存在或相等、`:root`、后代、直接子节点及逗号列表。选择器只读取原生 Pandoc 属性。元数据、YAML 参数与表格几何信息不参与选择器匹配。通过 `ctx.meta` 读取参数，在 Python 中进行更复杂的判断。

`classes: [chapter]` 将入口正文包在一个 Div 里。被组合时，文件的实例 Div 携带相同类名和可选的链接 ID。未匹配的类名也有效。章节单独构建时仍然匹配 `.chapter`。如果使用 `.book .chapter`，则需要外层的 `.book`。

## 执行顺序

1. 解析器组合文稿，入口的 `post-parse` 与 `pre-render` Hook 可以修改 AST。
2. 遍历开始前匹配 Transform 规则。对每个节点先执行 `when="enter"`，再按文档顺序访问子节点，最后执行 `when="leave"`。每条命中规则执行一次。新增节点不会触发下一轮 Transform。
3. `ctx.defer(callback)` 将无参数回调安排在遍历之后，按登记顺序执行。引擎在转换前校验最终 AST。
4. Write 和 Layout 选择器匹配最终 AST。Pandoc 转成 DOCX 后，引擎移除临时范围标记，调用 Write 操作对应的原生对象。子范围先于外层范围处理。
5. 引擎确定物理节。对每个节，从外向内调用覆盖它的 Layout 规则。`post-render` 收到已处理的 DOCX。

### Transform

可以原地修改 `ctx.node` 并返回 `None`，也可以返回一个节点或节点列表替换当前内容节点，返回 `[]` 即删除。块只能替换为块，行内节点只能替换为行内节点。`:root` 只能原地修改。进入节点时替换子树，被移除的后代及其离开回调会跳过。同一事件的替换操作应放在最后。同一可变对象放在两个位置会报错。

```python
from typeast import transform

@transform("Div.chapter")
def start_chapter(ctx):
    ctx.local["tables"] = 0

@transform(".chapter Table")
def count_table(ctx):
    chapter = ctx.closest(".chapter")
    chapter.state["tables"] += 1

@transform("Div.chapter", when="leave")
def finish_chapter(ctx):
    ctx.report["tables"] = ctx.local["tables"]
```

章节嵌套时，每张表只给最近的章节加一。在[插件](./plugin-tutorial)里注册这三个函数即可，父规则无需手动调度子节点。

### Write

```python
from typeast import write

@write(".chapter Table", key="table.alignment")
def align(ctx):
    from docx.enum.table import WD_TABLE_ALIGNMENT
    ctx.native.alignment = WD_TABLE_ALIGNMENT.CENTER
```

`ctx.native` 可取得单个 python-docx Paragraph（`Para`、`Plain`、`Header`）或 Table（带题注的 `Table` 也能定位到表格本身）。`ctx.elements` 按顺序列出范围内所有段落和表格。一张 `Figure` 可能包含图片段和题注段。`Div`、`Figure`、`BlockQuote`、`BulletList`、`OrderedList`、`DefinitionList`、`LineBlock`、`CodeBlock` 和 `HorizontalRule` 均支持范围访问，范围也可为空。

只追踪命中的块。要修改图片对应的 Word 内容，请匹配完整的 `Figure`。行内节点、原始格式块、脚注内容和图中的子节点使用 Transform 处理。临时标记无法安全恢复时会终止发布并提供诊断。作者的书签会被保留。

请原地修改原生对象并返回 `None`。需要修改 AST 时使用 Transform。[同页组](/zh-CN/builtins/keep-together)和[表头横线](/zh-CN/builtins/table-header)也通过这套接口实现。

### Layout

选择 `:root` 或文档级 Div。同一 Div 即使命中多条规则，也只建立一个作用域。用 `section=True` 请求另起一页。声明 `writes` 可以发现同一节内的写入冲突。详见[页面布局与节数据导出](/zh-CN/builtins/layout)。

## 状态与参数

| 接口 | 生命周期和可见范围 |
| --- | --- |
| `ctx.node`、`ctx.path` | 当前节点和来源路径 |
| `ctx.matches(selector)` | 在原有祖先上下文中判断当前节点是否匹配 |
| `ctx.select(selector)` | 按文档顺序返回命中后代的快照 |
| `ctx.closest(selector)` | 从当前节点向外查找最近的匹配作用域，找不到时返回 `None` |
| `ctx.local` | 当前节点的状态，同一节点上的规则共享 |
| `ctx.closest(...).state` | 某个具体祖先实例的状态 |
| `ctx.state` | 整次构建共享，建议用插件名区分键 |
| `ctx.meta`、`ctx.meta.param(...)`、`ctx.meta.inject(...)` | 文档字段、规则参数、继承值 |
| `ctx.styles`、`ctx.log`、`ctx.report` | 解析后的样式、日志与本次调用的报告 |

同一文件插入两次将产生两个独立作用域。节点存续期间保留其局部状态，新节点有独立状态。`ctx.root` 是文档作用域，`ctx.root.node` 是文档对象。独立函数 `typeast.select(tree, selector)` 还会考虑传入的根节点。返回值包含原始的可变节点。

规则的专用参数从入口默认值开始，包括本次运行的覆盖值。先由外向内合并祖先的 `params`，再读取当前文稿或 Div 的简写字段，最后应用本级 `params.<阶段>.<名称>`。例如内层 `label="局部"` 优先于父级的默认标签，未覆盖的 `size` 仍沿用父级设置。

## 优先级与去重

省略 `key` 时，每条规则默认独立执行。若想替换某项内置操作，在自己的选择器上复用它的键。引擎在**同一节点、阶段、进入或离开事件、操作键**的范围内比较候选。

1. 相同操作键下，工作区规则优先于内置规则。
2. 依次比较 ID 的数量、类名与属性及 `:root` 的总数、类型名的数量。逗号列表只计算实际匹配的分支，`*` 不计分。
3. 具体程度相同时，`[[tool.typeast.plugins]]` 中靠后的插件优先。同一个插件内仍同分则报告 `rule_conflict`。

不同操作键的规则按注册顺序组合。互斥方案使用同一键，独立修改各用自己的键。Layout 还会检查嵌套作用域的写入目标。

```sh
typeast inspect rules
typeast inspect rules keep-together
typeast inspect pipeline manuscript/main.md --explain "Div.keep-together" --json
```

预览显示 `post-parse` 后的匹配结果，不调用规则处理函数。候选项包含 `specificity`、`selected` 和 `reason`。落选原因包括内置规则被工作区覆盖（`builtin`）、选择器优先级较低（`lower_specificity`）、插件加载较早（`earlier_plugin`）。胜出的规则是该键唯一的匹配项（`only_match`）或优先级最高的匹配项（`highest_priority`）。后续 Hook 和 Transform 仍可更改节点，实际执行情况见[构建报告](../reference/build-report)。

## 工作区迁移 {#migration}

旧处理器字段和模板别名已移除。例如，把 `renderer: chapter` 和 `layout: page-layout` 改成 `classes: [chapter, page-layout]`。对应的围栏 Div 写成 `::: {.chapter .page-layout}`。普通 Markdown 无需指定类名。

| 现有需求 | 迁移方式 |
| --- | --- |
| 加载一组回调 | 在 [`[[tool.typeast.plugins]]`](../guide/workspace-and-config#local-plugins) 中声明插件工厂，在 `install(engine)` 中集中注册函数。文件和目录扫描入口已移除。 |
| 同时选择解析器和格式 | 按需设置 `parser`，用 `classes` 描述内容，删除模板别名。 |
| 等子节点就绪后修改章节正文 | 使用 `@transform("Div.chapter", when="leave")`。原地编辑 `ctx.node["c"][1]`，保留 Div 的 ID、类名和属性。仅原样返回正文的回调可以删除。 |
| 为章节内的表格设置边框 | 使用 `@write(".chapter Table")` 修改 `ctx.native`，匹配时自动追踪表格。 |
| 让每章另起一页 | 使用 `@layout("Div.chapter", section=True)`。Transform 中通过 `ctx.section.export(...)` 导出数据，Layout 中通过 `ctx.exports` 读取。 |
| 配置扩展专用参数 | 迁至 `params.transform.名称`、`params.write.名称` 或 `params.layout.名称`。同步修改 CLI 参数和 Python 覆盖值的路径。 |

先用 `typeast inspect rules` 核对注册结果，再分别对单章和全文入口运行 `inspect pipeline` 和 `publish`。对照相同选择器下的样式、章内计数和分节页眉。
