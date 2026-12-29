# Python API 参考

Typeast 提供清晰的分层 Python API，用于工作区自动化发布、内存渲染、独立引擎复用、扩展开发和元数据转换。

## 工作区 API（`typeast.workspace`）

```python
from typeast.workspace import (
    check,
    init_workspace,
    inspect_extensions,
    inspect_pipeline,
    publish,
    render,
    render_bytes,
)

# 在空的项目目录中运行一次
workspace_dir = init_workspace(".", lang="zh-CN")
source = workspace_dir / "manuscript/main.md"
config = workspace_dir / "pyproject.toml"

# 预检入口、规则计划与 Hook 队列
check(source)

# 获取管线执行计划（不生成 DOCX）
plan = inspect_pipeline(source, explain="Div.keep-together")

# 执行 AST 回调并检查最终的 Write 与 Layout 匹配
final_plan = inspect_pipeline(source, final=True, explain="Div.keep-together")

# 查询扩展元数据与包内双语帮助
detail = inspect_extensions("rules", name="keep-together", lang="zh-CN", config=config)

# 在内存中渲染到 post-render（不写文件与报告）
docx_bytes = render_bytes(source)

# 完整发布并接收同步进度消息
output_path = publish(
    source,
    progress=lambda message: print(message),
)
```

### 核心函数

`init_workspace(".")` 在当前目录或指定的 `output_dir` 中创建工作区，返回工作区路径。处理文档的函数都要求传入 `source`，如 `workspace_dir / "manuscript/main.md"`。可用 `config` 指定 TOML 配置。`inspect_extensions` 只查询扩展，无需模板。

- **`init_workspace(project_slug=None, *, output_dir=".", starter=None, lang=None, no_input=None, overwrite=False)`** — 使用随包分发的 Cookiecutter 模板初始化工作区，并返回绝对 `Path`。传入 `"."` 时，已有 `pyproject.toml` 会保留原配置并追加 `[tool.typeast]`。已有该表时即使指定 `overwrite=True` 也会报错。`starter` 可选 `"manuscript"`（默认）、`"plugin"` 和 `"combined"`。独立插件不生成原稿，可用 `inspect_extensions` 查看注册结果。
- **`publish(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=(), output=None, progress=None, ...)`** — 执行完整发布管线，写出 DOCX 与 `.build.json`，运行 `post-publish` 动作，并返回实际输出的 `Path`。
- **`render(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=(), output=None, progress=None)`** — 执行到 `post-render`，写出中间稿 DOCX 到尚不存在的路径。
- **`render_bytes(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=(), progress=None)`** — 在内存中返回 `post-render` 后的 DOCX `bytes`，不写入文件或报告，也不解析发布队列。
- `check(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=())` 执行至 `post-parse`，校验规则计划并返回入口路径。
- `inspect_pipeline(source, *, explain=None, final=False, config=None, profile=None, overrides=None, output=None, input=None, skip_hooks=())` 默认预览 `post-parse` 后的匹配。`final=True` 还会执行 `pre-render`、Transform 和 `defer`，插件可能有副作用。`plan["transforms"]` 汇总实际调用，`plan["sections"]` 列出最终树上保留的 [`ctx.section.mark()` 请求](/zh-CN/builtins/section)，`plan["rules"]` 是最终 Write 和 Layout 计划。指定 `explain` 后，比较 `plan["explain_post_parse"]` 和 `plan["explain"]` 即可追踪同一节点。详见[查询字段](./cli#inspect-final)。
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, lang="en")`** — 查询扩展目录和包内帮助。

### 扩展参数与文档输入

用 `overrides={"params": {"hook": {"git-review": {"base": "HEAD~1"}}}}` 设置 Hook 参数，用 `input="git:HEAD"` 选择目标版本。若要跳过该 Hook，使用 `skip_hooks={"git-review"}` 并省略相应的参数覆盖。选择输入与发布队列彼此独立。`inspect_extensions("inputs", name="git")` 可查询输入提供器。

从 `typeast` 导入 `Metadata`、`CliOption`、`BuildInput` 和 `input_provider`。各阶段的回调都用 `ctx.meta` 读取普通字段，用 `ctx.meta.param("key")` 读取专用参数，用 `ctx.meta.inject("key", default=None)` 读取继承值。完整示例见[扩展指南](../extending/metadata-and-cli)。

### 查看输入错误 {#input-errors}

捕获 `DiagnosticError` 后，可同时定位版本和文件。普通工作树文件的 `error.input` 为 `None`。可直接读取[输入字段](./build-report#input-diagnostics)，也可以调用 `error.as_dict()`。

```python
from typeast import DiagnosticError
from typeast.workspace import check

