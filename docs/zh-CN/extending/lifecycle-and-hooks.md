# 生命周期 Hook、样式集与打包

本页汇总扩展注册规则、六阶段 Hook 契约、`StyleSet` 自动依赖收集、参数校验、资源路径工具以及随 wheel 分发双语帮助的最佳实践。

九类上下文都提供 `ctx.meta`。通过 `ctx.meta.get("title")` 读取普通字段，`ctx.meta.param("key")` 读取专用参数，`ctx.meta.inject("key", default=None)` 读取继承值。`CliOption` 声明、输入提供器和嵌套渲染见[元数据与命令行参数](./metadata-and-cli)。

## 统一注册原则

从顶层 `typeast` 导入装饰器与上下文类型，并在 `Plugin.install(engine)` 中通过 `engine.register(...)` 一次性批量注册：

```python
engine.register(
    my_parser,
    my_alias,
    my_renderer,
    my_layout,
    my_hook,
)
```

- 处理器可以是普通函数、插件实例的绑定方法（便于访问插件构造参数），或实现 `render(ctx)` 的无参渲染器类。
- 批次注册具备原子性：若同一批中任意一项重名或样式键冲突，整批均不登记。
- 建议为扩展名、`ctx.state` 键名和 `StyleSet` 名称统一加上插件前缀（如 `acme.body`、`acme-check`）。
- 保持模块导入、插件构造以及 `pre-parse`/`post-parse` 轻量无副作用——`typeast inspect` 和 `typeast check` 会执行它们。

## 解析器与模板别名

```python
from typeast import parser, template_alias
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)


chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

- `ParserContext` 提供 `ctx.template`、`ctx.profile`、`ctx.log`、`ctx.report`、`ctx.load_template(source, relative_to=...)` 和 `ctx.parse(child)`。
- 子解析器默认继承当前模板的 `provide`。自定义解析器可通过 `ctx.parse(child, providers=(outer, inner))` 依次加入外层和内层绑定的共享值。子模板自身的 `provide` 最后生效。同一个文件每次引用均独立计算作用域。
- 返回完整的 Pandoc JSON 字典（含 `pandoc-api-version`、`meta`、`blocks`）；解析普通 Markdown 可调用 `typeast.engine.parse_markdown(text, base_dir)`。
- `template_alias(name, parser=..., renderer=...)` 让模板只需写 `renderer: chapters` 即可同时选中解析器与渲染器；若同时显式指定了冲突的 `parser:`，预检会报错。

### 解析器元数据 {#parser-metadata}

在返回值的 `meta` 中使用 Pandoc 元数据节点。没有元数据时返回空映射。下面的解析器为缺少标题的文稿提供默认标题。

```python
from typeast import parser
from typeast.engine import parse_markdown

@parser("report")
def report(ctx):
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "现场报告"})
    return doc
```

模板中已生效的字段优先。解析器只补充缺失的键，映射按层递归处理。显式设置的标量、列表或 `null` 整体生效。组合时子模板的字段留在当前实例，整篇文档的元数据取自入口。

AST Hook 从 `ctx.ast["meta"]` 读取普通 Python 值，后续扩展通过 `ctx.meta` 读取快照。例如，带斜体的标题在扩展中可按纯文本读取。写出 Pandoc JSON 和生成 DOCX 时，Typeast 会为未改动的值保留原始 `MetaInlines` 和 `MetaBlocks`。AST Hook 修改或删除字段后，输出也会相应改变。

解析器返回的 `meta` 只用于文档内容。`build`、`profiles`、`include`、`params`、`provide`、`docx` 和扩展选择等 Typeast 控制字段保留在模板上。把这些字段放进 Pandoc 元数据会触发 `frozen_entry_config`。加载模板后，只有源码 Hook 可以切换解析器或渲染器。

## 六阶段生命周期 Hook

Python 装饰器使用下划线（`@pre_parse`），YAML 队列名使用连字符（`build.pre-parse`）。所有 Hook 均按位置接收单个参数 `ctx`：

| 装饰器 | YAML 队列 | 上下文与返回值契约 | 触发命令 |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext`（`template`、`log`、`report`）→ 返回当前或新 `Template` | `check`、`inspect pipeline`、`render`、`publish` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext`（`ast`、`resource_base`、`log`、`report`、`advance`）→ 就地修改完整 AST | `check`、`inspect pipeline`、`render`、`publish` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext`（`ast`、`resource_base`、`log`、`report`、`advance`）→ 渲染前准备 AST 与资源 | `render`、`publish` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext`（`data`、`log`、`report`）→ 返回 DOCX `bytes` | `render`、`publish` |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → 返回 DOCX `bytes`、就地编辑 `ctx.document` 或返回 Word 分页回调 | `publish` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext`（`workspace`、`profile`、`docx`、`build_report`、`log`、`report`）→ 返回 `None` 或 `PostPublishResult` | `publish` |

