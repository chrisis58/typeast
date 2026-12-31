# Composable Markdown 解析器

[English](composable-markdown.md) · **简体中文**

内置的 `composable-markdown` 解析器将入口和引用的模板读成一棵 Pandoc 抽象语法树（AST）。单文件与多文件原稿均默认使用此解析器，也可以显式指定 `parser: composable-markdown`。插件可以根据 AST 结构匹配排版规则，例如[页眉标题规则](running-title.zh-CN.md)。

## 一段写法由谁处理

| 原稿中的内容 | 处理方式 |
| --- | --- |
| 标题、链接、公式、文献引用、表格、Div 和 Span | Pandoc 读取原生节点及属性。 |
| `[方法](method.md){.compose}` | Typeast 解析器建立依赖关系，在链接处插入子模板。 |
| HTML 的 `<img>`、`<figure>` 和 `<table>` | 单文件和组合文稿都由内置解析器在 AST Hook 执行前将支持的元素转换为原生 Pandoc 节点。 |
| `::: {.example level="high"}` | Pandoc 将类名和属性保留在 Div 上，插件可用 `Div.example[level=high]` 匹配。 |
| `[](#energy)` | 解析器生成文字为空的链接。按需启用 [numbered-references](numbered-references.zh-CN.md) 后，Hook 会补上引用文字。 |
| 本地 SVG | 解析时保留资源引用。渲染前可用 [svg-rasterize](svg-rasterize.zh-CN.md) 转为位图。 |