try:
    check("manuscript/main.md", input="git:HEAD~1")
except DiagnosticError as error:
    source = error.input or {}
    revision = source.get("identity", source.get("selector"))
    print(source.get("provider"), revision, error.path, error.code)
    raise
```

捕获 `publish()` 的错误时，`source.get("role") == "baseline"` 表示 Git 审阅基线出错。继续查看 `error.stage`、`error.extension` 和 `error.match` 可定位实际失败的操作。

### 使用工作区配置解析入口 {#workspace-parse}

在定义了 `draft` 的工作区根目录运行此示例。`parse()` 返回组合后的 Pandoc JSON，`inspect_pipeline()` 默认执行到 `post-parse`，返回构建计划。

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
data = render_bytes(source, profile=lambda names: "draft" if "draft" in names else None)
```

`RenderEngine.parse()`、`RenderEngine.render()` 和 `render_docx()` 都接受 `profile=` 和 `overrides=`，仅对本次调用生效。[`parse()` 返回的 AST](../extending/architecture#parser-output) 尚未经过 AST Hook。`source_base=` 可指定入口元数据中 `typeast.context.source` 的相对路径基准，默认使用入口所在目录。

## 独立引擎 API（`typeast` 与 `typeast.engine`） {#standalone-engine}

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

- `RenderEngine(*handlers, progress=None)` 先加载内置解析器、规则和渲染阶段的 Hook，再注册传入的回调。
- `RenderPipeline(*handlers, default_parser=None, progress=None)` 从空注册表开始。两者都可从 `typeast` 导入。
- **`render_docx(source, *, engine=None, output_dir=None, overrides=None, profile=None)`** — 返回 DOCX 字节，并将本地附件链接重算为相对 `output_dir`（默认入口所在目录）。
- `engine.trace` 包含 `.parsers`、`.hooks`、`.rules` 和 `.layouts`。规则按执行顺序记录，布局记录覆盖的物理节。
- **`engine.active_style_sets`** — 样式解析后实际激活的样式集名称集合。
- `engine.parse(source)` 返回执行 AST Hook 前的组合 AST。`engine.render(source)` 返回执行 Transform 后的 AST。调用 `render_docx(...)` 时才执行原生 Write 和 Layout 回调。

### 查找节点及其来源文件 {#read-source}

检查图片、链接等节点时，用 `read_source(source, tree=None, *, engine=None, profile=None, overrides=None)` 同时读取 AST 和作用域。该函数一次解析[源文件参数](#source-parameters)，返回 `SourceView`。在同一个视图上多次查询，无需重新加载 YAML 或再次启动 Pandoc。

```python
from typeast import read_source

view = read_source("manuscript/main.md")
for hit in view.select("Image, Link"):
    target = hit.node["c"][2][0]
    print(hit.path, target, hit.meta.get("label"))

entry, *local = view.parameters
```

- `view.tree` 是 Pandoc 文档。传入已有的树即可完全跳过 Pandoc。入口字段取自模板，读取过程保留模板和 AST 原样。
- `view.select(selector)` 按文档顺序返回 `SourceMatch` 列表，与 `typeast.select(view.tree, selector)` 共用[选择器语法](../extending/rules)。`:root` 匹配文档，`*` 匹配其内容节点。一个节点命中多个分支时只返回一次。
- `hit.node` 是原节点。`hit.path` 是当前作用域的绝对来源路径，已处理局部 `typeast.context.source`。只有 ID 或类名的普通 Div 沿用外层作用域。请将查询中的树视为只读，修改后重新读取。
- `hit.meta` 提供普通字段，`hit.meta.inject("theme.ink", default=None)` 读取继承值。检查具体规则时，`hit.meta_for("transform", "note").param("level")` 按该规则的命名空间默认值和局部覆盖规则取值。查询不检查注册情况，也不判断规则是否会执行。
- `view.parameters` 与 `read_source_parameters(...)` 返回相同的独立声明对。视图只在树之外保留入口和局部参数作用域，无需创建渲染节点索引。

只传 Markdown 文件时，查询针对原始正文。开头的 `typeast-params` 块仍是 `CodeBlock`，前置元数据中的 `classes` 不会额外生成容器。`.compose` 保留为链接。即使 `typeast.context.source` 改变了 `hit.path`，组合目标仍相对于实际写有链接的文件解析。

要检查组合结果，可在相同配置下把 `engine.parse(source)` 返回的内存对象作为 `tree` 传入。源文件 Hook 和组合只在显式调用 `parse()` 时执行。同一文件的每次插入都有独立作用域。手工构造 AST 时，重复插入带参数的 Div 要用 `deepcopy` 复制节点，复用同一个对象会触发 `ambiguous_node`。

### 不执行构建，直接读取源文件参数 {#source-parameters}

逐文件检查 Markdown 时，使用 `read_source_parameters(source, tree=None, *, engine=None, profile=None, overrides=None)`。例如，按每份来源文件所在的目录解析参考文献库路径。

```python
from typeast import read_source_parameters

for owner, fields in read_source_parameters("manuscript/main.md"):
    files = fields.get("database") or []
    if isinstance(files, str):
        files = [files]
    for name in files:
        print((owner.parent / name).resolve())
```

返回值是一个元组，按文档顺序排列多组独立的 `(Path, dict)`。第一组始终对应源文件，即使文件没有前置元数据。后续每组对应一处局部声明，同一路径多次出现时分别保留。

静态读取和构建管线共用同一个参数加载器。源文件、profile、覆盖参数和工作区配置相同时，两者按相同的顺序解析声明。每一层都先校验父作用域，再处理子节点。离开 Div 后，后续同级节点恢复使用上层的来源路径。

- 可以传路径或已经加载的 `Template`。读取时会解析 YAML 引用、选择 profile 并应用运行时覆盖。传入 `engine=workspace_engine` 后，可以读取该引擎已加载的插件包预设，工作区默认配置只对它指定的入口生效。读取操作保留引擎当前的构建状态和执行记录。
- 带键值属性或以 `typeast-params` 块开头的 Div 提供局部字段。只有类名或 ID 的 Div 不会增加记录。YAML 值保留类型。局部 profile 沿用入口的选择，不能安排构建步骤。每组字典只记录该层的字段，包括显式声明的 `params` 和 `provide`。渲染时用 [`ctx.meta`](../extending/rules#render-contexts) 读取继承值和规则专用参数。
- 每个路径都是绝对路径。嵌套的 `typeast.context.source` 相对于上层来源文件解析，解析后转为返回的路径。参数字典中不含解析器选择和 profile 定义。
- 静态读取不创建管线或渲染节点索引，也不执行注册的解析器、Hook 或规则。入口字段取自模板。读取时保留原 AST、参数块和模板。

`Template.load(path)` 直接识别文件开头的 YAML，无需 Pandoc。已有正文的 Pandoc JSON 时，调用 `read_source_parameters(source, tree)` 可以直接遍历这棵树，整个读取过程无需启动 Pandoc。自定义解析器也可以提供这棵树。

省略 `tree` 时，读取器调用 `typeast.builtins.parse_markdown`，用 Pandoc 解析单个 Markdown 正文并转换支持的 HTML，保留 `.compose` 链接。已有的 `typeast.engine.parse_markdown` 也按需调用同一个实现。下面显式解析一次，供参数检查和其他工具复用。

```python
from pathlib import Path
from typeast import Template, read_source_parameters
from typeast.builtins import parse_markdown

template = Template.load(Path("manuscript/main.md"))
tree = parse_markdown(template.body, template.path.parent)
entry, *local = read_source_parameters(template, tree)
```

直接传入 `engine.parse()` 返回的内存树时，也能读取已组合文稿各次插入的参数。树中的局部参数已经完成选择，复用时请保持 profile 和覆盖参数一致。序列化成 JSON 后，这些内存关联会丢失。静态读取不检查扩展注册情况或执行构建队列。检查组合后的文稿请使用 `check(source)`。

参数声明有误时，接口抛出 `DiagnosticError`。例如，`main.md` 中的外层 Div 将 `typeast.context.source` 设为 `parts/one.md`，内层 Div 在 YAML 参数块里重复声明了已有属性。静态读取和构建都会报告 `invalid_params`，`field` 为 `typeast-params`，`path` 指向 `parts/one.md` 的绝对路径。构建时还可能附带正在执行的扩展名和阶段。解析器和 Hook 也可能在构建时新增或修改声明。

### 独立管线的默认处理器 {#pipeline-defaults}

`RenderEngine` 默认使用 `composable-markdown`。单独构建管线时，只需一个解析器即可得到 AST。可以按需注册任意数量的[选择器规则](../extending/rules)。

```python
from typeast import RenderPipeline, parser, select, transform
from typeast.builtins import parse_markdown

@parser("source")
def source(ctx):
    return parse_markdown(ctx.template.body, ctx.template.path.parent)

@transform("Div.draft")
def omit_drafts(ctx):
    return []

engine = RenderPipeline(source, omit_drafts, default_parser="source")
tree = engine.render("note.md")
headers = select(tree, "Header")
```

只注册一个解析器时可省略默认值。注册多个时，设置 `default_parser` 或由文稿指定解析器。未命中规则的节点交由 Pandoc 转换。

`typeast.engine.nodes(tree, kind)` 按文档顺序逐个返回匹配节点的 `c` 值。`Space`、`SoftBreak`、`HorizontalRule` 等没有 `c` 的节点每次返回一个 `None`。例如 `sum(1 for _ in nodes(tree, "Space"))` 可以统计空格节点。

## 扩展装饰器与类型（`typeast`）

常用扩展构建块均可直接从顶层 `typeast` 导入：

- **装饰器** `input_provider`、`parser`、`transform`、`write`、`layout`、`pre_parse`、`post_parse`、`pre_render`、`post_render`、`pre_publish`、`post_publish`
- **选项与样式** `CliOption`、`Metadata`、`BuildInput`、`StyleSpec`、`StyleSet`、`LayoutTarget`
- **上下文与结果** `Template`、`SourceView`、`SourceMatch`、`ParserContext`、`TransformContext`、`WriteContext`、`LayoutContext`、`PreParseContext`、`PostParseContext`、`PreRenderContext`、`PostRenderContext`、`PrePublishContext`、`PostPublishContext`、`PostPublishResult`、`DiagnosticError`、`ProgressEvent`
- **引擎与辅助函数** `RenderEngine`、`RenderPipeline`、`render_docx`、`read_source`、`read_source_parameters`、`select`、`plain`、`resource_path`、`image_target`
- **组合辅助**（`typeast.builtins`）：`assemble(ctx, children)`
- **Word 排版辅助**（`typeast.workspace.word`）：`AppliedWordLayout(data)`
- **DOCX XML 差异对比**（`typeast.builtins.hooks.docx_diff`）：`compare_docx(baseline_bytes, target_bytes, base_label="baseline", deletions="comments")`

## 元数据工具（`typeast.engine.metadata`）

```python
from typeast.engine.metadata import (
    from_meta,
    merge_metadata,
    metadata_bool,
    metadata_list,
    metadata_mapping,
    metadata_text,
    to_meta,
)
```

- `merge_metadata` 按 Typeast 规则（映射递归合并，列表与标量替换）合并参数。
- `to_meta` 与 `from_meta` 在 Python 原生值与 Pandoc JSON 元数据之间转换（注意：在 `RenderEngine.render()` 和 `parse()` 的 Pandoc JSON 边界上数值会转为文本）。
- `metadata_mapping`、`metadata_list`、`metadata_bool` 与 `metadata_text` 校验并读取指定类型，报错时附带传入的字段名。

## 进度回调与日志

`publish`、`render`、`render_bytes` 和 `RenderEngine` 均接受同步的 `progress` 回调。传入 `messages.append` 这样的函数时，只会收到字符串。扩展可通过标准库的 `ctx.log` 记录日志，格式化后的消息会转发给回调，不会修改 Python 的根日志器。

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

出现[图片显示警告](./docx-options#picture-warnings)时，`event.kind` 为 `warning`，`event.diagnostic` 与[构建报告](./build-report)中的警告字段一致。其他事件的 `diagnostic` 可以为 `None`。未传入进度回调时，Python 发出 `UserWarning`。每次构建都会重置 `engine.trace.warnings`。

工作区在阶段开始时发送 `stage`，在阶段完成或失败时发送 `stage-end`。这对事件的 `name` 相同，例如 `RENDER`。结束事件携带 `status` 和以秒为单位的 `elapsed`，发布时与报告中的 `stage_timings_seconds` 一致。嵌套渲染的阶段事件只在内层生效。单独调用核心引擎时仍有扩展进度事件，工作区阶段事件仅由工作区发送。

`publish` 写出最终[构建报告](./build-report)后，会发送名为 `publish` 的 `build` 事件。`status` 为 `completed` 或 `failed`，`elapsed` 与报告的 `elapsed_seconds` 一致，包含最后一个实际执行的发布后动作。发布前出错时，原报告保留，不发送 `build` 事件。仅渲染时也不会发送该事件。

在 `post-parse` 或 `pre-render` Hook 中，如果已知工作总量，可调用 `ctx.advance("Figures", current, total, path=path)`。`current` 表示已完成数量，从零开始，全部完成时等于 `total`。可选参数 `path` 指明正在处理的文件。
