# 生命周期 Hook、样式集与打包

本页介绍注册、解析器、生命周期 Hook、样式和帮助资源。Transform、Write 和 Layout 的匹配与执行见[选择器与规则](./rules)。

各阶段的回调上下文均提供 `ctx.meta`（`get`、`param`、`inject`）。命令行选项、值的提供与嵌套作用域见[元数据与命令行参数](./metadata-and-cli)。

## 统一注册原则

使用 `[[tool.typeast.plugins]]` 加载插件。从 `typeast` 顶层导入装饰器和上下文类型，在 `Plugin.install(engine)` 中统一注册回调。

```python
engine.register(my_parser, my_transform, my_write, my_layout, my_hook)
```

- 可以使用函数或插件实例上的绑定方法，通过构造函数传入共享设置。
- 注册失败会回滚整批注册。同一个插件内避免重名，样式键也应保持唯一。
- 建议为扩展名、`ctx.state` 键名与 `StyleSet` 名称统一加插件前缀（如 `acme.body`、`acme-check`）。
- 保持模块导入、插件构造及 `pre-parse` / `post-parse` 轻量无副作用——`typeast inspect` 与 `typeast check` 会调用它们。

## 解析器与文档分节

模板加载器先读取开头的 YAML，选定的解析器通过 `ctx.template.body` 获取正文。自定义解析器可以直接把其他语言的正文转换成 Pandoc JSON。单独调用 `RenderPipeline.parse()` 时，这条路径无需启动 Pandoc。要复用内置的 Markdown 语法以及对 `<img>`、`<figure>` 和 `<table>` 的转换，可显式调用 `typeast.builtins.parse_markdown`。核心不会再次转换解析器返回的 HTML 节点。

```python
from typeast import parser
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)
```

- 入口可用 `parser: chapter-list` 选择解析器。`ParserContext` 提供 `template`、`profile`、`log`、`report`、`load_template(source, relative_to=...)` 和 `parse(child, providers=...)`。请返回 Pandoc JSON 文档。
- 单独为章节分节时，使用 [`.section`](/zh-CN/builtins/section) 或在 Transform 中调用 `ctx.section.mark()`。Writer 完成分节后，再由 [Layout](/zh-CN/builtins/layout) 处理完整的节。

### 解析器元数据 {#parser-metadata}

解析器可在返回值的 `meta` 中使用 Pandoc 元数据节点提供回退内容字段（如默认标题）：

```python
from typeast import parser
from typeast.builtins import parse_markdown


@parser("report")
def report(ctx):
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "现场报告"})
    return doc
```

- 模板已解析的字段优先；解析器仅递归补充缺失的键（显式 `null` 阻止回填）。写出 Pandoc JSON 与 DOCX 时，未改动的 `MetaInlines` / `MetaBlocks` 保留富文本；AST Hook 与 `ctx.meta` 读取普通 Python 值。
- `build`、`profiles`、`include`、`params`、`provide`、`docx` 与扩展选择等控制字段保留在模板上，放入解析器 `meta` 会触发 `frozen_entry_config`。

## 六阶段生命周期 Hook

Python 装饰器使用下划线（`@pre_parse`），YAML `build` 队列使用连字符（`build.pre-parse`）。每个 Hook 按位置接收单个参数 `ctx`：

| 装饰器 | YAML 队列 | 上下文与返回值契约 | 触发命令 |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext`（`template`、`log`、`report`）→ 返回当前或新 `Template` | `check`、`inspect pipeline`、`render`、`publish` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext`（`ast`、`resource_base`、`log`、`report`、`advance`）→ 就地修改 AST | `check`、`inspect pipeline`、`render`、`publish` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext`（`ast`、`resource_base`、`log`、`report`、`advance`）→ 渲染前准备 AST 与资源 | `inspect pipeline --final`、`render`、`publish` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext`（`data`、`log`、`report`）→ 返回 DOCX `bytes` | `render`、`publish` |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → 返回 DOCX `bytes`、就地编辑 `ctx.document` 或返回 Word 分页回调 | `publish` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext`（`workspace`、`profile`、`docx`、`build_report`、`log`、`report`）→ 返回 `None` 或 `PostPublishResult` | `publish` |

### 冻结的入口配置

Typeast 在加载阶段确定 profile、输出路径和 Hook 队列。`pre-parse` 可以返回新的 `Template` 并设置 `Template.parser`。加载后再修改构建计划、profile 或 include 会触发 `frozen_entry_config`。

### 在 AST Hook 中处理来源元数据

用 `ctx.select("Div.note")` 查询整棵树。在 `post-parse` 或 `pre-render` 中，`ctx.sources` 可以访问每次引入文稿的来源数据。

```python
from typeast import post_parse


