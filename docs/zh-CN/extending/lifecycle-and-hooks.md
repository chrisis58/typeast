# 生命周期 Hook、样式集与打包

本页覆盖扩展注册、解析器与分节归属、六阶段 Hook 契约、边界校验、`StyleSet` 自动依赖收集，以及随插件 wheel 分发双语帮助的最佳实践。

九类回调上下文均提供 `ctx.meta`（`get`、`param`、`inject`）。`CliOption` 选项、输入提供器与嵌套渲染见[元数据与命令行参数](./metadata-and-cli)。

## 统一注册原则

从顶层 `typeast` 导入装饰器与上下文类型，在 `Plugin.install(engine)` 中通过 `engine.register(...)` 一次性批量注册：

```python
engine.register(
    my_parser,
    my_alias,
    my_renderer,
    my_layout,
    my_hook,
)
```

- 处理器可以是函数、插件实例的绑定方法（共享构造参数），或实现 `render(ctx)` 的无参渲染器类。
- 批量注册具备原子性：任意一项重名或样式键冲突时，整批均不登记。
- 建议为扩展名、`ctx.state` 键名与 `StyleSet` 名称统一加插件前缀（如 `acme.body`、`acme-check`）。
- 保持模块导入、插件构造及 `pre-parse` / `post-parse` 轻量无副作用——`typeast inspect` 与 `typeast check` 会调用它们。

## 解析器、模板别名与渲染器分节

```python
from typeast import parser, template_alias
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)


chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

- **`ParserContext`** 提供 `ctx.template`、`ctx.profile`、`ctx.log`、`ctx.report`、`ctx.load_template(source, relative_to=...)` 和 `ctx.parse(child, providers=...)`。返回合法的 Pandoc JSON 字典（解析普通 Markdown 可调用 `typeast.engine.parse_markdown(text, base_dir)`）。
- **`template_alias(name, parser=..., renderer=...)`** 让模板只需写 `renderer: chapters` 即可同时选中解析器与渲染器（若同时声明冲突的 `parser:`，预检报错）。
- **渲染器分节归属**：`@renderer("chapter", section=True, page_break="all")` 创建覆盖全部后代的逻辑 Word 节（`page_break` 支持 `"before"`、`"after"`、`"all"`、`"none"`）。未覆盖的叶节点获得连续节，普通容器满足 `ctx.section is None`。嵌入实例可设 `render-disable-section=true` 取消独立节隔离与隐含分页；相邻分页请求自动合并。

### 解析器元数据 {#parser-metadata}

解析器可在返回值的 `meta` 中使用 Pandoc 元数据节点提供回退内容字段（如默认标题）：

```python
from typeast import parser
from typeast.engine import parse_markdown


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
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext`（`ast`、`resource_base`、`log`、`report`、`advance`）→ 渲染前准备 AST 与资源 | `render`、`publish` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext`（`data`、`log`、`report`）→ 返回 DOCX `bytes` | `render`、`publish` |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → 返回 DOCX `bytes`、就地编辑 `ctx.document` 或返回 Word 分页回调 | `publish` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext`（`workspace`、`profile`、`docx`、`build_report`、`log`、`report`）→ 返回 `None` 或 `PostPublishResult` | `publish` |

### 冻结的入口配置

Typeast 在加载阶段确定 profile、输出路径和 Hook 队列。`@pre_parse` 可返回新 `Template`（通过 `Template.parser` / `Template.renderer` 切换处理器），解析器与 AST Hook 可修改含 `provide` 和 `docx` 在内的内容元数据。若扩展修改保留的 `build` 配置、补回已消费队列或重新声明 `profiles`/`include`，会触发 `frozen_entry_config` 并指出回调名与字段。

### 在 AST Hook 中编辑顶层绑定

在 `@post_parse` 或 `@pre_render` 中，通过 `edit_bindings(ctx)` 简洁地读取或规范化顶层 Div 绑定：

```python
from typeast import edit_bindings, post_parse


@post_parse("trim-labels")
def trim_labels(ctx):
    with edit_bindings(ctx) as bindings:
        for renderer_name, params, blocks in bindings:
            if renderer_name == "reading-note" and isinstance(params.get("label"), str):
                params["label"] = params["label"].strip()
