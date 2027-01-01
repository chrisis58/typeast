# Python API 参考

## 公开导入路径 {#public-imports}

按任务选择导入入口。每个包通过 `__all__` 列出公开名称。

| 任务 | 导入示例 |
| --- | --- |
| 编写插件、查询 AST 或独立渲染文稿 | `from typeast import RenderEngine, TransformContext, hook, nodes, renderer` |
| [校验参数、提取文字或定位资源](#toolkit) | `from typeast import toolkit` |
| [调用与引擎相同的 Pandoc](#pandoc) | `from typeast import pandoc` |
| 复用内置 Markdown 读取器或比较 DOCX | `from typeast.builtins import parse_markdown, compare_docx` |
| 加载项目配置或发布文稿 | `from typeast.workspace import WorkspaceEngine, publish` |
| [保存解析结果并恢复渲染](#restore-parse) | `from typeast.workspace import ParsedDocument, parse, render_bytes` |

导入 `typeast` 即可使用扩展契约，此时无需加载默认扩展、工作区或 DOCX Writer。需要加载项目配置或自行注册扩展时，参见[如何选择管线](../extending/architecture#package-architecture)。

## 按返回结果选择入口 {#entry-points}

项目使用 `pyproject.toml` 配置时，优先调用 `typeast.workspace`。需要直接查看某个阶段的 AST 时，可以使用底层引擎方法。

| 调用 | 执行终点 | 返回结果 |
| --- | --- | --- |
| `engine.parse(path)` | Parser 完成，尚未运行 AST Hook | Pandoc 字典 |
| `workspace.parse(path)` | Post-parse Hook 与参数校验完成 | `ParsedDocument` |
| `engine.render(path)` | Transform 和延迟操作完成 | 变换后的 AST |
| `render_docx(path, engine=engine)` | 原生 DOCX 写出与包校验完成 | `bytes` |
| `workspace.render(source)` | Post-render Hook 完成，写出中间稿 | `Path` |
| `workspace.render_bytes(source)` | 在内存中执行到 Post-render Hook 结束 | `bytes` |
| `workspace.publish(path)` | 完成发布、报告和发布后操作 | 成品 DOCX 的实际 `Path` |

安装的 wheel 提供这些调用的类型标注。当 `tree` 是 `ParsedDocument` 时，类型检查器能识别 `publish(tree)` 或 `render_bytes(tree, profile="draft")` 等错误调用。在解析时选择 profile、输入来源、配置、覆盖参数和跳过的 Hook。恢复渲染时可以传 `progress=`，`render()` 还可以指定 `output=`。发布请传入入口文件路径。

`inspect_pipeline()` 和 `inspect_extensions()` 返回普通字典，提供字段类型提示。例如 `plan["coverage"]["executed"]` 是阶段名称列表。只有最终检查包含 `transforms` 和 `sections`，使用前请确认可选字段存在。

## 工作区 API（`typeast.workspace`）

下面的示例演示几种独立操作。只有 `render_bytes(tree)` 会复用首次解析的结果。每次 `inspect_pipeline(source, ...)` 和 `publish(source, ...)` 都会重新读取入口。只需要成品时，直接调用 `publish` 即可。

```python
from typeast.workspace import (
    init_workspace,
    inspect_extensions,
    inspect_pipeline,
    parse,
    publish,
    render_bytes,
)

# 在空的项目目录中运行一次
workspace_dir = init_workspace(".", lang="zh-CN")
source = workspace_dir / "manuscript/main.md"
config = workspace_dir / "pyproject.toml"

# 构建至 post-parse，并校验参数
tree = parse(source)
print(len(tree["blocks"]))

# 获取管线执行计划（不生成 DOCX）
plan = inspect_pipeline(source, explain="Table")

# 执行 AST 回调并检查最终的 Write 与 Layout 匹配
final_plan = inspect_pipeline(source, final=True, explain="Table")

# 查询扩展元数据与包内双语帮助
detail = inspect_extensions("renderer", name="write::table-header", lang="zh-CN", config=config)["detail"]
print(detail["identifier"])

# 在内存中渲染到 post-render（不写文件与报告）
docx_bytes = render_bytes(tree)

# 完整发布并接收同步进度消息
output_path = publish(
    source,
    progress=lambda message: print(message),
)
```

### 核心函数

`init_workspace(".")` 在当前目录或指定的 `output_dir` 中创建工作区，返回工作区路径。处理文档的函数都要求传入 `source`，如 `workspace_dir / "manuscript/main.md"`。可用 `config` 指定 TOML 配置。`inspect_extensions` 只查询扩展，无需模板。

- **`init_workspace(project_slug=None, *, output_dir=".", starter=None, lang=None, no_input=None, overwrite=False)`** — 使用随包分发的 Cookiecutter 模板初始化工作区，并返回绝对 `Path`。传入 `"."` 时，已有 `pyproject.toml` 会保留原配置并追加 `[tool.typeast]`。已有该表时即使指定 `overwrite=True` 也会报错。`starter` 可选 `"manuscript"`（默认）、`"plugin"` 和 `"combined"`。独立插件不生成原稿，可用 `inspect_extensions` 查看注册结果。
- **`parse(source, *, config=None, progress=None, profile=None, overrides=None, input=None, skip_hooks=())`** 执行至 `post-parse` 并完成参数校验，返回 [`ParsedDocument`](#restore-parse)。它是保留[内存 AST](#parsed-tree) 的 `dict` 子类。解析在规则匹配前结束，不写出文件。
- **`render(source, *, output=None, config=None, profile=None, overrides=None, progress=None, input=None, skip_hooks=())`** 接收源文件路径或 `ParsedDocument`，执行到 `post-render`，将中间 DOCX 写到未占用的路径。
- **`render_bytes(source, *, config=None, profile=None, overrides=None, progress=None, input=None, skip_hooks=())`** 接收源文件路径或 `ParsedDocument`，返回 `post-render` 后的 DOCX 字节。它会检查构建设置，跳过发布队列中的 Hook 查找，不写出 DOCX 文件或报告。
- **`publish(source, *, output=None, config=None, progress=None, profile=None, overrides=None, input=None, skip_hooks=(), keep_intermediate=False)`** — 执行完整发布管线，写出 DOCX 与 `.build.json`，运行 `post-publish` 动作，并返回实际输出的 `Path`。设置 `keep_intermediate=True` 可保留 `pre-publish` 前的中间稿。
- `inspect_pipeline(source, *, explain=None, final=False, config=None, profile=None, overrides=None, output=None, input=None, skip_hooks=())` 默认预览 `post-parse` 后的匹配。`final=True` 还会执行 `pre-render`、Transform 和 `defer`，插件可能有副作用。`plan["transforms"]` 汇总实际调用，`plan["sections"]` 列出最终树上保留的 [`ctx.section.mark()` 请求](/zh-CN/builtins/section)，`plan["rules"]` 是最终 Write 和 Layout 计划。指定 `explain` 后，比较 `plan["explain_post_parse"]` 和 `plan["explain"]` 即可追踪同一节点。详见[查询字段](./cli#inspect-final)。
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, compact=True, lang="en")`** — 查询扩展目录和包内帮助。用 `inspect_extensions("renderer")["renderer"]` 列出三个阶段的声明。总览查询传 `compact=False` 可获取完整注册信息。按名称查询 Renderer 时，用 `detail = result["detail"]` 取出详情，再读 `detail["stage"]` 获取所属阶段。可以传入 `name="write::keep-together"` 等完整标识，也可使用无歧义的短名。查询 Renderer 时，`detail["identifier"]` 始终返回完整标识。详见[查询规则](./cli#renderer-identifiers)。
- `typeast.workspace` 导出的 `configure_pandoc()` 检查选中的 Pandoc 版本（要求 3.7 或更高版本），返回版本信息的第一行。

传入源路径时，`input=None` 和 `input="filesystem"` 都用 [`filesystem`](../builtins/filesystem) 直接读取宿主文件。其他提供器可接受选择值，例如 `input="git::HEAD"`。`parse()` 返回的 `doc.provider` 标明来源，`doc.identity` 仅在提供器固定版本时有值。`pre-publish` 可以通过 `ctx.input.original` 定位宿主，通过 `ctx.input.is_relocated` 判断是否切换了目录。详见[输入提供器](../extending/metadata-and-cli#input-providers)。

### 读取管线检查结果 {#inspection-diagnostics}

`inspect_pipeline()` 成功时直接返回计划。`ok`、`command`、`schema_version` 和 `diagnostics` 由 CLI 输出 JSON 时添加。`warnings` 列表以字典形式给出可能的冲突。要核实实际匹配，传入 `final=True`。[阶段记录](./cli#inspection-diagnostics)区分已完成与仅规划的步骤，已完成的队列可以为空。

失败时捕获第一个 `DiagnosticError`。它的 `related` 元组保存其他相互独立的错误，`warnings` 保存预览冲突和实际执行的回调发出的警告。每一项都是 `DiagnosticError`，可分别调用 `as_dict()`。`error.coverage` 记录检查失败前已完成的步骤。即使输入清理失败，`error.coverage["executed"]` 和 `error.warnings` 仍会反映本次检查的结果。如果在执行前的准备工作中失败，它可能为 `None`。

```python
from typeast import DiagnosticError
from typeast.workspace import inspect_pipeline

try:
    plan = inspect_pipeline("manuscript/main.md", explain="Table")
except DiagnosticError as error:
    for issue in (error, *error.related):
        print(issue.code, issue.path, issue.field)
    for warning in error.warnings:
        print(warning.code, warning.match)
    raise
else:
    print(plan["coverage"]["executed"], plan["coverage"]["planned"])
    for warning in plan["warnings"]:
        print(warning["code"], warning["match"])
```

### 扩展参数与文档输入

在 `build.pre-publish` 已安排 `git-review` 的前提下，用 `overrides={"params": {"hook": {"git-review": {"base": "HEAD~1"}}}}` 设置 Hook 参数，用 `input="git::HEAD"` 选择目标版本。若要跳过该 Hook，使用 `skip_hooks={"git-review"}` 并省略相应的参数覆盖。选择输入与发布队列彼此独立。`inspect_extensions("inputs", name="git")` 可查询输入提供器。

从 `typeast` 导入 `Metadata`、`CliOption`、`BuildInput` 和 `input_provider`。解析器、Renderer 和生命周期 Hook 的上下文都用 `ctx.meta` 读取普通字段，用 `ctx.meta.param("key")` 读取专用参数，用 `ctx.meta.inject("key", default=None)` 读取继承值。完整示例见[扩展指南](../extending/metadata-and-cli)。

### 查看输入错误 {#input-errors}

捕获 `DiagnosticError` 后，可同时定位版本和文件。普通工作树文件的 `error.input` 为 `None`。可直接读取[输入字段](./build-report#input-diagnostics)，也可以调用 `error.as_dict()`。

```python
from typeast import DiagnosticError
from typeast.workspace import parse

try:
    parse("manuscript/main.md", input="git::HEAD~1")
except DiagnosticError as error:
    source = error.input or {}
    revision = source.get("identity", source.get("selector"))
    print(source.get("provider"), revision, error.path, error.code)
    raise
```

捕获 `publish()` 的错误时，`source.get("role") == "baseline"` 表示 Git 审阅基线出错。继续查看 `error.stage`、`error.extension` 和 `error.match` 可定位实际失败的操作。Renderer 回调出错时，`error.extension` 是完整标识。插件加载或初始化失败时，可从 `error.__cause__` 读取原始异常。Python 语法错误可通过 `error.path`、`error.line` 和 `error.column` 定位。

### 查询 post-parse 后的树 {#parsed-tree}

使用 `typeast.workspace.parse()` 查看下一阶段将接收的内容。在生成的原稿工作区运行以下示例，可以定位每个标题来自哪个文件。

```python
from typeast import read_source, toolkit
from typeast.workspace import parse

source = "manuscript/main.md"
tree = parse(source, overrides={"title": "Review"})
view = read_source(source, tree)

print(tree["meta"]["title"])
for heading in view.select("Header"):
    print(heading.path, toolkit.plain(heading.node["c"][2]))
```

- `tree["blocks"]` 包含组合后的 Pandoc 节点和 `post-parse` Hook 所做的改动。`tree["pandoc-api-version"]` 表示 AST 版本。`tree["meta"]` 保存 Python 值，例如普通标题是字符串。
- 对同一入口调用 `read_source(source, tree)` 时，直接复用已解析的根作用域，包括工作区默认配置、生效的 profile、运行时覆盖和 Hook 所做的修改，无需重新读取入口或 YAML。每次组合插入都保留自己的来源和局部参数。使用 `input="git::HEAD"` 时，临时快照关闭后，来源路径指向原工作区中的对应位置。
- 在 `post-parse` 或 `pre-render` 中，直接用 [`ctx.view`](../extending/lifecycle-and-hooks#phase-example) 查询本次回调的 `SourceView`。`ctx.view.select("Div.chapter")` 会同时返回匹配节点及其作用域信息，无需调用 `read_source()`。
- 传入 `LoadedSource` 或显式指定 `engine=`、`profile=`、`overrides=` 时，静态查询使用单独指定的根配置。局部参数的查询方式见[来源参数](#source-parameters)。

其他工具需要标准 Pandoc 文档时，运行 [`typeast parse manuscript/main.md -o output/main.ast.json`](./cli#parse-output)，输出路径必须尚未占用。导出时会把文档元数据编码为 Pandoc 的 `Meta*` 值，省去 Typeast 控制字段和作用域信息。直接调用 `json.dumps(tree)` 会跳过元数据转换，并丢失内存中的关联。

### 保存解析结果并继续渲染 {#restore-parse}

在同一进程中，可以把 `doc = parse(source)` 直接交给 `render(doc)` 或 `render_bytes(doc)`。每次渲染都使用独立副本。Transform 和延迟回调的修改不会影响下次使用 `doc`。

跨进程使用时，显式序列化解析结果。在生成的工作区根目录运行以下示例。

```python
import json
from typeast.workspace import ParsedDocument, parse, render_bytes

doc = parse("manuscript/main.md")
payload = doc.to_json()
pandoc_tree = json.loads(payload)["pandoc"]

restored = ParsedDocument.from_json(payload, config="pyproject.toml")
data = render_bytes(restored)
```

`doc.to_json()` 返回 JSON 字符串。保存到文件时使用 UTF-8。`ParsedDocument.from_json(data, *, config="pyproject.toml")` 接受字符串或字节。当前目录或配置文件名不同时，请指定可信的宿主 TOML 路径。快照中的来源路径相对于工作区根目录。Windows 上的来源与工作区需要位于同一盘符下，跨盘路径会在序列化时报告错误。加载 JSON 时不会执行插件。

| JSON 字段 | 保存的内容 |
| --- | --- |
| `pandoc` | 完整的标准 Pandoc 文档。与同一次解析[导出的 Pandoc JSON](./cli#parse-output) 一致。ID、class、属性、行内格式和正文块都保留在这里。 |
| `typeast` | 来源路径、选定的输入版本、作用域声明、带类型的参数、构建计划、插件声明的文件和资源指纹。快照格式版本 `typeast.schema_version` 为 `5`。 |

交给 Pandoc 时只取 `pandoc`。用 Typeast 恢复时请保留两部分。每个 Div 按文档顺序对应一个作用域位置，没有声明参数的普通 Div 对应空值。重复插入同一文件也会分别记录。单独调整导出后节点的顺序可能破坏对应关系。直接执行 `json.dumps(doc)` 会丢失作用域信息。

`typeast.input` 始终是对象。本地输入为 `{"provider":"filesystem","identity":null,"selector":null}`。`from_json()` 只恢复数据。渲染快照或补记新增资源指纹时，工作区用 `provider` 和 `selector` 重新打开输入。仅在保存了 `identity` 时核对版本。提供器重新提供配置和资源。即使目录已改变，也可用已有 AST 渲染，无须再次读取 Markdown 原稿。快照不保存临时根目录。

**升级后重新生成快照**

如果 `ParsedDocument.from_json()` 拒绝旧快照，`typeast.schema_version` 对应的 `invalid_parsed_document` 诊断会列出所需版本和实际版本。请[从源文件重新生成快照](../contributing/design-principles#snapshot-lifecycle)。用原来的源文件版本和构建参数调用 `parse()`。若曾在内存中修改 AST，请重新应用这些改动，再将 `doc.to_json()` 返回的字符串以 UTF-8 编码保存。仅修改版本号无法补齐缺失的字段或资源指纹。

**编辑解析结果**

保存或渲染前，可以修改 `doc["meta"]["title"]` 等普通字段和 `doc["blocks"]` 中的正文。重复插入一段内容时，请用 `copy.deepcopy(block)` 创建副本。浅复制仍可能共享行内节点。两个位置复用同一个内容节点时，`to_json()` 和渲染都会在第二次出现的来源处报告 `ambiguous_node`。独立节点的文字可以相同。

LOAD 冻结已选 profile、待执行的 Hook 队列、输出设置和显式覆盖的 Renderer 参数命名空间标识。快照把这些信息统一保存在 `typeast.plan`。如果 `doc["meta"]` 中有 `build`，它是剩余设置的独立副本。增删或改写其中的设置，包括原地修改队列，都会在保存或渲染时触发 `frozen_entry_config`。要更改计划，请重新解析源文件。仅本次更换输出路径时，可调用 `render(doc, output="proof.docx")`。

**核对本地资源**

`typeast.workspace.parse()` 在 `post-parse` 结束后、关闭输入目录前计算 SHA-256 指纹。范围包括富文本元数据和正文中的本地 `Image`，以及 `docx.reference-doc`、`bibliography`、`csl` 和 `citation-abbreviations`。Typeast 跳过普通超链接、远程 URL、网络共享路径和 data URI，也不会猜测插件参数里哪些值是文件名。CLI `parse -o` 只导出标准 Pandoc AST。直接从源文件构建时跳过指纹计算。

若插件还会读取其他本地文件，在 `pre-parse`、Parser 或 `post-parse` 中调用 [`ctx.resources.add(path, *, relative_to=None, field="resources")`](../extending/lifecycle-and-hooks#snapshot-dependencies)。在 `post-parse` 中，`ctx.resources.add("values.csv", relative_to=hit.path, field="data_file")` 声明与匹配节点的来源文件同目录的输入。`field` 标明声明出错时要检查的参数。声明只记录路径，所有插件和 AST 共用一次指纹采集。

Typeast 先去掉本地图片地址和 `file:` URI 的查询参数与片段，再对文件名解码一次。`svg-rasterize` Hook 以 `ctx.resource_base` 为基准解析相对地址。元数据中的普通路径按字面读取，例如 `"base #1.docx"` 和 `"data%20set.bib"`。详见[本地文件名](./docx-options#local-files)。

请在内存中编辑文档，再调用 `doc.to_json()`。保存成功后，快照和内存文档使用同一份指纹基线。

| 编辑操作 | 保存时的处理 |
| --- | --- |
| 保留、重排或重复引用 | 沿用原指纹，即使磁盘上的文件已经变化。 |
| 删除最后一处 AST 引用 | 若插件仍声明该文件，保留指纹。否则直接移除指纹，无需打开文件。 |
| 新增或替换引用目标 | 每个新文件读取一次。暂时无法读取时发出 Python 警告，下次保存时重试。 |

例如，把 `doc["meta"]["bibliography"]` 从 `"draft.bib"` 改为 `"final.bib"`，保存时会为 `final.bib` 计算指纹。如果路径不变，希望采纳新的文件内容，请重新解析源文件。对于历史输入，新增的相对引用从已锁定的版本读取。输入提供者重新打开的版本不一致时，保存会报告 `input_mismatch`。

每条指纹记录包含小写十六进制的 `sha256` 和字节数 `bytes`。快照不复制文件内容。

- `typeast.dependencies` 列出插件显式声明的路径，按规范化后的路径去重。声明随快照保存，独立于 AST 编辑。重新解析可更新声明。绝对路径会出现在该列表中，分享前请核对。
- `typeast.resources` 按规范化的工作区相对路径保存指纹。用 `ParsedDocument.from_json(data, config="copy/pyproject.toml")` 恢复时，相对引用跟随新工作区。
- `typeast.absolute_resources` 按稳定标识保存绝对路径和本地绝对 `file:` URI 的指纹。换工作区时，这些引用仍指向原文件。每个键是规范化绝对路径的 SHA-256 小写十六进制摘要。计算时采用 `/` 作为分隔符，Windows 上将路径转为小写，再按 UTF-8 编码。值中的 `sha256` 来自文件内容。文件暂时不可读时保留键，值为 `null`。

同一路径及其等价的 `file:` URI 共用一个标识。两个内容相同的不同文件各有自己的标识。调整 JSON 对象键的顺序不会改变对应关系。恢复时，Typeast 从实际引用重新计算标识。缺少或多出标识会触发 `invalid_parsed_document`。

`from_json()` 只校验记录格式，不打开资源。`render(doc)` 和 `render_bytes(doc)` 在 `pre-render` 前核对当前 AST 引用和插件声明的文件。多个引用指向同一路径时只读一次。内容变化时，`resource_changed` 包含 `expected_sha256` 和 `actual_sha256`。文件缺失或不可读时，分别发出 `resource_missing`、`resource_unreadable` 警告。检查后继续使用当前文件渲染，后续 Writer 仍可能因缺少必需文件而失败。

在新工作区恢复本地快照时，DOCX Writer 以迁移后的入口位置解析相对路径。假设入口是 `manuscript/main.md`，图片引用为 `../assets/plot.png`，只要所需配置、插件和 `assets/plot.png` 可用，`render_bytes(doc)` 就能在没有 `manuscript/` 目录的情况下渲染。Pandoc 在独立的临时目录中运行，Writer 不会创建缺失的原稿目录。`pre-render` 仍可用 `typeast.builtins.parse_markdown(text, ctx.resource_base)` 解析内存中的 Markdown 和 HTML 片段。

[临时资源](../contributing/design-principles#temporary-resources)由插件管理。解析后要保留的引用宜使用相对路径。插件若在 `pre-render` 生成新文件，需让它保留到 Writer 读取完毕。

**恢复构建时的约定**

- 在解析时设置 `profile`、`overrides`、`input` 和 `skip_hooks`。恢复渲染时可传 `progress`，写文件时还可指定 `output`。`publish` 接收源文件路径并执行完整生命周期。
- INIT 重新打开输入，从宿主工作区加载扩展。RENDER 重建作用域索引，按保存的名称绑定 Hook。从 `pre-render` 开始，执行到 `post-render`。跳过 LOAD、源文件组合和 `post-parse`。
- 要获得一致的渲染结果，请保持插件、选项、外部资源和工具版本一致。快照不打包图片、样式模板、插件代码或 Python 运行时对象。Git 输入固定到解析时的具体提交，`HEAD` 移动后也会重新打开原提交。普通工作区中的图片仍会从磁盘读取。DOCX 包内的时间戳可能变化。
- 恢复时，输入标识变化会报 `input_mismatch`，再次指定加载选项会报 `invalid_parsed_options`。请先用 `ParsedDocument.from_json()` 恢复对象，再渲染。直接传入普通字典或向 `publish` 传入解析结果会报 `invalid_parsed_document`。
- 只恢复可信数据。解析结果可能包含私有参数和本地资源引用，宿主配置由接收方指定。对不支持的快照版本或无法用 JSON 无损表示的值，Typeast 会给出结构化诊断。仅有标准 Pandoc 文件无法恢复构建。

参见[插件跨阶段数据传递原则](../contributing/design-principles#phase-data)与 [Hook 示例](../extending/lifecycle-and-hooks#phase-example)。

### 使用工作区配置解析入口 {#workspace-parse}

在定义了 `draft` 的工作区根目录运行此示例。`WorkspaceEngine.parse()` 返回 AST Hook 执行前的 Pandoc JSON。工作区函数 `typeast.workspace.parse()` 返回 `post-parse` 和参数校验后的内存树，保留作用域。`inspect_pipeline()` 进一步预览规则匹配，返回构建计划。

```python
from pathlib import Path

from typeast.workspace import WorkspaceEngine, inspect_pipeline

source = Path("manuscript/main.md").resolve()
engine = WorkspaceEngine(Path.cwd(), source)
options = {"build": {"read-only": False}, "title": "Review copy"}
tree = engine.parse(source, profile="draft", overrides=options)
print(tree["blocks"])

assert engine.effective_profile == "draft"
plan = inspect_pipeline(source, profile="draft", overrides=options)
assert plan["profile"] == "draft"
assert plan["output_read_only"] is False
```

`overrides` 接受嵌套字典，遵循与 `--set` 相同的[合并规则](../guide/workspace-and-config#entry-overrides)。`profile=` 优先于 `build.profile`。省略 `profile=` 或传入 `None` 时，沿用引擎的 `engine.build_profile` 或配置中的选择。`engine.effective_profile` 表示本次实际选择，未选择时为 `None`。

要在单次构建中使用[包内预设](../guide/workspace-and-config#package-presets)，在 `overrides` 中传入 `include`。工作区 API 会加载项目中启用的插件。单独调用 `Template.load(path)` 时可引用本地文件和 `typeast` 自带的 YAML。

```python
plan = inspect_pipeline(
    source,
    overrides={"include": "typeast::presets/review.yml::profiles.review"},
    profile="review",
)
print(plan["queues"]["pre-publish"])
```

`profile=` 可以是名称，也可以是选择函数。引擎合并默认值、引入的 YAML、入口和 `overrides` 中的 profile 定义后，调用选择函数一次，传入可用名称组成的 `frozenset[str]`。返回名称时，引擎严格校验其是否存在。返回 `None` 时，强制使用基础配置，即使 `build.profile` 指定了默认值。其余覆盖参数仍然生效。

```python
from typeast.workspace import render_bytes

data = render_bytes(source, profile=lambda names: "draft" if "draft" in names else None)
```

`RenderEngine.parse()`、`RenderEngine.render()` 和 `render_docx()` 都接受 `profile=` 和 `overrides=`，仅对本次调用生效。[`engine.parse()` 返回的 AST](../extending/architecture#parser-output) 尚未经过 AST Hook。`source_base=` 可指定入口元数据中 `typeast.context.source` 的相对路径基准，默认使用入口所在目录。

## 独立渲染（`typeast`） {#standalone-engine}

独立渲染只需原稿和 Python 环境。`RenderEngine` 读取原稿及其 `include`，不查找工作区的 `pyproject.toml`。`render_docx()` 在返回字节前执行 [DOCX 包校验](../extending/word-and-postprocess#docx-integrity)。需要工作区默认配置、本地插件或 `post-render` Hook 时，使用 `typeast.workspace.render_bytes()` 或 `typeast render`。

```python
from pathlib import Path
from typeast import RenderEngine, render_docx

engine = RenderEngine()
output = Path("example.docx")
data = render_docx("note.md", engine=engine, output_dir=output.parent)
with output.open("xb") as stream:
    stream.write(data)
```

工作区插件在 [`pyproject.toml`](../guide/workspace-and-config#local-plugins) 中声明。单独使用 Python 引擎时，可将装饰后的函数传给构造函数或调用 `engine.register(...)`。

- `RenderEngine(*handlers, progress=None, parameter_loader=None)` 先加载内置解析器、规则和渲染阶段的 Hook，再注册传入的回调。
- `RenderPipeline(*handlers, progress=None, default_parser=None, parameter_loader=None)` 从空注册表开始。两者都可从 `typeast` 导入。
- **`render_docx(source, *, engine=None, output_dir=None, overrides=None, profile=None)`** — 返回 DOCX 字节，并将本地附件链接重算为相对 `output_dir`（默认入口所在目录）。
- `engine.trace` 包含 `.parsers`、`.hooks`、`.rules` 和 `.layouts`。规则按执行顺序记录，布局记录覆盖的物理节。[构建报告](./build-report)将执行记录分到 `renderer.transform`、`renderer.write` 和 `renderer.layout`。
- **`engine.active_style_sets`** — 样式解析后实际激活的样式集名称列表。
- `engine.parse(source)` 返回执行 AST Hook 前的组合 AST。`engine.render(source)` 返回执行 Transform 后的 AST。调用 `render_docx(...)` 时才执行原生 Write 和 Layout 回调。

省略 `engine` 时，`render_docx()` 创建一个 `RenderEngine`。显式传入 `RenderPipeline` 时，直接使用该管线及其解析器和规则。Writer 接收已解析的文稿和调用方选定的管线，不会额外注册默认扩展。

### 从原生节点构造文档 {#parser-document}

在 `@parser` 回调中调用 `ctx.document(blocks=(), *, meta=None)`，可以从已有的 Pandoc 块直接生成文档。例如，把每个非空行当作一段原样显示的代码。

```python
from typeast import ParserContext, parser

@parser("literal-lines")
def literal_lines(ctx: ParserContext) -> dict[str, object]:
    blocks = [
        {"t": "CodeBlock", "c": [["", [], []], line]}
        for line in ctx.template.body.splitlines() if line.strip()
    ]
    return ctx.document(blocks=blocks, meta={"title": {"t": "MetaString", "c": "Log"}})
```

`ctx.document()` 返回空文档。每次调用都会新建版本列表、`blocks` 列表和 `meta` 字典，保留传入的节点对象。重复使用一段内容时，请为每个位置创建独立节点。元数据使用 Pandoc 的带类型标签格式，遵循[解析器元数据合并规则](../extending/lifecycle-and-hooks#parser-metadata)。返回值仍由引擎统一校验。

同一次入口解析中，`ctx.document()` 复用读取器或已通过校验的解析器结果提供的首个 `pandoc-api-version`。管线独立保存这份版本信息。修改返回文档的版本列表不会影响它。下次解析入口时重新开始。

解析器返回的版本号前两项必须相同。例如，`[1, 23]` 与 `[1, 23, 1]` 兼容。任一版本与 `[1, 22, 2, 1]` 混用都会在 PARSE 阶段触发 `invalid_parser_result`。诊断标明解析器、源文件、`pandoc-api-version` 字段和双方的版本。Markdown 读取结果与自定义解析器冲突时，无论读取顺序如何，诊断都指向自定义解析器的结果。Typeast 保留兼容的原始版本号，不转换旧版 AST。

`ctx.document()` 先收集 `blocks`，因此生成器中调用的 `ctx.parse(child)` 也能提供版本。若此时仍未知，管线只探测一次，让当前 Pandoc 读取空的原生块列表。`ctx.document()` 本身不会解析 Markdown。若所有解析器都直接返回完整的 Pandoc JSON，管线只比较这些结果之间的版本，不额外启动 Pandoc 核对本机版本。

### 在插件中调用 Pandoc {#pandoc}

`pandoc(args, source_dir, data=None, *, fail_on_warnings=True) -> bytes` 使用引擎选定的 Pandoc。逐项传入选项和文件路径。`source_dir` 是子进程的工作目录，`data` 是传给标准输入的可选字节串。返回值是标准输出的原始字节。下例将一条 BibLaTeX 文献转成 CSL JSON。

```python
import json
from pathlib import Path
from typeast import pandoc, toolkit

bib = b"@article{sample, title={A sample}, author={Sample, Writer}, date={2020}}"
references = json.loads(pandoc(["-f", "biblatex", "-t", "csljson"], Path.cwd(), bib))
assert references[0]["id"] == "sample"
reference_meta = toolkit.to_meta(references)
```

处理标准 Pandoc JSON 时，将 `reference_meta` 写入 `meta["references"]`，再用 `["-f", "json", "-t", "json", "--citeproc"]` 处理编码为 UTF-8 的 JSON。在 Typeast 的 `post-parse` Hook 中，直接把 Python 列表 `references` 赋给 `ctx.ast["meta"]["references"]`。解析 Markdown 片段请用 `typeast.builtins.parse_markdown`。

默认情况下，Pandoc 警告会导致命令失败。传入 `fail_on_warnings=False` 可以接受警告。Pandoc 退出码非零时抛出带标准错误信息的 `ValueError`。Typeast 按行优先使用 UTF-8 解码，只有解码失败的行才使用系统编码。如果同一串字节在两种编码下都有效，Typeast 仍按 UTF-8 解释，因此部分使用 Windows 本地编码输出的文件名仍可能显示有误。找不到 Pandoc 时会收到诊断码 `pandoc_unavailable`。

DOCX Writer 将转换失败包装为 `DiagnosticError`。检查 `code == "pandoc_conversion_failed"`、`stage == "writer"`，以及可用时的 `pandoc_event`。`path` 指向可确定的章节，否则指向入口。其他转换错误保存在 `error.related`。参见[诊断码](./build-report#writer-events)。

### 不解析正文，单独加载参数 {#source-parameters}

检查配置时，直接使用 `ParameterLoader`。它读取源文件并解析 YAML，无需启动 Pandoc、加载工作区插件或执行构建回调。以下示例可在默认的 `manuscript` 工作区中运行。

```python
from typeast import ParameterLoader, RenderEngine

loader = ParameterLoader(defaults="manuscript/defaults.yml")
source = loader.load("manuscript/main.md", overrides={"title": "Preview"})
print("title" in source.declared, source.params["title"])

child = loader.load_child("manuscript/chapters/overview.md", profile=source.profile)
engine = RenderEngine(parameter_loader=loader)
engine.validate_parameters(source)
engine.validate_parameters(child)
```

示例输出 `False Preview`。检查器可以限制作者在源文件内直接声明某个字段，同时允许共享默认配置提供该字段。`LoadedSource` 将两类值分开保存。

| 属性 | 含义 |
| --- | --- |
| `declared` | 文件直接声明的 YAML 映射，保留显式写下的 `include`、`parser` 和 `profiles`，不含被引用文件的内容或运行时参数。无文件头时为 `{}`。 |
| `params` | 按[配置优先级](../guide/workspace-and-config#配置合并优先级)合并后的有效字段。引用、profile 定义、`build.profile` 和解析器选择已处理。后续 Parser 仍可补充缺失的内容字段。 |
| `path`、`body` | 实际文件的绝对路径和移除文件头后的正文。查询 AST 时，局部 `typeast.context.source` 可改变作用域的来源路径。 |
| `profile`、`parser` | 选中的 profile 和显式指定的解析器。两者均可为 `None`。管线在构建时选择默认解析器并检查注册情况。 |
| `identifier` | 在内存中构造 `Template` 时可指定的标识。 |

`RenderEngine`、`RenderPipeline` 和自定义工作区可共用 `ParameterLoader(*, defaults=None, entry=None, packages=None, profile=None)`。通过 `engine.parameter_loader` 访问当前加载器。内置工作区会提供默认配置路径、所选入口及已启用的插件包。

- `load(path_or_template, *, profile=None, overrides=None)` 将文件作为独立入口。调用时指定的 profile 优先于加载器设置，均可传名称或选择函数。两者均未指定时使用 `build.profile`。选定 profile 后再应用覆盖参数。
- `defaults` 接收 YAML 路径或映射。文件内的相对引用以该文件所在目录为准，映射内的引用以入口目录为准。默认配置顶层的 `parser` 不参与解析器选择，选中的 profile 可以指定解析器。
- 批量检查时，`ParameterLoader()` 只读取每份文件自身的配置。提供 `defaults` 后，所有独立入口都应用默认值。传入 `entry` 可将默认值限定到指定文件，无需根据文件顺序推断入口。
- `load_child(path_or_template, profile=source.profile)` 只应用匹配的局部 profile，忽略入口默认配置和子模板的构建队列。传入已选名称或 `None`，后者使用基础值。子模板不会再次调用选择函数。
- `packages` 将已启用的包名映射到 Python 模块，供[包内 YAML 预设](../guide/workspace-and-config#package-presets)使用。内置 `typeast` 包始终可用。
- 加载 `defaults.yml` 或嵌套引用失败时，`DiagnosticError.path` 指向出错的文件或包内资源。引用目标不存在时，查看声明它的文件和 `field` 中的 `include` 或 `include[i]`。合并后才会校验的字段归属于当前源文件。
- `Template.load(path)` 读取文件头并展开引用。将该模板传给 `load` 即可应用默认值、profile 和覆盖参数，无需重读源文件。对于在内存中构造的 `Template`，输入字段及显式指定的解析器构成直接声明。

### 校验已解析的参数 {#validate-parameters}

`engine.validate_parameters(source)` 接受 `LoadedSource`，成功返回 `None`，失败抛出 `DiagnosticError`。它不重读源文件，不启动 Pandoc，也不改变引擎当前的 profile、队列或构建状态。

静态校验没有选择输入提供器。工作区构建遇到同一错误时还会附上 `input`。默认的 `filesystem` 保留原文件路径、字段和错误码。

- `RenderPipeline` 检查显式指定的 Parser、解析阶段及 `pre-render` 队列、[DOCX 字段名和简单取值](./docx-options)，并执行[已注册的参数检查](../extending/lifecycle-and-hooks#parameter-checks)。已注册的 Layout 可通过 `docx_keys` 扩展字段。Writer 会根据最终实际命中的规则再次核对。
- `RenderEngine` 还会注册内置页码、页眉选项的检查。要使用工作区插件并检查输出设置和其余队列，请使用 `WorkspaceEngine` 及其 `engine.parameter_loader`。
- `engine.validate_parameters(path, params)` 可以检查 `view.parameters` 返回的单条已解析声明。它直接使用给定的来源路径，跳过 Parser 和队列选择。只有文件路径时应先加载参数。

三个构建命令都在 `post-parse` 后校验入口和每次引入的子来源。若 `pre-render` 新增或替换来源、修改来源路径或参数，Typeast 会在 Transform 前校验受影响的来源。未变化的来源不会重复校验。

### 查找节点及其来源文件 {#read-source}

沿用上面的 `source`，调用 `read_source(source)` 即可在正文中查询节点和作用域。传入 `LoadedSource` 时直接复用已选配置，不再接受 `engine`、`profile` 或 `overrides`。已有 Pandoc 文档时，`read_source(source, tree)` 还会跳过正文解析。

```python
from typeast import read_source

view = read_source(source)
for hit in view.select("Image, Link"):
    target = hit.node["c"][2][0]
    chapter = hit.closest("Div.chapter")
    print(hit.path, target, chapter.meta.get("label") if chapter else None)

entry, *local = view.parameters
```

- `view.tree` 是 Pandoc 文档。传入已有的树即可完全跳过 Pandoc。入口字段取自模板，读取过程保留模板和 AST 原样。
- `view.select(selector)` 按文档顺序返回 `SourceMatch` 列表，与 `typeast.select(view.tree, selector)` 共用[选择器语法](../extending/renderer)。`:root` 匹配文档，`*` 匹配其内容节点。一个节点命中多个分支时只返回一次。
- `hit.closest(selector)` 从当前节点开始逐级向上查找，返回最近的 `SourceMatch`，未命中时返回 `None`。例如，`hit.closest("Div.chapter")` 可定位链接所属的章节。结果的 `path`、`meta` 和 `meta_for(...)` 都取自命中位置。查询复用已有的祖先链，不会重新遍历全文。
- `hit.node` 是原节点。`hit.path` 是当前作用域的绝对来源路径，已处理局部 `typeast.context.source`。只有 ID 或类名的普通 Div 沿用外层作用域。请将查询中的树视为只读，修改后重新读取。
- `hit.meta` 提供普通字段，`hit.meta.inject("theme.ink", default=None)` 读取继承值。检查具体规则时，`hit.meta_for("transform", "note").param("level")` 按该规则的命名空间默认值和局部覆盖规则取值。查询不检查注册情况，也不判断规则是否会执行。
- `view.parameters` 按文档顺序返回独立的 `(Path, dict)` 元组。第一项是入口，其后是各处局部声明，重复插入分别保留。视图只在树之外保留入口和局部参数作用域，重复查询无需重新加载 YAML、解析正文或创建渲染节点索引。

也可直接调用 `read_source(source, tree=None, *, engine=None, profile=None, overrides=None)`。传入 `engine` 时使用 `engine.parameter_loader`，保留当前构建状态和执行记录。省略 `tree` 时，内置 Markdown 读取器只解析一次该文件的正文并转换支持的 HTML，不调度注册的解析器、Hook 或规则。开头的 `typeast-params` 块仍是 `CodeBlock`，前置元数据中的 `classes` 不会额外生成容器。`.compose` 保留为链接。即使 `typeast.context.source` 改变了 `hit.path`，组合目标仍相对于实际写有链接的文件解析。

要检查组合结果，可以[查询 post-parse 后的树](#parsed-tree)。查看 AST Hook 执行前的树时，在相同 profile 和覆盖参数下调用 `engine.parse(source.path, ...)`，把返回的内存树和对应的 `LoadedSource` 传给 `read_source(source, tree)`。每次插入都保留独立的作用域。手工构造 AST 时，重复插入带参数的 Div 要用 `deepcopy` 复制节点，复用同一个对象会触发 `ambiguous_node`。

参数声明有误时，接口抛出 `DiagnosticError`。例如，`main.md` 中的外层 Div 将 `typeast.context.source` 设为 `parts/one.md`，内层 Div 在 YAML 参数块里重复声明了已有属性。静态读取和构建都会报告 `invalid_params`，`field` 为 `typeast-params`，`path` 指向 `parts/one.md` 的绝对路径。构建时还可能附带正在执行的扩展名和阶段。解析器和 Hook 也可能在构建时新增或修改声明。

### 独立管线的默认处理器 {#pipeline-defaults}

`RenderEngine` 默认使用 `composable-markdown`。如果只需要这个解析器，可以从 `typeast.builtins` 导入 `composable_markdown`，然后创建 `RenderPipeline(composable_markdown)`。空管线按需注册[选择器规则](../extending/renderer)。

下面的示例在自定义解析器中复用 Markdown 片段读取器，移除草稿，再分别获取标题节点和节点内容。

```python
from typeast import ParserContext, RenderPipeline, TransformContext, nodes, parser, renderer, select
from typeast.builtins import parse_markdown

@parser("source")
def source(ctx: ParserContext) -> dict[str, object]:
    return parse_markdown(ctx.template.body, ctx.template.path.parent)

@renderer.transform("Div.draft")
def omit_drafts(ctx: TransformContext) -> list[dict[str, object]]:
    return []

engine = RenderPipeline(source, omit_drafts, default_parser="source")
tree = engine.render("note.md")
headers = select(tree, "Header")
payloads = list(nodes(tree, "Header"))
```

只注册一个解析器时可省略默认值。注册多个时，设置 `default_parser` 或由文稿指定解析器。未命中规则的节点交由 Pandoc 转换。

`typeast.nodes(tree, kind)` 按文档顺序逐个返回匹配节点的 `c` 值。`Space`、`SoftBreak`、`HorizontalRule` 等没有 `c` 的节点每次返回一个 `None`。例如 `sum(1 for _ in nodes(tree, "Space"))` 可以统计空格节点。

## 扩展装饰器与类型（`typeast`） {#decorators}

从 `typeast` 导入 `renderer` 和 `hook`。两个对象只按用途组织装饰器，不保存状态。每条管线独立管理已注册的回调。

| 用途 | 装饰器 |
| --- | --- |
| 匹配节点或节 | `@renderer.transform`、`@renderer.write`、`@renderer.layout` |
| 在解析前后执行 | `@hook.pre_parse`、`@hook.post_parse` |
| 在渲染前后执行 | `@hook.pre_render`、`@hook.post_render` |
| 在发布前后执行 | `@hook.pre_publish`、`@hook.post_publish` |
| 将选定的源文件解析为 Pandoc AST | `@parser` |
| 为工作区构建打开一组文件 | [`@input_provider`](../extending/metadata-and-cli#input-providers) |

从 `typeast` 导入 `BuildInput`、`input_provider` 和 `PrePublishContext`。只有 `WorkspaceEngine` 接收输入提供器。独立渲染时，直接把选定的源文件交给 `RenderEngine` 或 `RenderPipeline`。

各装饰器都返回原始可调用对象，包括[编译后的回调](../extending/lifecycle-and-hooks#compiled-plugins)。对象必须允许写入声明属性，且只能声明一个扩展。在类中装饰方法，再注册实例上的绑定方法。Renderer 回调缺少 `__name__` 时必须传入 `name=`。无法读取签名时，`inspect --json` 中的 `detail.signature` 为 `null`。

在同一条管线中，重复注册同一 Renderer 回调只会添加一条规则。多次读取同一实例上的同一个绑定方法也遵循这项约定。两个不同的可调用对象即使比较结果相等，仍各自注册，同一阶段内仍要使用不同的名称。

下面的规则分别统计每个笔记块的段落数。Hook 每次执行时统计整份 DOCX 的字节数。

```python
from typeast import PostRenderContext, TransformContext, hook, renderer


@renderer.transform("Div.note", name="count-paragraphs")
def count_paragraphs(ctx: TransformContext) -> None:
    ctx.report["paragraphs"] = len(ctx.select("Para"))


@hook.post_render("measure-docx")
def measure_docx(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

在 `Plugin.install(engine)` 中调用 `engine.register(count_paragraphs, measure_docx)`。规则在选择器匹配时生效。要执行 Hook，还需在 `build` 下配置 `post-render: [measure-docx]`。参数按阶段和扩展名组织，分别放在 `params.transform.count-paragraphs` 和 `params.hook.measure-docx`。

### 其他公开类型和函数

- **选项与样式** `CliOption`、`Metadata`、`BuildInput`、`StyleSpec`、`StyleSet`、`LayoutTarget`
- **上下文与结果** `Template`、`LoadedSource`、`SourceView`、`SourceMatch`、`ParserContext`、`TransformContext`、`WriteContext`、`LayoutContext`、`PreParseContext`、`PostParseContext`、`PreRenderContext`、`PostRenderContext`、`PrePublishContext`、`PostPublishContext`、`PostPublishResult`、`DiagnosticError`、`ProgressEvent`
- **引擎与辅助函数** `RenderEngine`、`RenderPipeline`、`render_docx`、`ParameterLoader`、`read_source`、`select`、`nodes`、`pandoc`、`toolkit`
- **内置辅助函数**从 `typeast.builtins` 导入，包括 `composable_markdown`、`parse_markdown(text, directory, *, fail_on_warnings=True)`、`assemble(ctx, children)` 和 `compare_docx(baseline, target, *, base_label="baseline", deletions="comments")`。
- **Word 排版**回调可返回从 `typeast.workspace` 导入的 `AppliedWordLayout(data)`。

### 插件类型检查 {#extension-typing}

Typeast 的 wheel 包含 `py.typed`。在编辑器中选中安装了 Typeast 的 Python 环境，为 `ctx` 标注对应的上下文类型，即可获得方法和参数提示。装饰器保留函数及绑定方法的签名，已有的无标注回调仍可直接使用。

下面的规则在离开章节时标记分节并导出表格数量。示例只使用 `.chapter`，避免内置 `.section` 规则重复标记同一个节点。

```python
from typeast import TransformContext, renderer


@renderer.transform("Div.chapter", when="leave")
def finish_chapter(ctx: TransformContext) -> None:
    ctx.section.mark(page_break="before")
    ctx.section.export("table-count", len(ctx.select("Table")))
```

将示例保存为 `renderer.py`。如果该环境安装了 mypy，可运行 `python -m mypy --strict renderer.py`。例如，将 `"leave"` 误写成 `"exit"` 会在构建前得到类型错误。Python 调用仍会执行原有的运行时校验。`typeast parse` 负责解析文稿和校验参数，插件代码的类型检查独立进行。

| 参数 | 类型提示中的可选值 | 默认值 |
| --- | --- | --- |
| `renderer.transform(when=...)` | `"enter"`、`"leave"` | `"enter"` |
| `ctx.section.mark(page_break=...)` | `"none"`、`"before"`、`"after"`、`"all"` | `"none"` |
| `StyleSpec(kind=...)` | `"paragraph"`、`"character"`、`"table"`、`None` | `None` |
| `hit.meta_for(stage, name)` | `"parser"`、`"transform"`、`"write"`、`"layout"`、`"hook"` | 必填 |
| `compare_docx(deletions=...)` | `"comments"`、`"strike"` | `"comments"` |

这些固定字符串使用 `Literal` 标注。[选择器与规则键](../extending/renderer#transform)仍可使用普通字符串。Layout 写入目标既可使用 `LayoutTarget`，也可使用自定义点分名称。Pandoc 节点、元数据和插件状态的值会随文稿变化，插件应在使用前确认数据结构。

## 插件辅助工具 {#toolkit}

从 `typeast` 导入无状态的 `toolkit` 对象，在回调、测试和独立检查脚本中都可以使用。先用 `ctx.meta` 读取生效值，再由插件选择校验方式。下面的 Transform 会在 `params.transform.note.preview` 为真时记录一段预览文字。

```python
from typeast import TransformContext, renderer, toolkit


@renderer.transform("Div.note", name="note")
def note(ctx: TransformContext) -> None:
    label = toolkit.text(ctx.meta.param("label", "Note"), "note.label", nonempty=True)
    enabled = toolkit.bool(ctx.meta.param("preview", False), "note.preview")
    if enabled:
        ctx.report["label"] = label.strip()
        ctx.report["preview"] = toolkit.plain(ctx.node)[:80]
```

四个校验函数遇到无效值时会抛出 `ValueError`，错误消息包含传入的字段名。例如，`toolkit.bool("false", "note.preview")` 会拒绝字符串，应在 YAML 中填写布尔值 `false`。校验标签用 `toolkit.text`，提取 Pandoc 节点中的文本用 `toolkit.plain`。

| 调用 | 作用 |
| --- | --- |
| `toolkit.bool(value, where)` | 只接受布尔值，拒绝整数和字符串。 |
| `toolkit.text(value, where, *, nonempty=False)` | 把字符串或数字转换为文本。设置 `nonempty=True` 后拒绝空白文本。返回值保留原有空白。 |
| `toolkit.mapping(value, where, keys=None)` | 检查值是否为字典。指定允许的键后会拒绝未知选项。 |
| `toolkit.list(value, where)` | 检查值是否为列表。列表元素由插件逐项校验。 |
| `toolkit.merge_metadata(defaults, overrides)` | 按 Typeast 元数据规则递归合并字典，包括样式单位的互斥处理。列表和标量整体覆盖。 |
| `toolkit.to_meta(value, *, native=None)` | 将 Python 值编码为 Pandoc 元数据，数字转为文本。传入原始 `native` 节点可保留未改动文本的格式。 |
| `toolkit.from_meta(node)` | 将 Pandoc 元数据节点解码为 Python 值，带格式的文字转为纯文本。 |
| `toolkit.plain(node)` | 提取 Pandoc 节点或节点列表中的纯文本，保留原树。 |
| `toolkit.resource_path(ctx.path, "images/plot.png")` | Renderer 使用 `ctx.path`，Parser 使用 `ctx.template.path`，插件自带资源使用 `__file__`。在 AST Hook 中，用 `toolkit.resource_path(hit.path, "images/plot.png")` 定位匹配来源旁的图片。若相对于入口目录，则直接用 [`ctx.resource_base / "images/plot.png"`](../extending/lifecycle-and-hooks#resource-paths)。 |
| `toolkit.image_target(path)` | 把本地绝对路径编码为 Pandoc `Image` 的目标地址。 |

查询 AST 用 `from typeast import nodes, select`，[调用 Pandoc](#pandoc) 用 `from typeast import pandoc`。

## 进度回调与日志

`parse`、`render`、`publish`、`render_bytes` 和 `RenderEngine` 均接受同步的 `progress` 回调。传入 `messages.append` 这样的函数时，只会收到字符串。扩展可通过标准库的 `ctx.log` 记录日志，格式化后的消息会转发给回调，不会修改 Python 的根日志器。

使用 `ctx.warn(code, message, *, path=None, field=None, hint=None, line=None, column=None) -> None` 报告[可继续处理的问题](../extending/lifecycle-and-hooks#callback-warnings)。`code` 和 `message` 是非空字符串。可选的 `field` 和 `hint` 是字符串，`line` 和 `column` 是从 1 开始的正整数。要指明具体文件，可传入字符串或 `Path`。

默认路径由上下文决定。Parser 和 `pre-parse` 使用正在处理的模板，Renderer 规则使用命中节点的来源文件，`post-publish` 使用实际发布的 DOCX，其他 Hook 使用入口文件。工作区会按所选输入映射临时路径。延迟回调的警告标为 `stage="defer"`，`origin` 仍指向登记它的 Transform。

如果还需要结构化事件，可在可调用对象上实现 `on_progress_event`。此接口独立于命令行的展示方式。

```python
import sys

from typeast import ProgressEvent
from typeast.workspace import publish


class BuildLog:
    def __call__(self, message: str):
        print(message, file=sys.stderr)

    def on_progress_event(self, event: ProgressEvent):
        if event.kind == "hook" and event.status == "completed":
            print(event.queue, event.name, event.elapsed, file=sys.stderr)
        elif event.kind in ("stage-end", "build"):
            print(event.name, event.status, event.elapsed, file=sys.stderr)


publish("manuscript/main.md", progress=BuildLog())
```

每个 `ProgressEvent` 都有 `kind` 和 `name`。工作区构建按实际情况发出阶段切换 `stage`、具名配置选择 `profile`、模板加载 `template`、Hook 调用 `hook`、工作计数 `work`、警告 `warning` 和产物路径 `output` 事件。Hook 事件带有队列名 `queue` 和状态 `status`，状态可为 `running`、`completed` 或 `failed`。每次 Hook 调用结束时，`elapsed` 记录本次耗时，单位为秒。

当 `event.kind == "warning"` 时，请检查 `event.diagnostic`。`ctx.warn()` 或 [Writer](./docx-options#picture-warnings) 的结构化警告与[构建报告](./build-report)中的字段一致，普通 `ctx.log.warning()` 日志事件的 `diagnostic` 为 `None`。未传入进度回调时，结构化警告会触发 Python 的 `UserWarning`。每次构建都会重置 `engine.trace.warnings`。

`publish()` 另存带编号副本时，`output_renamed` 记录请求路径 `path` 和实际路径 `actual_path`。该事件在 DOCX 和报告的输出事件之后发出。Python 警告过滤策略不会因本次改名中断发布。若 `post-publish` 失败后更新报告也失败，Typeast 仍抛出原始 `DiagnosticError`，其 `related` 元组包含报告的 `io_error` 或 `validation_error`。

工作区在阶段开始时发送 `stage`，在阶段完成或失败时发送 `stage-end`。这对事件的 `name` 相同，例如 `RENDER`。结束事件携带 `status` 和以秒为单位的 `elapsed`，发布时与报告中的 `stage_timings_seconds` 一致。嵌套渲染的阶段事件只在内层生效。单独调用核心引擎时仍有扩展进度事件，工作区阶段事件仅由工作区发送。

`publish` 写出最终[构建报告](./build-report)后，会发送名为 `publish` 的 `build` 事件。`status` 为 `completed` 或 `failed`，`elapsed` 与报告的 `elapsed_seconds` 一致，包含最后一个实际执行的发布后动作。发布前出错时，原报告保留，不发送 `build` 事件。仅渲染时也不会发送该事件。

在 `post-parse` 或 `pre-render` Hook 中，如果已知工作总量，可调用 `ctx.advance("Figures", current, total, path=path)`。`current` 表示已完成数量，从零开始，全部完成时等于 `total`。可选参数 `path` 指明正在处理的文件。
