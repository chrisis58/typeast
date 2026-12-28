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
2. 遍历开始前匹配 Transform 规则。对每个节点先执行 `when="enter"`，再按文档顺序访问子节点，最后执行 `when="leave"`。遍历到的每个节点上，每条规则最多执行一次。新增节点不会触发下一轮 Transform。
3. `ctx.defer(callback)` 将无参数回调安排在遍历之后，按登记顺序执行。引擎在转换前校验最终 AST。
4. 引擎按最终 AST 检查分节标记、归集节导出，并匹配 Write 和 Layout 选择器。Pandoc 转成 DOCX 后，引擎移除临时范围标记，调用 Write 操作对应的原生对象。子范围先于外层范围处理。
5. 核心 DOCX Writer 根据标记实际分节。对每个完整的 Word 节，按从外向内的顺序调用覆盖它的 Layout 规则。`post-render` 收到已处理的 DOCX。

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

### 逻辑节

在 Transform 中对 `:root` 或文档级 Div 调用一次 `ctx.section.mark()`。两个参数的默认值为 `exclusive=False` 和 `page_break="none"`。Div 可以套在其他 Div 内，不能在列表、表格单元格或脚注内分节。章节另起一页用 `ctx.section.mark(page_break="before")`。其余取值为 `"after"`（节后换页）、`"all"`（前后都换页）和 `"none"`（连续分节）。

[内置 `section` 规则](/zh-CN/builtins/section)只匹配 `Div.section`，使用 `exclusive=True`。标题和行内 Span 上的同名类不会触发分节。重复标记同一节点，或在互斥范围内外嵌套分节标记，都会报 `section_overlap`。相邻章节共用一个边界。Writer 跳过空范围，保留已有的 Word 分节。

节导出归入最近的有效分节标记，找不到标记时归入文档。`typeast inspect pipeline manuscript/main.md --final --json` 的 `sections` 列出延迟回调执行后保留的标记。静态检查 `check` 不执行 Transform。

### Layout

用 `:root` 或文档级 Div 选择一个或多个完整的节。Layout 匹配和局部 `docx` 配置都不会创建分节。范围只覆盖节的一部分时，`partial_section` 会指出需要移动或补充分节标记的作用域。声明 `writes` 可以发现同一节内的写入冲突。详见[页面布局与节数据导出](/zh-CN/builtins/layout)。

## RENDER 阶段的回调上下文 {#render-contexts}

工作区按下表顺序执行回调。每个 Hook 和规则都有只读元数据快照 `ctx.meta`、日志器 `ctx.log` 和本次调用的报告字典 `ctx.report`。用 `ctx.meta.get("title")` 读普通字段，`ctx.meta.param("size", 10)` 读当前扩展的选项，`ctx.meta.inject("theme.ink", default="black")` 读作用域提供的继承值。