### 入口配置和 Hook 的修改范围

Typeast 在加载时确定 profile、输出选项和 Hook 队列。`pre-parse` 可返回新的 `Template` 来替换正文、解析器、渲染器或内容参数。切换解析器和渲染器时，请设置 `Template.parser` 和 `Template.renderer` 属性。解析器和 AST Hook 可以修改内容元数据，包括 `provide` 和 `docx`。

整体替换元数据时，请保留剩余的 `build` 配置。扩展若修改这些值、补回已消费的队列、重新声明 `profiles` 或 `include`，会触发 `frozen_entry_config`。错误信息会指出回调名称和字段。请在构建前通过入口或 profile 确定这些配置。

### 扩展执行边界校验 {#ast-validation}

每次解析器返回文档、`post-parse` 或 `pre-render` Hook 处理完文档、渲染器返回块列表时，Typeast 都会先检查结构，再交给下一个扩展。文档要包含 Pandoc API 版本数组、元数据映射和带类型标记的块列表。修改节点时保留属性三元组、链接目标和嵌套块列表的结构。其余文档语义由 Pandoc 处理。

AST Hook 应就地修改 `ctx.ast` 并返回 `None`。校验失败会中止本次构建。[结构化诊断](../reference/cli#extension-diagnostics)会指出出错的最内层扩展、源文件和字段，嵌套调用解析器时也能定位子模板。Python 调用方可捕获 `typeast.engine.DiagnosticError`，通过 `error.as_dict()` 获取相同字段。

布局声明的 `writes`、`validate` 和 `style_keys` 回调也在布局自身的执行边界内运行。即使某个 Hook 刚刚插入布局，声明回调抛出的错误仍指向对应的 Layout。参数检查器使用 `parameter-check` 阶段，输入提供器的打开和关闭使用 `input` 阶段。嵌套调用保留最内层的诊断。

### 延迟回填与校验 {#deferred-rendering}

使用 `ctx.defer(callback)` 回填需要等到全文渲染完成才能确定的内容，例如章节间的交叉引用。只在 Renderer 执行期间登记无参回调。子 Renderer 先于父 Renderer 执行，所有 Renderer 返回后，回调按登记顺序运行。回调可以原地补全已有节点，不能继续登记回调。

回调抛出异常会立即停止队列。诊断包含 `stage="defer"`、登记它的 Renderer 名称和源文件。整批回调执行完毕后，引擎统一校验最终 AST 和图片路径，再返回 Pandoc JSON 或生成 DOCX。若多个 Renderer 都参与了回填，最终校验只能确定损坏字段和入口，`extension` 为 `null`。可以通过[执行记录](../reference/build-report)查看哪些 Renderer 登记了回调。

### 在 AST Hook 中编辑顶层绑定

`ctx.ast["blocks"]` 包含带绑定的 Div 和 `.typeast-params` 参数块。在 `post-parse` 或 `pre-render` 中可以通过 `edit_bindings` 查看和修改顶层绑定。

已移除隐式调用的 `Plugin.prepare_markdown(parts, engine)`。请把变换逻辑迁入具名 `@post_parse`，在 `install` 中注册，并在原稿入口或 `defaults.yml` 中启用。下面的插件统一清理顶层笔记绑定标签两端的空白。

```python
from typeast import edit_bindings, post_parse


@post_parse("trim-labels")
def trim_labels(ctx):
    with edit_bindings(ctx) as bindings:
        for renderer_name, params, blocks in bindings:
            if renderer_name == "reading-note" and isinstance(params.get("label"), str):
                params["label"] = params["label"].strip()


class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(trim_labels)
```

```yaml
build:
  post-parse: [trim-labels]
```

在 `combined` 工作区的入口顶层加入以下 Div 即可试验。使用 YAML 参数块和引号保留标签两端的空格，供 Hook 处理。导出 Markdown 会保留空格。渲染入口时，`post-parse` 将标签值修剪为 `Check`。

````md
::: {renderer="reading-note"}

```{.yaml .typeast-params}
label: "  Check  "
```

Text
:::
````

正常退出上下文时自动写回修改。更深层嵌套的 Div 请直接通过 `ctx.ast["blocks"]` 编辑，避免同一步骤里同时通过两种视图改同一字段。

## 样式集（`StyleSet`）与自动注册

用 `StyleSpec` 声明单个样式，再组合成带唯一名称的 `StyleSet`：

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

核心规则：

- **自动收集依赖**：注册 `render_example` 时会自动登记 `BODY_STYLES`，并在展开后实际留存该渲染器（或其别名）时激活。
- **全局作用域**：直接执行 `engine.register(BODY_STYLES)` 可让样式集对整篇文档生效。
- **跨模块共享同一对象**：多模块复用时务必导入同一个 `StyleSet`/`StyleSpec` 实例；不同对象若出现同名样式集或重复样式键，会拒绝整批注册。
- **YAML 显式覆盖自动激活**：入口在 `docx.styles.<key>` 覆盖某样式或选择页眉样式时，会自动激活包含该键的全部样式集，即使对应渲染器本次未执行。
- **运行时读取**：在渲染器和布局中用 `ctx.styles[key]` 读取合并后的样式，用 `ctx.styles.display_name(key)` 读取显示名（支持传入字符串或 `StyleSpec`）。
- **合并优先级**：Python `StyleSpec` 默认值 < 工作区 `defaults` < 入口 `include` < 入口 `docx.styles`。

## 参数校验与资源路径工具

### 自定义参数校验器

在 `install(engine)` 中注册跨入口参数校验器：

```python
def validate_params(name, params, path, *, renderers):
    if params.get("strict") and "my-bibliography" not in renderers:
        raise ValueError(f"{path}: strict mode requires my-bibliography")


engine.register_parameter_check(validate_params)
```

- 校验整篇入口时，`renderers` 包含入口留存的全部渲染器名称（校验单个绑定或已被展开移除的中间模板时为空集合）。
- 发现冲突时抛出 `ValueError`。工作树与 Git 快照遵循相同的校验规则。

### 包内素材与 Pandoc 图片目标

```python
from typeast import image_target, resource_path

LOGO = resource_path(__file__, "assets/logo.png")
user_file = resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [image_target(LOGO), ""]]}
```

- 随插件分发的素材基于 `__file__` 解析；作者在文稿中传入的相对文件基于 `ctx.path` 解析。
- `expand()` 和 AST Hook 保留相对入口的本地图片路径。分派 Renderer 前，引擎统一把正文里的本地图片路径解析为编码后的绝对路径，保留查询串和片段。所有 Renderer 遵循相同规则。远程 URL 和数据 URI 保持原样。
- 扩展自行构造 Pandoc `Image` 节点时，必须使用 `image_target(path)` 编码绝对本地路径。

## 扩展元数据与双语包内文档

所有装饰器（`@parser`、`@renderer`、`@layout`、`template_alias` 和六阶段 Hook 装饰器）都支持可选的 `summary` 和 `docs` 参数：

```python
@renderer(
    "callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def render_callout(ctx):
    ...
```

- `summary`：单行简介，显示在 `typeast inspect` 总览表中（缺省取回调文档字符串首行）。
- `docs`：包内资源引用（`可导入包名::相对路径.md`），仅在按名查询 `typeast inspect <分类> <名称>` 时通过 `importlib.resources` 按需读取。
- **双语支持**：英文写入 `docs/callout.md`，简体中文放同目录 `docs/callout.zh-CN.md`。用户通过 `--lang zh-CN` 读取中文（无译文时自动回退到原文件）。
- **声明 package-data**：在 `pyproject.toml` 中把文档和素材打进发行包：

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "assets/*"]
```

发布前务必打包成 wheel（`uv build --wheel`），在独立虚拟环境中安装并用 `typeast inspect renderers <名称> --json` 检查 `detail.documentation`，防止 editable 安装掩盖遗漏的包内文件。
