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

# 预检配置、绑定与队列
check(source)

# 获取管线执行计划（不生成 DOCX）
plan = inspect_pipeline(source)

# 查询扩展元数据与包内双语帮助
detail = inspect_extensions("renderers", name="markdown", lang="zh-CN", config=config)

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
- **`check(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=())`** — 完成 `post-parse` 和绑定校验后返回入口路径。
- **`inspect_pipeline(source, *, config=None, profile=None, overrides=None, input=None, skip_hooks=(), ...)`** — 返回结构化管线计划字典。
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, lang="en")`** — 查询扩展目录和包内帮助。

### 扩展参数与文档输入

用 `overrides={"params": {"hook": {"git-review": {"base": "HEAD~1"}}}}` 设置 Hook 参数，用 `input="git:HEAD"` 选择目标版本。若要跳过该 Hook，使用 `skip_hooks={"git-review"}` 并省略相应的参数覆盖。选择输入与发布队列彼此独立。`inspect_extensions("inputs", name="git")` 可查询输入提供器。

从 `typeast` 导入 `Metadata`、`CliOption`、`BuildInput` 和 `input_provider`。各阶段的回调都用 `ctx.meta` 读取普通字段，用 `ctx.meta.param("key")` 读取专用参数，用 `ctx.meta.inject("key", default=None)` 读取继承值。完整示例见[扩展指南](../extending/metadata-and-cli)。

### 使用工作区配置展开入口 {#workspace-expansion}

在定义了 `draft` 的工作区根目录运行此示例。`manuscript/expanded.md` 应为新文件，传入 `expanded_markdown` 的目录决定资源相对路径的基准。

```python
from pathlib import Path

from typeast import expanded_markdown
from typeast.workspace import WorkspaceEngine, inspect_pipeline

source = Path("manuscript/main.md").resolve()
target = source.with_name("expanded.md")
engine = WorkspaceEngine(Path.cwd(), source)
options = {"build": {"read-only": False}, "title": "Review copy"}
data = expanded_markdown(source, target.parent, engine=engine, profile="draft", overrides=options)
with target.open("xb") as stream:
    stream.write(data)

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

`RenderEngine.expand()`、`RenderEngine.render()`、`render_docx()` 和 `expanded_markdown()` 同样接受 `profile=` 和 `overrides=`，仅对本次调用生效。展开停在 Parser 返回 AST 的位置。[导出的 Markdown](../extending/architecture#parser-output) 是普通原稿，不保存 profile 选择。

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

如需加载自定义扩展，在渲染前调用 `engine.load_extensions("extensions/notes.py")`。可以传入多个 Python 文件或目录。引擎按文件名顺序加载目录顶层的 `.py` 文件，跳过文件名以 `_` 或 `.` 开头的文件。

- **`RenderEngine(progress=None)`** — 预注册 `RENDER_EXTENSIONS`（`markdown`、`page-layout`、`blank-compact`、`numbered-references`、`svg-rasterize`）。
- **`RenderPipeline(*handlers, default_parser=None, default_renderer=None, progress=None)`** 从 `typeast.engine` 导入。初始注册表为空，按需传入处理器。
- **`render_docx(source, *, engine=None, output_dir=None, overrides=None, profile=None)`** — 返回 DOCX 字节，并将本地附件链接重算为相对 `output_dir`（默认入口所在目录）。
- **`engine.trace`** — 渲染后的内存追踪对象，包含 `.parsers`、`.hooks`、`.renderers` 和 `.layouts`（抛出异常时保留失败位置与已收集的部分统计）。
- **`engine.active_style_sets`** — 样式解析后实际激活的样式集名称集合。
- **`engine.source_parameters(template, tree)`** — 在不调用 Hook 与渲染器的前提下，按顺序提取入口及各绑定的 `(source_path, parameters)` 对。

### 独立管线的默认处理器 {#pipeline-defaults}

`RenderEngine` 为解析和渲染选择内置的 `markdown`。直接构造 `RenderPipeline` 时可以使用其他注册名。

```python
from typeast import parser, renderer
from typeast.engine import RenderPipeline, parse_markdown

@parser("source")
def source(ctx):
    return parse_markdown(ctx.template.body, ctx.template.path.parent)

@renderer("body")
def body(ctx):
    return ctx.blocks

engine = RenderPipeline(source, body, default_parser="source", default_renderer="body")
tree = engine.render("note.md")
```

每类只有一个注册项时可以省略相应默认值。存在多个候选时，在管线中指定默认名称，或在模板中明确选择。模板别名省略的目标也使用默认值。局部 Layout 中没有显式绑定的正文使用默认 Renderer。注册顺序不参与选择。

`typeast.engine.nodes(tree, kind)` 按文档顺序逐个返回匹配节点的 `c` 值。`Space`、`SoftBreak`、`HorizontalRule` 等没有 `c` 的节点每次返回一个 `None`。例如 `sum(1 for _ in nodes(tree, "Space"))` 可以统计空格节点。

## 扩展装饰器与类型（`typeast`）

常用扩展构建块均可直接从顶层 `typeast` 导入：

- **装饰器**：`input_provider`、`parser`、`renderer`、`layout`、`pre_parse`、`post_parse`、`pre_render`、`post_render`、`pre_publish`、`post_publish`
- **别名、选项与样式**：`template_alias`、`CliOption`、`Metadata`、`BuildInput`、`StyleSpec`、`StyleSet`、`LayoutTarget`
- **上下文、结果、诊断与事件**：`Template`、`ParserContext`、`RendererContext`、`RendererResult`、`LayoutContext`、`PreParseContext`、`PostParseContext`、`PreRenderContext`、`PostRenderContext`、`PrePublishContext`、`PostPublishContext`、`PostPublishResult`、`DiagnosticError`、`ProgressEvent`
- **引擎与辅助工具**：`RenderEngine`、`render_docx`、`edit_bindings`、`expanded_markdown`、`plain`、`resource_path`、`image_target`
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
- `to_meta` 与 `from_meta` 在 Python 原生值与 Pandoc JSON 元数据之间转换（注意：在 `RenderEngine.render()` 和 `expand()` 的 Pandoc JSON 边界上数值会转为文本）。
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
