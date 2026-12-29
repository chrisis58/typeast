# 渲染管线与核心架构

Typeast 将 **Markdown** 解析成 **Pandoc 抽象语法树（AST）**，再生成可编辑的 **DOCX**。作者可以直接写普通 Markdown，只给少数需要特殊处理的节点添加 ID 和类名。插件提供作用于这些节点的规则。

## 五阶段构建管线 {#five-stage-pipeline}

![解析器将 Markdown 转成 Pandoc AST。Transform、Write 和 Layout 规则生成 DOCX，解析和渲染前后均可接入 Hook。](/images/pipeline.zh-CN.svg)

无边框图元表示数据，实线框表示构建阶段，虚线框按输入类型归纳[生命周期 Hook](./lifecycle-and-hooks)。选择器决定规则作用于哪些节点，入口的 `build` 配置决定调用哪些 Hook。

三个命令共用[单一构建生命周期](../guide/what-is-typeast#single-build-lifecycle)。选择所需的终止阶段即可。每次调用只执行一次前面的阶段，配置和诊断规则保持一致。

| 阶段 | 处理过程 | 命令边界 |
| --- | --- | --- |
| **INIT** | 读取 `[tool.typeast]`、定位入口、检查 Pandoc，加载内置扩展，再按声明顺序加载插件。 | 三个命令均继续。 |
| **LOAD** | 合并工作区默认配置、YAML 引用、前置元数据、profile 和覆盖值。确定输出设置，核对队列中 Hook 的名称和所属阶段。 | 三个命令均继续。 |
| **PARSE** | 执行 `pre-parse`，解析入口及其子文稿，对完整 AST 执行 `post-parse`，检查 AST 结构并校验来源参数。 | `typeast parse` 在匹配规则前结束。仅在指定 `-o` 时写出 [Pandoc JSON 文件](../reference/cli#parse-output)。 |
| **RENDER** | 执行 `pre-render`、校验变更的参数，执行 Transform 和延迟回调。根据最终 AST 匹配 Write 与 Layout。Pandoc 处理引文并生成 DOCX。应用样式、执行 Write、建立物理节、执行 Layout，最后调用 `post-render`。 | `typeast render` 写出中间 DOCX。 |
| **PUBLISH** | 执行 `pre-publish`，在输出锁保护下发布 DOCX 和报告，再把实际路径传给 `post-publish`。 | `typeast publish` 完成发布。 |

`inspect pipeline` 复用截至 `post-parse` 的步骤，再预览规则匹配。[`--final`](../reference/cli#inspection-diagnostics) 继续执行 AST 回调，规划 Write 和 Layout。两种模式都在 `coverage.executed` 中记录已完成的步骤，将 DOCX 操作留在 `coverage.planned` 中。只有预览会把潜在的匹配冲突视为警告。检查会汇总相互独立的问题，在下一步依赖无效输入时停止。构建直接在实际使用的 AST 上选择规则，遇到首个错误即停止。

加载模板时，Typeast 直接识别文件开头的 YAML。解析正文时，[内置解析器](/zh-CN/builtins/composable-markdown)负责 Markdown 方言、HTML 转换和多文件联合解析。工作区在 INIT 检查 Pandoc 的可用性，写出 DOCX 也需要 Pandoc。

## 选择合适的扩展点

| 任务 | 接口 |
| --- | --- |
| 读取其他格式的输入 | `@parser` 返回 Pandoc 文档。 |
| 统计标题、插入正文、添加样式属性 | `@renderer.transform` 处理匹配的 AST 节点。 |
| 设置原生 Word 表格或一组段落 | `@renderer.write` 在格式转换后接收对应的 DOCX 对象。 |
| 单独为一章分节 | 用 [`.section`](/zh-CN/builtins/section) 或在 Transform 中调用 `ctx.section.mark()`。Writer 在 Write 之后完成分节。 |
| 设置页眉、页码或页边距 | `@renderer.layout` 接收物理节。 |
| 全文扫描、差异审阅、导出 PDF | 在合适的边界接入[生命周期 Hook](./lifecycle-and-hooks)。 |

## 制作读书卡片 {#reading-card}

在已安装 Typeast 的空目录运行下列示例，得到 `card.md` 和 `card.docx`。

```python
from pathlib import Path
from docx.shared import RGBColor
from typeast import LayoutTarget, RenderEngine, render_docx, renderer

@renderer.transform(":root")
def add_label(ctx):
    label = {"t": "Para", "c": [{"t": "Str", "c": "本周共读"}]}
    ctx.node["blocks"].insert(0, {"t": "Div", "c": [["", ["label"], []], [label]]})

@renderer.write("Div.label > Para")
def color_label(ctx):
    for run in ctx.native.runs:
        run.bold = True
        run.font.color.rgb = RGBColor.from_string("174B67")

@renderer.layout(":root", writes=LayoutTarget.HEADER)
def club(ctx):
    ctx.section.header.paragraphs[0].text = "读书会"

source = Path("card.md")
source.write_text("**沙丘**", encoding="utf-8")
engine = RenderEngine(add_label, color_label, club)
Path("card.docx").write_bytes(render_docx(source, engine=engine))
```

Pandoc 将书名读成包含粗体文字的段落。第一条规则插入提示语，第二条规则在最终 AST 上匹配这个**新增的段落**，修改 Word 中的文字样式。最后一条规则设置页眉。书名保留原来的粗体格式。

在工作区复用时，把这些函数放入[插件](./plugin-tutorial)，并在 `install(engine)` 中注册。作用域、优先级与去重规则见[渲染器](./renderer)。

## Parser 输出 {#parser-output}

[Composable Markdown 解析器](/zh-CN/builtins/composable-markdown)解析 `.compose` 链接并检查环路。Markdown 原稿交由 Pandoc 联合读取，支持跨文件脚注和链接定义。其他解析器返回的子树插入对应位置。

```python
from typeast import RenderEngine

tree = RenderEngine().parse("card.md")
print(tree["blocks"])
```

`RenderEngine.parse()` 返回 `post-parse` 之前的树。需要工作区默认配置和本地插件时，使用 [`WorkspaceEngine.parse()`](../reference/python-api#workspace-parse)。[`typeast.workspace.parse()`](../reference/python-api#parsed-tree) 执行完整的 PARSE 阶段，返回带来源和作用域的内存 AST。CLI 仅在请求导出时将其编码为 Pandoc JSON。

### 从 PARSE 到 RENDER {#parse-to-render}

工作区把 [`ParsedDocument`](../reference/python-api#restore-parse) 交给 RENDER。可编辑的树已经包含 `post-parse` 的修改。文档保留入口、输入版本、原生元数据和每次插入的作用域声明。LOAD 将已选 profile、待执行的队列、输出设置和显式覆盖的 Renderer 参数命名空间标识冻结为独立计划。正常构建复用当前作用域索引，无需编码 JSON。

快照将 `typeast.plan` 与 `pandoc` 分开保存。序列化和渲染都会对照计划检查入口设置，并要求每个内容节点只出现在一个位置。这样可以在 JSON 将共享子树展开成多个副本前发现问题。

Python 传入保存过的解析结果时，INIT 加载宿主工作区的配置和扩展。RENDER 在独立副本上重建索引、校验来源声明、绑定待执行的 Hook，随后沿用同一条 `pre-render`、Transform、延迟回调、Writer、Write、Layout 和 `post-render` 执行路径。跳过 LOAD、Parser 和已经完成的 Hook。详见[跨阶段数据传递原则](../guide/what-is-typeast#phase-data)。

## 子包分层 {#package-architecture}

按任务选择[公开导入路径](../reference/python-api#public-imports)。插件使用公开路径后，无需跟随内部实现位置的调整而修改导入。

- `typeast` 导出通用 API。无状态的 [`toolkit`](../reference/python-api#toolkit) 提供元数据、文本和资源路径工具。独立调用时按需选择默认实现，创建 `RenderEngine()` 时注册内置解析器、规则和渲染阶段的 Hook。
- `typeast.engine` 实现核心管线、选择器调度、分节规划和 DOCX 写出。它不从根包 API、内置扩展或工作区导入实现。
- `typeast.builtins` 通过与插件相同的注册机制提供具体扩展。自定义管线也可以只选用 `composable_markdown`。
- `typeast.workspace` 负责发现插件、注册输入提供器和发布 Hook、生成报告并管理输出锁。创建 `WorkspaceEngine` 时才加载默认扩展。用 `typeast.workspace.parse()` 解析普通 Markdown 原稿时，无需加载 DOCX Writer。

快速查询时可将已有 AST 传给 `read_source(source, tree)`。给 `RenderPipeline` 注册自定义解析器后，调用 `parse()` 也无需加载默认扩展。将该管线传给 `render_docx(..., engine=pipeline)` 时，Writer 沿用已经注册的扩展。
