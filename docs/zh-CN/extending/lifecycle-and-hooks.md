# 生命周期 Hook、样式集与打包

本页介绍注册、解析器、生命周期 Hook、样式和帮助资源。Transform、Write 和 Layout 的匹配与执行见[渲染器](./renderer)。

各阶段的回调上下文均提供 `ctx.meta`（`get`、`param`、`inject`）。命令行选项、值的提供与嵌套作用域见[元数据与命令行参数](./metadata-and-cli)。

## 以插图为例选择扩展点 {#choosing-an-extension}

把 `flow.svg` 放在入口旁的 `assets/` 目录中。下面的例子让一段说明与插图尽量保持在同一页，并在说明中引用图号。

```markdown
---
lang: zh-CN
build:
  post-parse: [numbered-references]
  pre-render: [svg-rasterize]
---

::: keep-together

数据流向见[](#flow)。

![数据流向](assets/flow.svg){#flow}

:::
```

1. **解析时确定内容。** [`numbered-references`](/zh-CN/builtins/numbered-references) 在 `post-parse` 填入“图 1”。`typeast.workspace.parse()` 返回的文档包含引用文字和原始 SVG 路径。
2. **渲染前准备资源。** [`svg-rasterize`](/zh-CN/builtins/svg-rasterize) 在 `pre-render` 读取当前 SVG，将工作副本中的图片目标换成 PNG 数据。恢复同一份[完整快照](../reference/python-api#restore-parse)时，已有的引用文字会保留，PNG 会重新生成。
3. **由 Renderer 控制呈现。** [`write::keep-together`](/zh-CN/builtins/keep-together) 匹配 `Div.keep-together`，在 Pandoc 写出 DOCX 后调整对应段落的分页属性。规则由选择器触发，无需加入 Hook 队列。

其他任务可查阅[插件接入点职责表](/zh-CN/extending/extension-points)。

## 统一注册原则

通过 `[[tool.typeast.plugins]]` 加载插件。用 `from typeast import hook, renderer` 导入生命周期 Hook 和选择器规则的装饰器，在 `Plugin.install(engine)` 中统一注册装饰后的函数。各阶段的入口见[装饰器参考](../reference/python-api#decorators)。

```python
engine.register(my_parser, my_transform, my_write, my_layout, my_hook)
```

- 在函数或类定义中的方法上使用装饰器。注册时传入函数或实例上的绑定方法。[编译后的回调](#compiled-plugins)也使用相同的装饰器。
- [类型标注](../reference/python-api#extension-typing)可按需使用。为回调参数标注对应阶段的上下文类型，如 `ParserContext` 或 `PostParseContext`。对于实例方法，上下文参数跟在 `self` 后面。
- 注册失败会回滚整批注册。同一阶段内，所有插件的规则名称必须唯一。样式键也应保持唯一。
- 建议为扩展名、`ctx.state` 键名与 `StyleSet` 名称统一加插件前缀（如 `acme.body`、`acme-check`）。
- 保持模块导入和插件构造轻量。三个构建命令和 `inspect pipeline` 都会执行配置的 `pre-parse` 与 `post-parse`。这些 Hook 应尽快完成，避免副作用。

## 解析器与文档分节

模板加载器先读取开头的 YAML，选定的解析器通过 `ctx.template.body` 获取正文。自定义解析器可以直接把其他语言的正文转换成 Pandoc JSON。单独调用 `RenderPipeline.parse()` 时，这条路径无需启动 Pandoc。要复用内置的 Markdown 语法以及对 `<img>`、`<figure>` 和 `<table>` 的转换，可显式调用 `typeast.builtins.parse_markdown`。核心不会再次转换解析器返回的 HTML 节点。

```python
from typeast import ParserContext, parser
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx: ParserContext) -> dict[str, object]:
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)
```

- 入口可用 `parser: chapter-list` 选择解析器。`ParserContext` 提供 `template`、`profile`、`resources`、`log`、`report`、`load_template(source, relative_to=...)` 和 `parse(child, providers=...)`。请返回 Pandoc JSON 文档。
- 已有表格、代码块等原生节点时，用 [`ctx.document(blocks=...)`](../reference/python-api#parser-document) 构造 Pandoc 文档。此时无需解析空 Markdown。
- 单独为章节分节时，使用 [`.section`](/zh-CN/builtins/section) 或在 Transform 中调用 `ctx.section.mark()`。Writer 完成分节后，再由 [Layout](/zh-CN/builtins/layout) 处理完整的节。

### 解析器元数据 {#parser-metadata}

解析器可在返回值的 `meta` 中使用 Pandoc 元数据节点提供回退内容字段（如默认标题）：

```python
from typeast import ParserContext, parser
from typeast.builtins import parse_markdown


@parser("report")
def report(ctx: ParserContext) -> dict[str, object]:
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "现场报告"})
    return doc
```

- 模板已解析的字段优先；解析器仅递归补充缺失的键（显式 `null` 阻止回填）。写出 Pandoc JSON 与 DOCX 时，未改动的 `MetaInlines` / `MetaBlocks` 保留富文本；AST Hook 与 `ctx.meta` 读取普通 Python 值。
- `build`、`classes`、`docx`、`include`、`params`、`parser`、`profiles`、`provide` 和 `typeast` 是 Typeast 的保留字段。解析器将任一字段放进返回的 `meta` 顶层，都会触发 `frozen_entry_config`。源文件选项请在模板中设置。

## 六阶段生命周期 Hook

Python 装饰器使用下划线（`@hook.pre_parse`），YAML `build` 队列使用连字符（`build.pre-parse`）。每个 Hook 按位置接收单个参数 `ctx`：

| 装饰器 | YAML 队列 | 上下文与返回值契约 | 触发命令 |
| --- | --- | --- | --- |
| `@hook.pre_parse(name)` | `build.pre-parse` | `PreParseContext`（`template`、`resources`、`log`、`report`）→ 返回当前或新 `Template` | `parse`、`inspect pipeline`、`render`、`publish` |
| `@hook.post_parse(name)` | `build.post-parse` | `PostParseContext`（`ast`、`view`、`resource_base`、`resources`、`sources`、`select`、`log`、`report`、`advance`）→ 就地修改 AST | `parse`、`inspect pipeline`、`render`、`publish` |
| `@hook.pre_render(name)` | `build.pre-render` | `PreRenderContext`（`ast`、`view`、`resource_base`、`sources`、`select`、`log`、`report`、`advance`）→ 渲染前准备 AST 与资源 | `inspect pipeline --final`、`render`、`publish` |
| `@hook.post_render(name)` | `build.post-render` | `PostRenderContext`（`data`、`log`、`report`）→ 返回 DOCX `bytes` | `render`、`publish` |
| `@hook.pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → 返回 DOCX `bytes`、就地编辑 `ctx.document` 或返回 Word 分页回调 | `publish` |
| `@hook.post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext`（`workspace`、`profile`、`docx`、`build_report`、`log`、`report`）→ 返回 `None` 或 [`PostPublishResult`](./word-and-postprocess#post-publish-result) | `publish` |

队列由入口控制。`pre-parse` 在组合前作用于入口。解析器可以按子文稿各自的元数据和解析器加载正文，但不会执行子文稿的队列。`post-parse` 和 `pre-render` 接收组合后的全文。队列中的同名 Hook 可能执行多次。详见[队列合并和跳过规则](../guide/workspace-and-config#build-profiles)。

### 冻结的入口配置

LOAD 冻结 profile、输出设置和 Hook 队列。`pre-parse` 可以返回新的 `Template` 并设置 `Template.parser`。AST Hook 可以修改标题、正文和其他文档字段。请保留 `build` 中余下的设置，包括队列中的每一项。不要将 `profiles`、`include`、`parser` 或 `renderer` 写回入口参数。解析器开始执行后，还须保持 `Template.path` 和 `Template.parser` 不变。违反这些约束会触发 `frozen_entry_config`。[保存或渲染解析结果](../reference/python-api#restore-parse)时也会执行这项检查。

### 在 AST Hook 中处理来源元数据 {#phase-example}

`post-parse` 和 `pre-render` 通过 `ctx.view` 直接访问当前文档的 `SourceView`。`ctx.view.tree` 和 `ctx.ast` 指向同一棵树，视图复用本次构建的作用域和选择器，无需重新读取源文件或解析参数。

- `ctx.view.select("Div.note")` 按文档顺序返回 `SourceMatch`。通过 `hit.node`、`hit.path` 和 `hit.meta` 读取节点、有效来源文件和可见参数。`hit.meta_for("hook", "notes")` 读取该位置的 Hook 参数，`hit.closest("Div.chapter")` 从自身向上查找最近的章节。
- `ctx.select("Div.note")` 直接返回原始节点。`ctx.sources` 只列出每次组合引入的子稿 Div，可用于下面的就地编辑。

先查询，再移动节点或修改参数。每次回调开始时，视图都反映上一次回调的改动。恢复快照后，`pre-render` 也会得到当前视图。请勿跨回调保存视图或匹配结果。

```python
from typeast import PostParseContext, hook


@hook.post_parse("trim-labels")
def trim_labels(ctx: PostParseContext) -> None:
    for source in ctx.sources:
        label = source.params.get("label")
        if isinstance(label, str):
            source.params["label"] = label.strip()
```

来源节点是带有 `source_path` 和 `params` 的 Div。保留原节点即可保留来源关联。入口元数据通过 `ctx.ast["meta"]` 编辑。

要把 `post-parse` 的计算结果传给 `pre-render`，可以将能用 JSON 表示的值写进文档。下面的例子统计组合后的图片数量，即使 RENDER 在另一个进程中启动也能读取它。

```python
from typeast import hook

@hook.post_parse("count-figures")
def count_figures(ctx):
    ctx.ast["meta"]["figure_count"] = len(ctx.select("Figure"))

@hook.pre_render("report-figures")
def report_figures(ctx):
    ctx.log.info("Figures: %s", ctx.meta["figure_count"])
```

注册两个函数，分别加入对应阶段的队列。`ctx.report` 用于记录构建报告。普通文档元数据也会交给 Pandoc，请只放适合共享的字段。详见[跨阶段数据传递原则](../contributing/design-principles#phase-data)。

### 扩展执行边界校验 {#ast-validation}

插件工厂、`install(engine)`、参数和布局校验、Parser、Renderer、Hook 及 `ctx.defer()` 均使用同步函数。包装函数返回协程或生成器时，里面的工作可能根本没有执行。Typeast 会在对应扩展处停止并报告阶段。请在回调内完成操作。明确消费可迭代对象的接口仍可接收生成器，例如 `writes=` 和 `style_keys=`。输入提供器返回同步上下文管理器。

记录[单次调用的统计数据](../reference/build-report#report-values)时，请使用字符串键和有限的 JSON 数值。`CliOption.choices` 和 `StyleSpec` 中的浮点值也必须有限，确保 `inspect --json` 可以描述该扩展。

Typeast 校验解析结果、每次 AST Hook 执行后的文档、Transform 返回的替换节点，以及延迟操作完成后的最终 AST。

- AST Hook 须就地修改 `ctx.ast` 并返回 `None`。
- 保持 Pandoc API 版本数组、元数据映射、带类型标记的块列表、属性三元组和链接目标结构完整。
- [结构化诊断](../reference/cli#extension-diagnostics)标明失败的阶段和扩展，并在可用时给出来源路径及字段。

### 发出警告后继续执行 {#callback-warnings}

Parser、Renderer 规则和生命周期 Hook 在仍能生成可用结果时，可以调用 `ctx.warn()`。下面的 Transform 无法应用指定的提示样式时，会保留原有类名。

```python
from typeast import renderer

@renderer.transform("Div.note", name="note-tone")
def note_tone(ctx):
    tone = ctx.meta.param("tone", "info")
    if tone not in ("info", "caution"):
        ctx.warn("unknown_tone", "已采用文档默认样式", field="tone",
                 hint="请选择 info 或 caution。")
        return
    ctx.node["c"][0][1].append(tone)
```

请使用稳定的警告码，让脚本能识别不同语言下的同一问题。Typeast 提供 `stage`、`extension` 和默认路径。问题涉及其他文件时，可以指定 `path`，已知行列时还可以传入 `line` 和 `column`。即使另行指定路径，规则仍然保留[匹配位置](../reference/build-report#rule-origin)。

普通日志使用 `ctx.log.warning(...)`，特定调用的细节写入 `ctx.report`，两者都不会自动生成结构化警告。扩展无法继续时抛出 `DiagnosticError`。即使后续报错，先前的警告仍保留在 [CLI 结果](../reference/build-report#build-outputs)中。

### 延迟回填与校验 {#deferred-rendering}

跨章引用可以在 Transform 规则中通过 `ctx.defer(callback)` 登记无参回调。遍历结束后，引擎按登记顺序执行，再校验最终 AST 并匹配 Write 规则。

- 延迟回调内部不可继续登记新回调。
- 即使节点已被替换，登记的回调仍会运行。闭包中的 `ctx.local` 属于原节点。[节点生命周期](./renderer#node-lifetime)说明移动、复制和删除的区别。
- 失败时报告 `stage="defer"` 和登记回调的规则。回调没有指定来源时，使用登记位置的路径。详见 `engine.trace.rules` 和[构建报告](../reference/build-report)。

#### 定位延迟回调的错误 {#rule-origin}

Transform、Write 或 Layout 发出警告或报错时，Typeast 自动补充规则、选择器、节点和来源路径。延迟回调沿用登记它的那次 Transform 匹配。即使节点后来被删除，引擎仍保留[执行位置](../reference/build-report#rule-origin)。

**每次匹配分别登记回调。** 假设 `book.md` 声明了 `known: [alpha]`，组合进来的章节写了 `[@missing]`。执行下面的示例后，调用 `engine.render("book.md")` 会定位到该章节和登记检查的 `Cite` 节点。回调可以抛出普通异常，也可以用 `DiagnosticError` 指定错误码和字段。

```python
from typeast import DiagnosticError, RenderEngine, renderer


@renderer.transform(":root")
def load_keys(ctx):
    ctx.state["known"] = set(ctx.meta.get("known", []))


@renderer.transform("Cite")
def check_references(ctx):
    keys = [item["citationId"] for item in ctx.node["c"][0]]
    known = ctx.state["known"]

    def finish():
        for key in keys:
            if key not in known:
                raise DiagnosticError("unknown_citation", f"Unknown citation {key}",
                                      field="citationId")

    ctx.defer(finish)


engine = RenderEngine(load_keys, check_references)
```

**整本书只登记一次回调。** 插件汇总数据时，自行决定如何保留每项数据的来源。下面的 `collect` 把 `ctx.path` 和引用键一起保存。报错时传入 `path=path`，就能定位到包含错误引用的章节，诊断仍会记录 `stage="defer"` 和登记回调的 `:root` 节点。省略路径时，错误会指向 `book.md`。

```python
from typeast import DiagnosticError, RenderEngine, renderer


@renderer.transform(":root")
def check_references(ctx):
    references = ctx.state["references"] = []
    known = set(ctx.meta.get("known", []))

    def finish():
        for key, path in references:
            if key not in known:
                raise DiagnosticError("unknown_citation", f"Unknown citation {key}",
                                      path=path, field="citationId")

    ctx.defer(finish)


@renderer.transform("Cite")
def collect(ctx):
    for item in ctx.node["c"][0]:
        ctx.state["references"].append((item["citationId"], ctx.path))


engine = RenderEngine(check_references, collect)
```

## 样式集（`StyleSet`）与自动注册 {#style-sets}

用 `StyleSpec` 声明样式并打包为具名 `StyleSet`：

```python
from typeast import StyleSet, StyleSpec, TransformContext, renderer

BODY = StyleSpec(
    "Example Body",
    kind="paragraph",
    display_name="Sample body",
    options={"size-pt": 12, "line-spacing-pt": 20},
)
BODY_STYLES = StyleSet("example.body", styles=(BODY,))


@renderer.transform("Div.example", when="leave", styles=(BODY_STYLES,))
def apply_body_style(ctx: TransformContext) -> None:
    blocks = ctx.node["c"][1]
    blocks[:] = [BODY.wrap(blocks[:])]
```

- 规则匹配时自动激活 `BODY_STYLES`。需要全局启用时，单独调用 `engine.register(BODY_STYLES)`。
- `docx.styles` 显式声明的样式键，以及选中的 Layout 通过 `style_keys` 请求的样式键，都会激活包含它们的所有已注册样式集。内置页面规则通过这种方式请求页眉样式。
- 共享 `StyleSet` 名称或 `StyleSpec` 键时应复用同一个对象。用不同对象重复注册同名或同键样式会失败。回调中用 `ctx.styles[key]` 读取生效的定义，用 `ctx.styles.display_name(key)` 读取显示名称。
- 入口最终生效的 `docx.styles` 覆盖 Python 默认值，其中包括所选 profile 和本次运行的覆盖参数。可以在管线计划的 `style_sets` 中查看激活的样式集。

## 参数校验与资源路径工具

### 自定义参数校验器 {#parameter-checks}

```python
def validate_params(classes, params, path):
    if "review" in classes and not params.get("reviewer"):
        raise ValueError(f"{path} requires a reviewer")


engine.register_parameter_check(validate_params)
```

检查器依次收到类名元组、独立的有效参数副本和来源 `Path`。要指定错误码、字段和修复建议，可抛出 `DiagnosticError`。其他异常会带上 `stage="parameter-check"` 和检查器名称。检查器应当轻量、无副作用。

如果某项检查专属于文档级 Layout，可在注册该规则后调用 `engine.register_parameter_check(validate_options, root_layout=page_defaults)`。只有该 Layout 在 `:root` 上胜出，才对各个来源执行这项检查。更高优先级的同键规则替换它时，原规则的参数约束也随之停用。根节点的匹配只取决于已注册的选择器，无需遍历正文。依赖特定 Div 匹配结果的校验应使用 Layout 的 `validate=` 回调。

只检查配置时，将 `LoadedSource` 传给 [`engine.validate_parameters(source)`](../reference/python-api#validate-parameters)。检查单个作用域时，将 `path` 和 `params` 作为两个参数传入。

所有构建都在 `post-parse` 后执行相同的参数校验，入口和每次组合进来的来源各检查一次。若 `pre-render` 修改了来源路径或参数，或新增、替换了某个来源，Typeast 会在 Transform 前校验受影响的来源。普通 Div 不自动触发来源检查。

### 包内素材与 Pandoc 图片目标 {#resource-paths}

`toolkit.resource_path` 接受声明资源的**文件**路径，以该文件的父目录为起点。`post-parse` 和 `pre-render` 处理整棵 AST，`ctx.resource_base` 已经是入口**目录**，可以直接拼接路径。

| 读取位置 | 用法 |
| --- | --- |
| `pre-parse` 或 Parser 中的当前模板 | `toolkit.resource_path(ctx.template.path, "plot.png")` |
| `post-parse` 或 `pre-render` 中的入口目录 | `ctx.resource_base / "figures/plot.png"` |
| `post-parse` 或 `pre-render` 中匹配节点的来源文件 | `toolkit.resource_path(hit.path, "plot.png")` |
| Transform、Write 或 Layout 中匹配节点的源文件 | `toolkit.resource_path(ctx.path, "plot.png")` |
| 插件自带素材 | `toolkit.resource_path(__file__, "assets/logo.png")` |

例如，注册以下 Hook 并将 `print-image` 加入 `build.post-parse`。它在当前输入目录查找印刷版图片，写回 AST 的地址仍为相对路径。恢复 Git 历史输入时，同一引用可以在新检出的目录中解析。

```python
from typeast import hook, nodes


@hook.post_parse("print-image")
def print_image(ctx):
    replacement = "figures/print.png"
    if (ctx.resource_base / replacement).is_file():
        for _, _, target in nodes(ctx.ast["blocks"], "Image"):
            if target[0] == "figures/preview.png":
                target[0] = replacement
```

Transform 运行前，Typeast 将正文中的相对图片地址解析为编码后的绝对路径，保留查询串和片段。远程 URL 和 data URI 保持原样。规则新增本地图片时，用 `toolkit.image_target(path)` 编码绝对路径。

[临时资源由插件管理](../contributing/design-principles#temporary-resources)。如果图片需要在 `pre-render` 生成，保留生成参数，待 Writer 完成嵌入后再清理文件。若在 Hook 返回时就删除文件，Writer 将无法读取它。

## 声明插件依赖的本地文件 {#snapshot-dependencies}

假设子稿 `chapters/intro.md` 声明了 `classes: [chapter]` 和 `data_file: values.csv`。下面的 Hook 为[解析快照](../reference/python-api#restore-parse)登记 `chapters/values.csv`，插件到 RENDER 才读取文件。注册 Hook 并将 `chapter-data` 加入入口的 `build.post-parse`。同一个选择器也能匹配带 `chapter` 类的入口和内嵌 Div。

```python
from typeast import PostParseContext, hook


@hook.post_parse("chapter-data")
def chapter_data(ctx: PostParseContext) -> None:
    for hit in ctx.view.select("Div.chapter"):
        filename = hit.meta.get("data_file")
        if filename is not None:
            ctx.resources.add(filename, relative_to=hit.path, field="data_file")
```

`ctx.resources.add(path, *, relative_to=None, field="resources")` 接受 `str` 或 `Path`，也支持本地 `file:` URI。普通文件名中的 `#` 和 `%` 按字面处理。冒号仅用于 `file:` 协议和 Windows 盘符。

远程地址、网络共享和空字符串会触发 `invalid_resource`。诊断包含阶段、扩展、声明文件、字段名和修复建议。传入 `relative_to=hit.path` 和 `field="data_file"` 后，错误会定位到子稿的 `data_file`。若 `relative_to` 本身无效，诊断指向当前回调的源文件。`field` 只用于声明错误的定位，省略时默认为 `resources`。

| 调用位置 | 相对路径的起点 |
| --- | --- |
| `pre-parse` 和 Parser | 当前模板的目录。`ctx.parse(child)` 中的 Parser 从子模板目录开始。 |
| `post-parse` | 入口目录 `ctx.resource_base`。 |
| 显式传入 `relative_to` | 声明资源的**文件**所在目录。相对的文件名以该回调的默认目录为准。 |

声明时不读取文件。`typeast.workspace.parse()` 在所有 `post-parse` 回调结束后统一计算指纹。重复路径和 AST 中指向同一文件的引用只需读取一次。声明保存在 `typeast.dependencies`，不会写进 Pandoc AST。普通构建、`inspect pipeline` 和 CLI `parse -o` 跳过指纹计算。

在新工作区恢复时，相对路径随工作区迁移。Git 临时检出目录中的文件按提交内的相对路径保存。其他显式绝对路径仍指向原文件。核对失败会产生警告，后续插件仍须自行处理不可用的文件。RENDER 阶段无法再追加声明。

## 扩展元数据与双语包内文档

所有装饰器都支持可选的 `summary`（显示在 `typeast inspect` 列表中）与 `docs`（`可导入包名::相对路径.md`，按名查询时按需读取）：

```python
from typeast import renderer


@renderer.transform(
    "Div.callout", name="callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def format_callout(ctx):
    ...
```

- **双语帮助**：英文写入 `docs/callout.md`，简体中文放同目录 `docs/callout.zh-CN.md`（通过 `--lang zh-CN` 读取，无译文时回退英文）。
- **打包声明**：在 `pyproject.toml` 中包含文档、预设和素材：

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "presets/**/*.yml", "assets/*"]
```

### 离线交付编译后的插件 {#compiled-plugins}

普通 wheel 可以包含 Python 源码。如果希望交付[教程中的插件](./plugin-tutorial#ship-a-preset)时省去源码，可以在构建机上编译工厂和回调。Typeast 仍通过工作区中的工厂配置加载模块。使用方只需安装适配目标环境的 wheel 和运行时依赖。

**构建端**

从完成第二部分教程的干净副本开始，准备适合目标 Python 的 C 编译器。在 `src/demo_notes/` 下把 `__init__.py` 改名为 `plugin.pyx`，把 `handlers.py` 改名为 `handlers.pyx`。此时 `demo_notes` 是命名空间包。保留 `presets/digest.yml`。将 `[build-system]` 中的构建依赖设为 `requires = ["setuptools>=68", "Cython>=3,<4"]`。在 `[tool.setuptools]` 下设置 `include-package-data = false`，保留显式列出预设和离线帮助的包数据配置。

在项目 `pyproject.toml` 同级创建 `setup.py`。用 Python 可见的 `def` 定义回调。`binding=True` 让编译后的函数能够保存装饰器声明，也能绑定到插件实例。

```python
from Cython.Build import cythonize
from setuptools import Extension, setup

setup(
    ext_modules=cythonize(
        [
            Extension("demo_notes.plugin", ["src/demo_notes/plugin.pyx"]),
            Extension("demo_notes.handlers", ["src/demo_notes/handlers.pyx"]),
        ],
        compiler_directives={"language_level": 3, "binding": True},
        build_dir="build/cython",
    ),
)
```

在项目根目录执行 `uv build --wheel --out-dir wheels`，输出到空的 `wheels/` 目录。用 `python -m zipfile -l path/to/plugin.whl` 检查包内文件。应包含两个扩展模块和预设文件，Windows 上为 `.pyd`，Linux 上为 `.so`。核对交付物中没有 `.py`、`.pyc`、`.pyx`、生成的 C 文件或调试符号。只交付 wheel，保留源码归档自用。二进制仍可被分析，预设、帮助文档和内嵌字符串也可被读取，请勿在包中存放密钥。

**使用端**

按目标 Python 的 ABI、操作系统和 CPU 架构，将插件、已验证的 Typeast 版本和全部运行时依赖的 wheel 放入 `wheelhouse/`。在教程工作区中替换原有工厂，删除 `path = "src"`。保留工作区配置、插件选项和 `include: demo_notes::presets/digest.yml`。

```toml
[[tool.typeast.plugins]]
factory = "demo_notes.plugin::Plugin"
```

激活一个干净的虚拟环境，在工作区根目录执行以下命令。

```sh
uv pip install --offline --no-index --find-links wheelhouse --only-binary :all: typeast-demo-notes==0.1.0
uv pip check
typeast inspect renderer transform::guide-note --json
typeast publish manuscript/main.md
```

### 验证已安装的插件 {#test-plugin}

先用 `unittest` 和 `TemporaryDirectory()` 在临时工作区中测试一份虚构稿件，按[插件教程](./plugin-tutorial)配置 `path = "src"`。发布前再验证安装包。

1. 用 `uv build --wheel` 构建 wheel，在全新环境中安装。另建工作区，保留 `[[tool.typeast.plugins]]` 中的 `factory`，去掉 `path`，以免源码目录掩盖漏打包的文件。
2. 运行 `typeast inspect renderer transform::callout --json`，再加 `--lang zh-CN` 运行一次。核对两次返回的 `detail.documentation` 是否分别包含英文和中文帮助。中文缺失时会回退到英文。
3. 如果插件提供 [YAML 预设](./plugin-tutorial#ship-a-preset)，用 `include: my_plugin::presets/report.yml` 引用实际随包发布的文件，构建一份使用该预设和素材的文档。
4. 如果插件在 PARSE 阶段[声明了资源](#snapshot-dependencies)，保存[完整快照](../reference/python-api#restore-parse)，再用新进程恢复渲染。将结果与直接构建的文档对比，确认渲染无需依赖前一个进程的内存状态。