```

正常退出上下文自动写回修改；更深层嵌套的 Div 请直接编辑 `ctx.ast["blocks"]`（避免同一步骤中通过两种视图改同一字段）。

### 扩展执行边界校验 {#ast-validation}

Typeast 在每次解析器返回、`post-parse`/`pre-render` Hook 结束以及渲染器返回块列表时，都会先做结构校验再交给下游：

- AST Hook 须就地修改 `ctx.ast` 并返回 `None`。
- 保持 Pandoc API 版本数组、元数据映射、带类型标记的块列表、属性三元组和链接目标结构完整。
- 校验失败立即中止构建，并生成[结构化诊断](../reference/cli#extension-diagnostics)指向最内层出错的 `stage`、`extension`、`path` 与 `field`（同样覆盖布局的 `writes`/`validate`/`style_keys`、`parameter-check` 与 `input` 提供器）。Python 调用方可捕获 `typeast.DiagnosticError` 并调用 `error.as_dict()`。

### 延迟回填与校验 {#deferred-rendering}

需要等待全文渲染完成后才能执行的跨章节工作，可在渲染器中通过 `ctx.defer(callback)` 登记无参回调。所有渲染器自底向上返回后，引擎按登记顺序执行回调原地补全节点，再统一校验最终 AST 与图片路径。

- 延迟回调内部不可继续登记新回调。
- 异常报告 `stage="defer"` 与登记渲染器及来源；执行计数与错误记录在[构建报告](../reference/build-report)及 `engine.trace.renderers` 中。

## 样式集（`StyleSet`）与自动注册

用 `StyleSpec` 声明样式并打包为具名 `StyleSet`：

```python
from typeast import StyleSet, StyleSpec, renderer

BODY = StyleSpec(
    "Example Body",
    kind="paragraph",
    display_name="Sample body",
    options={"size-pt": 12, "line-spacing-pt": 20},
)
BODY_STYLES = StyleSet("example.body", styles=(BODY,))


@renderer("example", styles=(BODY_STYLES,))
def render_example(ctx):
    return [BODY.wrap(ctx.blocks)]
```

- **自动激活**：注册 `render_example` 时自动登记 `BODY_STYLES`，并在实际使用 `example`（或其别名）时激活；直接调用 `engine.register(BODY_STYLES)` 则全局生效。
- **YAML 显式覆盖自动激活**：在 YAML 中覆盖 `docx.styles.<key>` 或选择页眉样式时，包含该键的已注册样式集会自动激活。
- **共享实例与运行时读取**：跨模块复用同一个 `StyleSet`/`StyleSpec` 对象（重名或样式键冲突会拒绝整批注册）；在回调中用 `ctx.styles[key]` 和 `ctx.styles.display_name(key)` 读取。
- **合并优先级**：Python `StyleSpec` 默认值 < 工作区 `defaults` < 入口 `include` < 入口 `docx.styles`。

## 参数校验与资源路径工具

### 自定义参数校验器

```python
def validate_params(name, params, path, *, renderers):
    if params.get("strict") and "my-bibliography" not in renderers:
        raise ValueError(f"{path}: strict mode requires my-bibliography")


engine.register_parameter_check(validate_params)
```

`renderers` 包含入口留存的全部渲染器名称（单独校验绑定时为空集合）；发现冲突时抛出 `ValueError`。

### 包内素材与 Pandoc 图片目标

```python
from typeast import image_target, resource_path

LOGO = resource_path(__file__, "assets/logo.png")
user_file = resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [image_target(LOGO), ""]]}
```

- 插件自带素材基于 `__file__` 解析，作者文稿中的相对文件基于 `ctx.path` 解析。
- 分派渲染器前，引擎统一将正文里的本地图片路径解析为编码后的绝对路径（保留查询串、片段、远程 URL 与数据 URI）。
- 渲染器自行构造 Pandoc `Image` 节点时，须使用 `image_target(path)` 编码绝对本地路径。

## 扩展元数据与双语包内文档

所有装饰器都支持可选的 `summary`（显示在 `typeast inspect` 列表中）与 `docs`（`可导入包名::相对路径.md`，按名查询时按需读取）：

```python
@renderer(
    "callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def render_callout(ctx):
    ...
```

- **双语帮助**：英文写入 `docs/callout.md`，简体中文放同目录 `docs/callout.zh-CN.md`（通过 `--lang zh-CN` 读取，无译文时回退英文）。
- **打包声明**：在 `pyproject.toml` 中包含文档、预设和素材：

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "presets/**/*.yml", "assets/*"]
```

分发前务必构建 wheel（`uv build --wheel`），在独立环境安装并用 `typeast inspect renderers <名称> --json` 核对 `detail.documentation`，避免 editable 安装掩盖遗漏文件。