@post_parse("trim-labels")
def trim_labels(ctx):
    for source in ctx.sources:
        label = source.params.get("label")
        if isinstance(label, str):
            source.params["label"] = label.strip()
```

来源节点是带有 `source_path` 和 `params` 的 Div。保留原节点即可保留来源关联。入口元数据通过 `ctx.ast["meta"]` 编辑。

### 扩展执行边界校验 {#ast-validation}

Typeast 校验解析结果、每次 AST Hook 执行后的文档、Transform 返回的替换节点，以及延迟操作完成后的最终 AST。

- AST Hook 须就地修改 `ctx.ast` 并返回 `None`。
- 保持 Pandoc API 版本数组、元数据映射、带类型标记的块列表、属性三元组和链接目标结构完整。
- [结构化诊断](../reference/cli#extension-diagnostics) 标明失败的阶段和扩展，并在可用时给出来源路径及字段。

### 延迟回填与校验 {#deferred-rendering}

跨章引用可以在 Transform 规则中通过 `ctx.defer(callback)` 登记无参回调。遍历结束后，引擎按登记顺序执行，再校验最终 AST 并匹配 Write 规则。

- 延迟回调内部不可继续登记新回调。
- 即使节点已被替换，登记的回调仍会运行。闭包中的 `ctx.local` 属于原节点。[节点生命周期](./rules#node-lifetime)说明移动、复制和删除的区别。
- 失败时报告 `stage="defer"`、登记规则及来源。详见 `engine.trace.rules` 和[构建报告](../reference/build-report)。

## 样式集（`StyleSet`）与自动注册

用 `StyleSpec` 声明样式并打包为具名 `StyleSet`：

```python
from typeast import StyleSet, StyleSpec, transform

BODY = StyleSpec(
    "Example Body",
    kind="paragraph",
    display_name="Sample body",
    options={"size-pt": 12, "line-spacing-pt": 20},
)
BODY_STYLES = StyleSet("example.body", styles=(BODY,))


@transform("Div.example", when="leave", styles=(BODY_STYLES,))
def apply_body_style(ctx):
    blocks = ctx.node["c"][1]
    blocks[:] = [BODY.wrap(blocks[:])]
```

- 规则匹配时自动激活 `BODY_STYLES`。需要全局启用时，单独调用 `engine.register(BODY_STYLES)`。
- **YAML 显式覆盖自动激活**：在 YAML 中覆盖 `docx.styles.<key>` 或选择页眉样式时，包含该键的已注册样式集会自动激活。
- **共享实例与运行时读取**：跨模块复用同一个 `StyleSet`/`StyleSpec` 对象（重名或样式键冲突会拒绝整批注册）；在回调中用 `ctx.styles[key]` 和 `ctx.styles.display_name(key)` 读取。
- **合并优先级**：Python `StyleSpec` 默认值 < 工作区 `defaults` < 入口 `include` < 入口 `docx.styles`。

## 参数校验与资源路径工具

### 自定义参数校验器

```python
def validate_params(classes, params, path):
    if "review" in classes and not params.get("reviewer"):
        raise ValueError(f"{path} requires a reviewer")


engine.register_parameter_check(validate_params)
```

回调依次接收来源的类名元组、元数据和文件路径。遇到无效组合时抛出 `ValueError`。

### 包内素材与 Pandoc 图片目标

```python
from typeast import image_target, resource_path

LOGO = resource_path(__file__, "assets/logo.png")
user_file = resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [image_target(LOGO), ""]]}
```

- 插件自带素材基于 `__file__` 解析，作者文稿中的相对文件基于 `ctx.path` 解析。
- 在 Transform 运行前，Typeast 将正文的本地图片路径解析为编码后的绝对路径，保留查询串、片段、远程 URL 和数据 URI。
- 规则创建本地图片节点时，使用 `image_target(path)` 编码路径。

## 扩展元数据与双语包内文档

所有装饰器都支持可选的 `summary`（显示在 `typeast inspect` 列表中）与 `docs`（`可导入包名::相对路径.md`，按名查询时按需读取）：

```python
@transform(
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

在独立环境安装插件 wheel，检查 `typeast inspect rules callout --json` 的 `detail.documentation`，确认帮助文件已随包分发。