| 回调 | 专用接口 | 修改与返回值 |
| --- | --- | --- |
| `pre-render` | `ctx.ast` 是组合后的完整文档，`ctx.sources` 按插入顺序列出带 `source_path` 和 `params` 的子文稿 Div，`ctx.resource_base` 是入口目录。`ctx.select(...)` 查询全文，`ctx.advance(name, current, total)` 报告进度。 | 原地修改 AST，返回 `None`。 |
| Transform | 下方的规则接口、`ctx.defer(callback)`、`ctx.section.mark(...)` 和 `ctx.section.export(key, value)`。 | 可原地修改、替换或删除节点，见上文 [Transform](#transform)。 |
| 延迟回调 | 无参数，通过闭包使用原上下文。此时已不能登记新的回调、标记分节或导出节数据。 | 在最终匹配前完成 AST 修改。引擎忽略返回值。 |
| Write | 下方的规则接口，以及 `ctx.native` 或 `ctx.elements` 中映射的 python-docx 对象。此时 Pandoc 已经完成转换。 | 原地修改原生文档内容，返回 `None`。 |
| Layout | 下方的规则接口、python-docx 的 `ctx.document` 和 `ctx.section`，以及本节的只读数据 `ctx.exports`。 | 原地修改节格式，返回 `None`，保持节的数量和顺序。 |
| `post-render` | `ctx.data` 是完整的 DOCX 字节。 | 返回处理后的 DOCX 字节，未修改时也要返回原值。 |

Layout 中的 `ctx.section_index` 是从零开始的物理节序号。`ctx.is_first` 表示当前匹配作用域首次执行。例如，文档标题占用第 0 节时，章节首次执行 Layout 的节序号可以是 1。`ctx.created` 表示这个节由 Typeast 创建，`ctx.continuation` 表示沿用上一物理节的逻辑分节。

`ctx.docx`、`ctx.section_options`、`ctx.previous_options` 分别提供文档默认配置、本节和上一节的选项。`ctx.targets` 列出本节所有声明的写入目标，`ctx.written` 列出本节前序 Layout 已声明的写入目标。

## 状态与参数

Transform、Write、Layout 共享下列规则接口。两个 RENDER Hook 各自处理整份文档。诊断信息写入 `ctx.report`，跨规则共享的数据放在 `ctx.state`。

| 接口 | 生命周期和可见范围 |
| --- | --- |
| `ctx.node`、`ctx.path` | 当前节点和来源路径 |
| `ctx.matches(selector)` | 结合本阶段的祖先判断当前节点是否匹配 |
| `ctx.select(selector)` | 按文档顺序返回命中后代的快照 |
| `ctx.closest(selector)` | 从当前节点向外查找最近的匹配作用域，找不到时返回 `None` |
| `ctx.local` | 当前节点的状态，同一节点上的规则共享 |
| `ctx.closest(...).state` | 某个具体祖先实例的状态 |
| `ctx.state` | 整次构建共享，建议用插件名区分键 |
| `ctx.meta`、`ctx.meta.param(...)`、`ctx.meta.inject(...)` | 文档字段、规则参数、继承值 |
| `ctx.styles`、`ctx.log`、`ctx.report` | 解析后的样式、日志与本次调用的报告 |

`ctx.root` 是文档作用域，`ctx.root.node` 是文档对象。独立函数 `typeast.select(tree, selector)` 还会考虑传入的根节点。返回值包含原始的可变节点。

规则的专用参数从入口默认值开始，包括本次运行的覆盖值。先由外向内合并祖先的 `params`，再读取当前文稿或 Div 的简写字段，最后应用本级 `params.<阶段>.<名称>`。例如内层 `label="局部"` 优先于父级的默认标签，未覆盖的 `size` 仍沿用父级设置。

### 替换、复制与局部状态 {#node-lifetime}

一次构建中，`ctx.local` 属于一个具体的 Pandoc 节点对象。这个对象上的 Transform、延迟回调、Write 和 Layout 共用同一个字典。同一外层 Layout 覆盖多个物理节时，每次调用仍能读到这个字典。下一次构建从空字典开始。同一文件组合两次，每个实例各有自己的状态。

| 操作 | 最终 AST 上的结果 |
| --- | --- |
| 原地修改、返回 `ctx.node` 或移动原对象 | 保留局部状态、分节标记和节导出。Write 与 Layout 按新位置重新确定祖先、参数和匹配规则。 |
| 用新 Div 包住原节点 | 新 Div 从空状态开始，原节点保留自己的状态。 |
| 返回新对象或 `deepcopy(ctx.node)` | 每个新对象都从空状态开始，即便原生 ID、内容和位置完全相同。如果替换时保留了原来的子节点，这些子节点仍保留自己的状态。 |
| 返回 `[]` | 移除该节点。已经登记的 `defer` 仍会执行，闭包能读到原状态。留在树外的节点不参与 Write、Layout、分节或节导出。 |

`enter` 返回 `[before, ctx.node, after]` 时，继续访问原节点的后代，再执行它的 `leave`。此时 `leave` 只替换或删除原节点，两侧新增的兄弟节点保留。若 `enter` 仅返回包住原节点的新 Div，则跳过原节点的后代遍历和 `leave`。需要先处理子树时，在 `leave` 再包裹。

同一对象出现在两处会触发 `ambiguous_node`。用 `copy.deepcopy` 复制整棵子树，浅复制可能仍共享后代。需要让新对象读取旧值时，可通过 `ctx.state` 显式传递并按插件和实例区分键。`ctx.local` 不写进 Pandoc JSON。

下面两条规则在同一个 Div 上传递段落数。Transform 加上 `counted` 后，Write 才会匹配。若其他规则随后复制了这个 Div，副本也能匹配，但没有原节点的计数。

```python
from typeast import transform, write

@transform("Div.note", when="leave")
def count_paragraphs(ctx):
    ctx.local["notes.count"] = len(ctx.select("Para"))
    ctx.node["c"][0][1].append("counted")

@write("Div.note.counted")
def report_count(ctx):
    if "notes.count" in ctx.local:
        ctx.report["paragraphs"] = ctx.local["notes.count"]
```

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
typeast inspect pipeline manuscript/main.md --final --explain "Div.note" --json
```

默认查询预览 `post-parse` 后的匹配。加上 [`--final`](../reference/cli#inspect-final) 后，Typeast 还会执行 `pre-render`、Transform 和延迟回调，再规划 Write 与 Layout。插件可能产生副作用。上例中可对照 `explain_post_parse` 和 `explain`，同一个 `Div.note` 在最终树上多了 `counted` 类，`post_parse_index` 指向原节点。两棵树的序号各自独立。

查看候选的 `specificity`、`selected` 和 `reason`。落选原因包括被工作区规则覆盖（`builtin`）、选择器优先级较低（`lower_specificity`）、插件加载较早（`earlier_plugin`）。胜出的规则是该键唯一的匹配项（`only_match`）或优先级最高的匹配项（`highest_priority`）。`equal_priority` 表示并列且没有胜者。若实际规划时仍然并列，会报 `rule_conflict`。Write 和 Layout 的实际调用见[构建报告](../reference/build-report)。

## 工作区迁移 {#migration}

需要独立分节的章节，把 `renderer: chapter` 和 `layout: page-layout` 改成 `classes: [chapter, section, page-layout]`。对应的围栏 Div 写成 `::: {.chapter .section .page-layout}`。随文引用片段时，只保留 `chapter`。普通 Markdown 无需指定类名。

`@layout` 已移除 `section` 和 `page_break` 参数。把分节请求移到 Transform。需要节前节后都换页时，用 `ctx.section.mark(page_break="all")`。页眉、页脚和页边距继续由 Layout 设置。

| 现有需求 | 迁移方式 |
| --- | --- |
| 加载一组回调 | 在 [`[[tool.typeast.plugins]]`](../guide/workspace-and-config#local-plugins) 中声明插件工厂，在 `install(engine)` 中集中注册函数。文件和目录扫描入口已移除。 |
| 同时选择解析器和格式 | 按需设置 `parser`，用 `classes` 描述内容，删除模板别名。 |
| 等子节点就绪后修改章节正文 | 使用 `@transform("Div.chapter", when="leave")`。原地编辑 `ctx.node["c"][1]`，保留 Div 的 ID、类名和属性。仅原样返回正文的回调可以删除。 |
| 为章节内的表格设置边框 | 使用 `@write(".chapter Table")` 修改 `ctx.native`，匹配时自动追踪表格。 |
| 让每章另起一页 | 用 `.section` 搭配 `page-break="before"`，或在 `@transform("Div.chapter")` 中调用 `ctx.section.mark(page_break="before")`。用 `ctx.section.export(...)` 导出标题，在 Layout 中读取 `ctx.exports`。 |
| 配置扩展专用参数 | 迁至 `params.transform.名称`、`params.write.名称` 或 `params.layout.名称`。同步修改 CLI 参数和 Python 覆盖值的路径。 |

### 同一章既可内嵌，也可独立分节

在 `manuscript/chapter.md` 只保留 `classes: [chapter]`，移除旧 Layout 的分节参数。在 `manuscript/main.md` 中只包裹需要独立分节的那次引用。第一次引用与引言共用一节，第二次引用另起一页。

```markdown
引言。

[随文引用](chapter.md){.compose}

::: {.section page-break="before"}

[独立章节](chapter.md){.compose}

:::
```

运行 `typeast inspect pipeline manuscript/main.md --final --json`。两次引用都应用章节规则，只有外层 Div 产生分节标记。通过 [Git 审阅](/zh-CN/builtins/git-review) 比较版本时，选择已经采用同一规则的基线，便于区分正文修改和分节结构变化。

先用 `typeast inspect rules` 核对注册结果，再分别对单章和全文入口运行 `inspect pipeline` 和 `publish`。对照相同选择器下的样式、章内计数和分节页眉。