读取格式为 `markdown+fenced_divs`。随包提供的 Pandoc 默认启用 `header_attributes`、`link_attributes`、`bracketed_spans`、`native_divs`、`native_spans`、`implicit_figures`、`pipe_tables`、`table_captions`、`table_attributes`、`tex_math_dollars`、`footnotes`、`citations` 等扩展。基础语法见 [Pandoc Markdown 手册](https://pandoc.org/MANUAL.html#pandocs-markdown)。

## 一张插图如何从 Markdown 进入 Word

假设说明和 SVG 插图都在 `Div.keep-together` 中。解析器将 `[](#flow)` 读成链接，保留 SVG 路径。在 `post-parse` 启用 [`numbered-references`](numbered-references.zh-CN.md) 后，快照会保留填入的引用文字。[`svg-rasterize`](svg-rasterize.zh-CN.md) 在 `pre-render` 准备 PNG 数据。[`write::keep-together`](keep-together.zh-CN.md) 设置 Word 段落的分页属性。

各接入点的职责见[如何选择插件接入点](extension-points.zh-CN.md)。

## 查看实际的语法树

将下文任一单文件示例保存为 `main.md`，在同一目录运行下面的代码，查看独立引擎的解析结果。

```python
import json
from typeast import RenderEngine

tree = RenderEngine().parse("main.md")
print(json.dumps(tree["blocks"], ensure_ascii=False, indent=2))
```

文档包含 `pandoc-api-version`、`meta` 和 `blocks`。带类型标记的节点用 `t` 表示类型，按需用 `c` 保存内容。下文的 JSON 示例各自展示一个完整的块，树形图省略了无关字段。

需要加载工作区的默认配置和插件时，在项目根目录运行以下代码。

```python
from pathlib import Path
from typeast.workspace import WorkspaceEngine

source = Path("manuscript/main.md").resolve()
tree = WorkspaceEngine(Path.cwd(), source).parse(source)
```

| 操作 | 执行到哪一步 |
| --- | --- |
| `engine.parse(source)` | 返回解析与组合后的 Pandoc 树。此时 ID 和资源路径已解析，尚未执行 AST Hook 或规则。 |
| `typeast parse manuscript/main.md` | 执行 `pre-parse`、Parser 和 `post-parse`，检查 AST 结构和来源参数，在 `pre-render` 之前结束。默认不写出文件。 |
| `typeast.workspace.parse(source)` | 返回同一阶段结束时的内存 AST，保留 Python 元数据、来源路径和局部作用域。 |
| `engine.render(source)` | 继续执行 `pre-render`、Transform 规则和延迟回调，返回最终 Pandoc 树。此时尚未调用 Write 和 Layout。 |
| `typeast render manuscript/main.md` | 继续写入 DOCX 并执行 `post-render`，将中间稿写到未占用的路径。 |
| `typeast publish manuscript/main.md` | 继续执行至 `post-publish`，发布 DOCX 和构建报告。 |

每次调用都只执行一次前面的阶段。`typeast parse` 跳过规则预览和 DOCX 写入。要检查 Hook 处理后的组合结果，可以指定尚不存在的 `.json` 文件。

```sh
typeast parse manuscript/main.md -o output/main.ast.json --json
pandoc -f json -t plain output/main.ast.json
```

第二条命令要求终端能在 `PATH` 中找到 `pandoc`。Typeast 自身可使用随包提供的可执行文件，无需将它加入 `PATH`。

`-o` 写出标准 Pandoc JSON。`--json` 将诊断、入口路径、生效的 profile 和导出时的输出路径写到标准输出。资源路径仍相对于入口文件所在目录。文件保留文档元数据、ID 和 class，省去 Typeast 控制字段和内存作用域信息。

要定位每张图片来自哪个源文件，可以直接查询 Python 内存中的树。下面的工作区调用执行到 `post-parse`，因此能看到 Hook 补写的引用文字等改动。

```python
from typeast import read_source
from typeast.workspace import parse

source = "manuscript/main.md"
tree = parse(source)
for image in read_source(source, tree).select("Image"):
    print(image.path, image.node["c"][2][0])
```

要再次渲染并跳过文稿组合和 `post-parse`，可以直接把 `ParsedDocument` 传给 `render_bytes(tree)`。跨进程使用时请保留 JSON 的两个部分。

```python
import json
from typeast.workspace import ParsedDocument, parse, render_bytes

doc = parse("manuscript/main.md")
payload = doc.to_json()
pandoc_tree = json.loads(payload)["pandoc"]

restored = ParsedDocument.from_json(payload, config="pyproject.toml")
data = render_bytes(restored)
```

`pandoc` 与 CLI 导出内容一致。`typeast` 保存来源、作用域和带类型的参数。第 5 版快照（`typeast.schema_version`）将 LOAD 冻结的构建计划保存在 `typeast.plan`。直接调用 `json.dumps(doc)` 会丢失这些信息。

`parse()` 在输入关闭前记录本地图片、`docx.reference-doc`、`bibliography`、`csl` 和 `citation-abbreviations` 的 SHA-256 与字节数。快照不复制文件。编辑内存中的 AST 后，`doc.to_json()` 保留仍在引用的指纹，移除已删除的引用，并为新目标补算指纹。暂时无法读取的文件会在下次保存时重试。要采纳同一路径下的新内容，请重新解析。

插件可在 `pre-parse`、Parser 或 `post-parse` 中用 `ctx.resources.add("values.csv")` 声明额外的本地文件。相对路径以当前模板目录为准，`post-parse` 中以入口目录为准。`typeast.dependencies` 保存声明的路径，删除 AST 引用后仍会核对。声明时不读文件，普通构建和 CLI 导出不计算指纹。

在 `post-parse` 和 `pre-render` 中，`ctx.view` 是当前 AST 的 `SourceView`，复用已解析的作用域。`ctx.select()` 返回原始节点，`ctx.view.select()` 的匹配结果还提供 `hit.path`、`hit.meta`、`hit.meta_for("hook", name)` 和 `hit.closest(selector)`。请在修改树之前查询，下一次回调会得到更新后的视图。只有 PARSE 阶段可以声明资源。

```python
from typeast import PostParseContext, hook


@hook.post_parse("chapter-data")
def chapter_data(ctx: PostParseContext) -> None:
    for hit in ctx.view.select("Div.chapter"):
        filename = hit.meta.get("data_file")
        if filename is not None:
            ctx.resources.add(filename, relative_to=hit.path, field="data_file")
```

子稿用 `classes: [chapter]` 和 `data_file: values.csv` 指定数据文件。`relative_to` 指向声明文件，资源从它所在的目录解析。若误填远程 URL 等无效路径，`invalid_resource` 会标明阶段、扩展、子稿路径和 `data_file`，并给出修复建议。省略 `field` 时使用 `resources`。若 `relative_to` 本身无效，则定位到当前回调的源文件。

恢复时，`typeast.resources` 中的相对路径跟随新工作区。绝对路径和本地绝对 `file:` URI 仍指向原文件。`typeast.absolute_resources` 使用规范化绝对路径的 SHA-256 作为稳定标识，值中的 `sha256` 记录文件内容的指纹。文件暂时不可读时值为 `null`。JSON 对象键的顺序不影响匹配。

`pre-render` 前核对当前引用和插件声明的文件。变化、缺失或不可读时，分别发出 `resource_changed`、`resource_missing` 或 `resource_unreadable` 警告。检查后继续渲染，Writer 仍需能读取必需文件。CLI `parse -o` 只写标准 AST。

DOCX Writer 在独立的临时目录中运行 Pandoc。恢复本地快照时，相对图片、参考文档和引文资源仍以新工作区的入口位置为基准。若资源均可用，即使原稿目录已移除也能渲染。显式指定的参考文档缺失时，Writer 会报告 `invalid_resource` 并标明 `docx.reference-doc`。

公式保留 Pandoc `Math` 节点、行内或独立类型及 TeX。需要纯文本保留公式源码时，使用 `pandoc -f json -t plain+tex_math_dollars`。DOCX 转换失败时查看 `pandoc_conversion_failed` 的 `pandoc_event` 和来源文件。`render` 和 `publish` 先显示主错误，再依次显示 `error.related` 中的诊断，`--quiet` 下也会全部显示。

标题和正文可以修改。请在解析时指定 profile、Hook 队列和输出设置。解析后改写 `doc["meta"]["build"]` 会在保存或渲染时触发 `frozen_entry_config`。重复插入一段内容时请用 `copy.deepcopy(block)`。两个位置共享同一个内容节点时，保存和渲染都会报告 `ambiguous_node`。

恢复时指定可信宿主配置，保持资源、工具和插件可用。`render` 和 `render_bytes` 按名称重新绑定 Hook，从 `pre-render` 开始执行。恢复时可传 `progress`，写文件时还可传 `output`。`publish` 始终从源文件路径开始。插件通过可用 JSON 表示的 AST 字段、元数据或作用域参数传递后续所需的数据，实例状态仅供本次运行使用。

用 `typeast inspect pipeline manuscript/main.md --explain "Div.example" --json` 预览 `post-parse` 后的匹配。`coverage.executed` 列出已完成的步骤，`coverage.planned` 列出仅做规划的步骤。同一规则键的优先级冲突（`rule_conflict`）和 Layout 写入范围重叠（`layout_conflict`）可能随 AST 变化而消失。预览把这两类冲突列在 `warnings` 中，仅有警告时命令成功。

加上 `--final` 会执行 `pre-render`、Transform 和延迟回调，插件可能产生副作用。成功时可对照 `explain_post_parse` 与 `explain` 中最终 AST 上的 Write 和 Layout 候选。两种模式都不生成 DOCX，也不执行原生回调。失败时请逐项查看 `diagnostics`。Typeast 会汇总相互独立的错误，在依赖无效输入的步骤前停止。

## Frontmatter 与文档字段

`ParameterLoader().load(path)` 读取开头的 YAML 并应用配置，不解析正文，也无需启动 Pandoc。返回的 `LoadedSource.declared` 只包含文件中直接写下的字段，`params` 是应用 `include`、默认配置、profile 和覆盖参数后的结果。构建时，选定的解析器通过 `ctx.template.body` 读取剩余正文。

- 在第一个非空行写 `---`，用 `---` 或 `...` 结束。两个标记各占一行，顶格书写。
- 跳过空行和注释后，首行数据应以 YAML 映射开头，例如 `title: 观察记录` 或 `{title: 观察记录}`。两个标记紧邻时表示空头部。识别出头部后，YAML 语法错误和重复键都会报错。
- 用 `include` 复用参数。YAML 别名报错时，文件行列从 1 开始计数。`typeast-params` 围栏内的行号从块内第一行内容算起。
- 缺少结束标记或区块以普通正文开头时，解析器收到完整原文。时间 `12:30` 或网址中的冒号不会单独触发头部识别。

下面的例子会由 Markdown 解析器读成两个 `HorizontalRule`，中间是一个 `Para`。

```markdown
---

周五 12:30 见。

---
```

下例的 Pandoc 标题块从正文第一行开始，紧接结束标记 `---`。

```markdown
---
title: 观察记录
---
% 草稿
% 记录员

观测结果。
```

文档标题保留“观察记录”，Pandoc 补入缺失的作者“记录员”。如果在 `% 草稿` 前留一个空行，这两行就会成为普通正文。解析器返回的元数据只补充已解析模板中缺失的字段，嵌套映射也按字段补充。默认配置、frontmatter、所选 profile 和运行时覆盖值已经提供的字段优先。子模板的元数据只在当前实例中生效。

用 `include` 加载配置。例如 `include: typeast::presets/review.yml` 会新增一个 profile，`package::presets/book.yml::params.transform` 可以选取配置子树。需要插入正文时使用 `.compose`。

## Markdown 与 AST 对照

### 属性、标题和行内内容

Pandoc 的属性三元组为 `[标识符, 类名列表, 键值对列表]`。在同一对花括号里可以写 ID、类名和字符串属性。

```markdown
# 装置 {#intro .step level="basic"}
```

```json
{
  "t": "Header",
  "c": [1, ["intro", ["step"], [["level", "basic"]]], [{"t": "Str", "c": "装置"}]]
}
```

`Header` 的属性位于标题级别之后。`Div` 包含块，`Span` 包含行内元素，两者都把属性放在首位。`[传感器]{#probe .term}` 给 Span 指定 ID，`[查看传感器](#probe)` 生成指向它的 Link。单独声明 ID 不会触发编号。

### 插图与图片

```markdown
![装置](assets/setup.png){#setup width=10cm}
```

```text
Figure #setup
├── Caption → Plain "装置"
└── Plain → Image
    ├── alt "装置"
    ├── width "10cm"
    └── src "assets/setup.png"
```

Pandoc 的 `implicit_figures` 将独立成段且带说明文字的图片解析为 `Figure`。ID 位于 Figure 上，尺寸和替代文字保留在 Image 上。若写成 `![](assets/setup.png){#setup}`，段落中的 `Image` 自身携带 ID。题注的呈现方式由 Transform 规则决定。

### 表格

```markdown
| 组别 | 耗时 |
| --- | ---: |
| A   |    8 |

: 实验耗时 {#runs}
```

```text
Table #runs
├── Caption → Plain "实验耗时"
├── ColSpecs → AlignDefault, AlignRight
├── TableHead → 组别, 耗时
└── TableBody → A, 8
```

`runs` 是表格自身的 ID。只需要 ID 时可写 `: {#runs}`。需要合并单元格时，可以写带 `id="runs"` 的 HTML 表格，并使用 `rowspan` 或 `colspan`。

### 独立公式

在 VS Code 等编辑器中写作时推荐使用 HTML Div。内置 Markdown 预览会隐藏标签。起止标签与公式之间各留一个空行。

```markdown
<div id="energy">

$$
E = mc^2
$$

</div>
```

下面的 Pandoc 围栏 Div 会生成相同的块。同一个公式任选一种写法即可。

```markdown
::: {#energy}

$$
E = mc^2
$$

:::
```

```json
{
  "t": "Div",
  "c": [
    ["energy", [], []],
    [{"t": "Para", "c": [{"t": "Math", "c": [{"t": "DisplayMath"}, "\nE = mc^2\n"]}]}]
  ]
}
```

`Math` 保存公式类型和 TeX 字符串，外层 Div 保存 ID。一个独立公式可以包含多行 `aligned` 或 `cases` 环境。启用 [numbered-references](numbered-references.zh-CN.md) 后，带 ID 的普通 Div 中只放这一个独立公式即可，无需特定的 ID 前缀或 `.equation` 类名。行内公式 `$x$` 对应 `InlineMath`。

## 多文件组合与 ID 复用

按以下路径保存两份文件。只在入口安排 Hook。

**`main.md`**

```markdown
---
lang: zh-CN
build:
  post-parse: [numbered-references]
---

[正文](parts/method.md){.compose #main}

[附录](parts/method.md){.compose #appendix}
```

**`parts/method.md`**

```markdown
见[](#energy)。

<div id="energy">

$$
E = mc^2
$$

</div>
```

解析器按原稿顺序建立有向图。每条组合链接代表一个插入位置。再次引用已完成分析的源文件时会创建独立实例。引用当前访问路径上的文件时会报告环路。Pandoc 联合读取 Markdown 实例，因此脚注和链接定义可以跨文件使用。使用自定义解析器的子模板会单独生成子树，插入对应的链接位置。

```text
blocks
├── Div #main
│   ├── Para → Link #energy
│   └── Div #energy → Para → Math
└── Div #appendix
    ├── Para → Link #appendix--energy
    └── Div #appendix--energy → Para → Math
```

| 实例 | `engine.parse()` 后的局部链接 | `engine.render()` 后的文字 |
| --- | --- | --- |
| `main` | `#energy` | 式 1 |
| `appendix` | `#appendix--energy` | 式 2 |

`engine.parse()` 返回时，链接文字仍为空。启用此 Hook 后，`typeast.workspace.parse()` 与 CLI `parse -o` 的结果中已经有编号文字。解析器为重复的 ID 和对应的局部链接同步改名，生成新名字前会先保留已有 ID。不同文件使用相同的 ID 会报错。Hook 随后按组合后的正文顺序编号。布局、继承设置和自定义章节清单详见[组合链接](compose.zh-CN.md)。

## 类名与作用域

```markdown
::: {#note .example level="high"}

正文。

:::
```

节点保留 ID、类名和字符串属性。匹配 `@renderer.transform("Div.example")` 的规则可以通过 `ctx.meta.param("level")` 读取局部参数。未匹配的 Div 也会保留内容和属性。

- 在文件的前置元数据中写 `classes: [chapter]`，入口和被组合的章节都会产生 `Div.chapter`。
- 需要保留参数类型时，在正文 Div 开头放一个 `{.yaml .typeast-params}` 代码块。只有第一个参数块会被消费，紧跟的代码示例保留在正文中。
- 每次插入的文稿都有独立的来源路径和选项。这些信息在内存中随节点传递，不会写入 Pandoc 的块 JSON。跨作用域传值请使用 `provide` 与 `ctx.meta.inject()`。
- 使用 `::: page-layout` 为一组章节应用[页面布局](layout.zh-CN.md)。其他语义 Div 中也能放组合链接。

静态检查接口 `typeast.read_source(source)` 和构建管线共用参数加载器。两者都先处理外层 Div，再进入子节点。嵌套的 `typeast.context.source` 相对于上层来源文件解析。内层 Div 重复声明参数时，`invalid_params` 会指向该来源文件。离开 Div 后，同级节点恢复使用上层来源。`.compose` 链接仍相对于实际写有链接的 Markdown 文件解析。

### 构建前检查资源来源

将以下示例保存为 `main.md`。第一个链接位于 `parts/intro.md` 的作用域内。离开 Div 后，第二个链接的来源恢复为 `main.md`。

```markdown
---
title: Notes
profiles: {proof: {title: Review}}
---

::: {.example label="draft"}
~~~typeast-params
typeast: {context: {source: parts/intro.md}}
~~~

[数据](data.csv)

:::

[概览](overview.md)
```

```python
from typeast import ParameterLoader, read_source

source = ParameterLoader().load("main.md", profile="proof")
print(source.declared["title"], source.params["title"])

view = read_source(source)
for hit in view.select("Image, Link"):
    owner = hit.closest("Div.example")
    label = owner.meta.get("label") if owner else None
    print(hit.path.name, hit.node["c"][2][0], label)
```

先输出 `Notes Review`，再依次输出 `intro.md data.csv draft` 和 `main.md overview.md None`。链接目标保留原文。`view.parameters` 返回入口和局部声明，重复查询同一视图会复用已读取的树和作用域。用 `hit.meta.inject(...)` 读取继承值，或用 `hit.meta_for("transform", "note").param("level")` 在不执行规则的情况下检查规则参数。

`SourceMatch.closest(selector)` 从当前节点开始向上查找最近的匹配项。本例中第一个链接命中 `Div.example`，返回该 Div 的 `path` 和 `meta`。第二个链接位于 Div 外，返回 `None`。查询沿现有祖先链查找，不会重新解析。

## HTML 与资源路径

独立成段的 HTML 图片会转换为包含 `Image` 的段落。下面的图片在 AST 中宽度为 `6cm`，HTML 预览仍可使用 `320` 像素。

```markdown
<img id="profile" src="assets/profile.png" width="320" data-docx-width="6cm" alt="侧面">
```

`data-docx-width` 和 `data-docx-height` 接受正数，单位可以是 `cm`、`mm`、`in`、`pt` 或 `px`。结构完整的 HTML 插图块和表格块会转换为 `Figure` 和 `Table` 节点。Typeast 保留单元格中支持的公式、文献引用和链接等 Markdown 内容。代码块中的 HTML 示例保持原样。

同一次 Markdown 读取中，解析器把常规 `<table>` 和 `<figure>` 块一起交给 Pandoc，只做一次 JSON → HTML → JSON 转换。通过 `.compose` 联合解析的章节也可以共用这次转换。含标题、`<base>` 或 HTML 脚注等可能影响其他块的内容会单独转换。若批量转换产生警告，或无法确认每个块及其行内内容的归属，解析器会逐块重试，便于定位出错的源文件。

相对路径和 `file:logo.png` 这样的相对文件 URI 都以声明它们的文件为起点。若 `parts/method.md` 中写有 `assets/plot.png`，相对于 `main.md` 的资源路径就是 `parts/assets/plot.png`。调用 Transform 规则前，本地图片地址会转换为经过编码的绝对路径。DOCX 写出阶段会按输出目录调整本地附件链接。

例如，`assets/plot%231.png?v=2#detail` 对应本地文件 `assets/plot#1.png`。指纹检查和 DOCX Writer 先去掉查询参数和片段，再解码文件名。标准 Pandoc AST 保留完整地址。远程 URL 保持原样。

`docx.reference-doc`、`bibliography`、`csl` 和 `citation-abbreviations` 中的普通路径按字面读取。`data%20set.bib` 和 `file:data%2520set.bib` 都指向文件名含有 `%20` 的 `data%20set.bib`。`file:data%20set.bib` 则指向带空格的 `data set.bib`。快照采集指纹和 DOCX 渲染使用同一个文件。

对于 `bibliography`、`csl` 和 `citation-abbreviations`，DOCX Writer 在 Word 自定义属性（`docProps/custom.xml`）中保留相对路径或相对 `file:` URI 的原始写法，例如 `../refs/paper.bib`。如果你指定本机绝对路径或绝对 `file:` URI，Pandoc 仍会读取文件，Writer 会省略对应属性。`parse -o` 和完整快照保留输入的元数据。

## 在插件中复用 Markdown 解析能力

根据手头的输入和需要的输出选择入口。

| 任务 | API |
| --- | --- |
| 只使用组合解析器 | 用 `from typeast import RenderPipeline` 和 `from typeast.builtins import composable_markdown` 导入后，创建 `RenderPipeline(composable_markdown)`，无需注册默认规则。 |
| 遍历已有 AST 的节点内容 | 用 `from typeast import nodes` 导入后遍历 `nodes(tree, "Header")`。需要完整节点时，从 `typeast` 导入 `select`，调用 `select(tree, "Header")`。 |
| 读取一段 Markdown 字符串 | `typeast.builtins.parse_markdown(text, directory)` 返回 Pandoc 文档，并转换支持的 HTML。资源目录可以不存在，片段中的相对引用保留原有基准。它不会加载模板，所以 `.compose` 链接仍是 `Link`。 |
| 在插件中调用 Pandoc | `from typeast import pandoc` 后，调用 `pandoc(args, source_dir, data)`。`source_dir` 是工作目录，`data` 和返回值均为字节串。默认将警告视为失败，允许警告时传入 `fail_on_warnings=False`。 |
| 查找节点的作用域 | `typeast.read_source(source, tree).select("Image, Link")` 为每个匹配项提供 `node`、`path` 和 `meta`。省略 `tree` 时只读取一次 Markdown 正文，提供已有树时完全跳过 Pandoc。 |
| 仅读取入口参数 | `loader = ParameterLoader(defaults="defaults.yml")` 后调用 `source = loader.load(path)`。省略 `defaults` 即可独立检查文件。`source.profile` 和 `source.parser` 分别保存选中的 profile 和显式指定的解析器。 |
| 读取子模板参数 | `loader.load_child(child_path, profile=source.profile)` 沿用入口已选的 profile，不套用入口默认配置，也不安排子模板的构建队列。 |
| 校验已解析的参数 | `engine.validate_parameters(source)` 接受 `LoadedSource` 并执行已注册的参数检查，不重读文件、不执行 Parser、不启动 Pandoc。要单独检查 `view.parameters` 中的一条声明，可调用 `engine.validate_parameters(path, params)`。 |
| 读取所有局部声明 | `typeast.read_source(source).parameters` 按顺序返回入口和局部 Div 的 `(路径, 参数字典)`。传入 `LoadedSource` 可复用参数，调用 `read_source(source, tree)` 还可跳过正文解析。静态读取保留参数块和组合链接，不执行构建回调。 |
| 解析整份原稿 | 用 `engine.parse(path)` 加载入口并调用选中的解析器，查看组合后的块。 |
| 在自定义解析器里解析一个子模板 | 先调用 `child = ctx.load_template("parts/method.md")`，再调用 `ctx.parse(child)`。子模板使用自己的解析器，自己的构建队列不会执行。 |
| 按清单组合多个章节 | 从 `typeast.builtins` 导入 `assemble`，在解析器里返回 `assemble(ctx, children)`。它保留子模板的局部作用域和资源路径。详见[自定义清单](compose.zh-CN.md#自定义清单)。 |
| 检查或修改组合后的全部块 | 注册 `@hook.post_parse` Hook，通过 `ctx.ast["blocks"]` 访问全文。其他解析器生成的 AST 同样适用。 |

### 在插件中使用 `toolkit`

用 `from typeast import toolkit` 导入无状态的辅助对象。读取插件参数后，用第二个参数标明出错的字段。

| 任务 | 示例 |
| --- | --- |
| 校验开关和标签 | `toolkit.bool(value, "note.enabled")` 只接受布尔值。`toolkit.text(value, "note.label", nonempty=True)` 接受非空白文本或数字。 |
| 校验配置结构 | `toolkit.mapping(options, "note", keys={"label", "tags"})` 校验字典及允许的键。`toolkit.list(tags, "note.tags")` 校验列表，元素由插件逐项检查。 |
| 合并元数据 | `toolkit.merge_metadata(defaults, overrides)` 递归合并字典，列表整体替换。 |
| 读取模板或插件自带资源 | 在 Parser 和 `pre-parse` 中用 `toolkit.resource_path(ctx.template.path, "plot.png")`。插件自带资源改用 `__file__` 作第一个参数。 |
| 在整棵 AST 上处理资源 | `post-parse` 和 `pre-render` 使用入口目录 `ctx.resource_base / "figures/plot.png"`。在 `post-parse` 保留相对引用，便于在其他工作区恢复。 |
| 在 Renderer 规则中新增本地图片 | 用 `path = toolkit.resource_path(ctx.path, "plot.png")` 相对于匹配节点的源文件解析，再用 `toolkit.image_target(path)` 为 `Image` 节点编码绝对路径。 |

插件负责临时资源的创建和清理。需要时可在 `pre-render` 重新生成文件，并保留到 Writer 读取完毕。Typeast 不会替插件保留临时文件或重定向失效路径。

用 `toolkit.plain` 提取标题中的文字，保留 AST 中的强调等格式。要写入 Pandoc 元数据，用 `toolkit.to_meta` 编码，读取时用 `toolkit.from_meta` 解码。下面的示例输出 `Field notes`。

```python
from pathlib import Path

from typeast import toolkit
from typeast.builtins import parse_markdown

tree = parse_markdown("# Field *notes*", Path.cwd())
title = toolkit.plain(tree["blocks"][0])
tree["meta"]["title"] = toolkit.to_meta(title)
print(toolkit.from_meta(tree["meta"]["title"]))
```

自定义解析器已有 Pandoc 块时，可以直接 `return ctx.document(blocks=blocks)`。创建空文档使用 `ctx.document()`。本次解析中，普通子模板和联合读取都能为后续的 `ctx.document()` 调用提供 Pandoc API 版本。

自定义 `@parser` 应返回完整的 Pandoc 文档，元数据使用带类型标记的 Pandoc 节点。`build`、`parser`、`classes` 等控制字段保留在模板上。运行 `typeast inspect renderer --builtins` 可以查看可用的内置规则。使用 `typeast inspect renderer write::table-header --lang zh-CN` 查询表头规则。名称唯一时可省略类型，跨类型重名时 `ambiguous_rule` 会列出完整标识。

## 常见问题

Typeast 按行读取 Pandoc 错误消息，优先使用 UTF-8，只有解码失败的行才使用系统编码。两种编码都能解码时采用 UTF-8。组合解析和 DOCX 转换使用同一规则。`pandoc()` 的输入与返回值仍为字节串。

| 现象 | 检查方法 |
| --- | --- |
| 参数加载失败 | 查看 `path` 指向的文件或包内 YAML。若找不到目标，检查声明该引用的 `include` 或 `include[i]`。profile 内的选项错误会给出 `profiles.<name>.build.<key>` 等字段路径。 |
| `invalid_parser_result` 指向 `pandoc-api-version` | 查看诊断中的解析器和文件。组合子模板与联合读取结果的 API 版本号前两项必须相同。已有原生块时用 `ctx.document()`，输入不兼容时请重新生成。 |
| 章节仍是一个链接 | 使用 `[标题](chapter.md){.compose}`。链接文字方便阅读原稿，实际标题写在子模板中。 |
| 组合位置不合法 | 链接应独立成段，前后留空行，可放在文档顶层或 Div 内。列表、引用块和表格单元格中不能放组合链接。 |
| 路径或属性不合法 | 使用不含协议、查询参数和片段的相对 `.md` 路径。花括号中只写 `.compose` 和可选的实例 `#id`。 |
| 锚点有歧义 | 给不同对象分配唯一的 ID。同时检查实例 ID 和文件内部的 ID。 |
| 引用没有编号 | 先用 `engine.parse()` 查看目标节点，再检查入口的 `post-parse` 队列，以及[编号引用](numbered-references.zh-CN.md)要求的目标结构。 |
