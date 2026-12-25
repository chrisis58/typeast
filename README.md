# Typeast

Typeast 将 Markdown 文件组合为可编辑的 Word 文档。一个 wheel 包含三个子包，应用模板、样式与业务规则由工作区插件提供。

| 子包 | 职责 | 常用入口 |
| --- | --- | --- |
| [`typeast.engine`](src/typeast/engine/) | Markdown、Pandoc AST、DOCX 写出、扩展协议与执行记录 | `RenderEngine`、`renderer`、`post_parse` |
| [`typeast.workspace`](src/typeast/workspace/) | 配置和插件加载、检查、渲染、发布、构建报告、Word 自动化与 CLI | `inspect_pipeline`、`check`、`render`、`publish` |
| [`typeast.builtins`](src/typeast/builtins/) | 内置解析器、渲染器、布局、Hook 与默认注册清单 | `RENDER_EXTENSIONS`、`WORKSPACE_EXTENSIONS` |

- [扩展开发指南](EXTENDING.md)从零实现一个提示段插件，演示工作区注册、发布校验、文档组合和页眉排版。
- [渲染管线与公开接入点](src/typeast/README.md#渲染管线)说明 Markdown、Pandoc AST 和 DOCX 如何在各阶段之间传递。
- [构建命令](CLI.md)说明 `inspect`、`check`、`render`、`publish`、`verify` 和 `clean` 的用法、参数与输出。

用 `typeast check 入口.md --json` 定位组装错误。先用 `typeast inspect` 浏览扩展，再通过 `typeast inspect renderers markdown` 或 `typeast inspect parsers composable-markdown` 查询详情。用 `typeast inspect pipeline 入口.md --json` 确认配置中的调用顺序和范围。解析器、渲染器、别名和 Hook 用 `summary` 和 `docs` 提供简介与包内 Markdown，详见[扩展元数据与包内文档](src/typeast/README.md#扩展元数据与包内文档)和[查询命令](CLI.md#扩展发现与管线查询)。

## 许可证

Typeast 采用 [Apache License 2.0](LICENSE)（`Apache-2.0`）。

[Copyright 2026 Typeast Contributors](NOTICE)

第三方依赖遵循各自的许可证。`pypandoc-binary` 随附的 [Pandoc](https://pandoc.org/) 采用 GPL，分发包含该程序的安装包时需单独遵守其许可条款。

## 快速开始

使用 Python 3.10 或更高版本，在仓库根目录创建并激活虚拟环境。以下命令适用于 PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
typeast check examples/pages/report.md
typeast publish examples/pages/report.md
```

Linux 和 macOS 可用 `source .venv/bin/activate` 激活环境。安装时会一并安装带有 Pandoc 的 `pypandoc-binary`。[示例工作区](examples/workspace.yml)按[组合清单](examples/pages/report.md)中的顺序读取两份 Markdown，生成 `examples/output/report.docx` 和 `examples/output/report.build.json`。报告包含本地路径，分享前请检查其内容。

`python -m typeast` 可运行工作区命令。`python -m typeast.engine` 提供底层展开和导出功能。在 Windows 上使用 Word 自动化时，安装桌面 Microsoft Word 并运行 `python -m pip install ".[word]"`。示例不调用 Word。

## 构建与测试

完成快速安装后，在虚拟环境中运行以下命令。测试从已安装的 wheel 加载引擎。Git 审阅测试需要系统提供 Git。

```text
python -m pip install "setuptools>=77.0.3" wheel
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall --find-links dist typeast==0.2.0
python -m unittest discover -s tests -v
```

首次安装运行依赖和构建工具时可能需要联网。修改源码后重新构建和安装 wheel。回归测试使用临时工作区与虚构数据，默认跳过桌面 Word 的 PDF 导出测试。在已安装 Word 和可选依赖的 Windows 环境中，将环境变量 `TYPEAST_TEST_WORD` 设为 `1` 可启用该测试。

## 扩展开发

[内置扩展](src/typeast/builtins/__init__.py)通过 `engine.register(...)` 注册。应用可以在 `workspace.yml` 的 `plugins` 列表中用 `factory: module::callable` 指定工厂。工厂接收配置目录和选项，返回的插件在 `install(engine)` 中注册扩展。模板的 `build` 队列决定各阶段执行的步骤及顺序。参阅[资源引用](src/typeast/README.md#资源引用)、[Markdown 语法](src/typeast/docs/markdown.md)与[组合解析器](src/typeast/docs/compose.md)。

已导入的解析器、渲染器、模板别名和六个阶段的回调可通过 `engine.register(*handlers)` 统一注册，支持普通 Python 包中的相对导入。渲染器可用 `@renderer("example", styles=(BODY_STYLES,))` 声明[样式集依赖](src/typeast/README.md#样式集与自动注册)。注册时自动收集依赖，直接传给 `engine.register` 的 `StyleSet` 则对整篇文档生效。批次校验失败时，各项均不登记。文件式扩展仍可使用 `load_extensions`。在模板 frontmatter 中加入 `build.post-parse`（`[blank-compact]`） 即可在统一解析后的 Pandoc AST 中删除紧邻汉字或中文专用标点的普通空格。完整示例、渲染管线和自定义步骤见[核心渲染引擎文档](src/typeast/README.md)。

`ctx.params` 只提供当前实例的局部参数，来源包括模板 frontmatter、[Div 属性和 YAML 参数块](src/typeast/docs/markdown.md#列表布尔值和嵌套参数)。通过 `provide` 在模板或绑定上声明共享值，渲染器用 `ctx.inject("theme.color", default="black")` 读取。必须显式提供默认值。覆盖只作用于当前实例及其后代。样式查询用 `ctx.styles`。详见[共享参数与作用域](src/typeast/README.md#共享参数与作用域)。扩展自身的 `summary`、`docs` 用于查询说明。

扩展可从 `typeast.engine.metadata` 导入 `merge_metadata` 合并参数。`to_meta` 和 `from_meta` 用于和 Pandoc 交换元数据。`RenderEngine.render()` 和 `expand()` 的返回值仍为 Pandoc JSON，数值在这个边界转为文本。`metadata_mapping`、`metadata_list`、`metadata_bool` 和 `metadata_text` 读取指定类型的值，并在报错时显示传入的字段名。

## Python 调用与进度

`publish(source, profile="draft", progress=callback)` 和 `RenderEngine(progress=callback)` 接受一个同步消息回调。Renderer、Layout 和 Hook 用标准库 `logging.Logger` 实例 `ctx.log` 输出日志，进度回调同时接收这些消息。发布报告记录 `build_profile`、`timings_seconds` 和 `elapsed_seconds`。`layouts` [按声明的绑定汇总](CLI.md#构建报告)各个 Word 节上的调用，同名绑定分别计时。

从 `typeast.workspace` 导入 `render_bytes` 和 `publish`。`render_bytes(source)` 返回完成 `post-render` 的 DOCX 字节，不写出成品或报告。需要自动打开成品时，在入口或 profile 的 `build.post-publish` 中选择 `open-output`，例如 `publish(source, profile="interactive")`。打开失败时仍可从已报告的路径找到成品。配置示例见[构建命令](CLI.md#预检渲染和发布)。

## 后处理与 Word

入口可用 `build.pre-publish`（`[git-review, word-update]`）指定 Git 比对和 Word 更新的顺序。注册处理器的插件顺序与执行顺序无关。`--profile draft` 使用工作区或入口为该 profile 配置的队列。常规 Word 动作按队列位置运行，字段和布局步骤执行 Word 收尾。见[后处理注册](src/typeast/README.md#注册后处理器)。

## Word layout and field updates

Word export first refreshes all story fields and indexes, then runs application pagination callbacks. A callback that has already edited the open document may return `typeast.workspace.word.AppliedWordLayout(data)`; `data` must mirror that edit for subsequent layout scans. This result repaginates the existing document without closing it. The final saved Word bytes remain authoritative. This protocol contains no application-specific table rules. If a callback returns changed DOCX bytes, the builder reopens and repaginates that document while deferring further field/index updates until the application layout settles. Callbacks must use the current physical pagination; intermediate field caches may still be from the preceding full refresh. Once layout settles, all fields and indexes are refreshed again and callbacks recheck the resulting pagination. Callbacks opting into `accepts_loaded_docx` may receive mirror bytes from the last edit rather than a new save; their checks must use current Word page positions, not stale field caches. After a full refresh, eligible callbacks opting into `page_number_verification` can verify directory page numbers without rebuilding unchanged entries; any result change returns to full refresh. Acceptance still requires matching page counts and directory results, plus persisted directory caches verified on reopen.

A pagination callback can set `max_layout_changes` to override the default limit of 30 layout changes. The internal loop also allows layout-only settling passes; these do not count as full field updates. `word_export.passes` reports all loop passes, while `word_export.field_update_passes` records full refreshes. Progress distinguishes these phases. This scheduling is generic and contains no application-specific table or filename rules.


## 内容块尽量同页

使用 `keep-together` 围栏包围需要放在同一页的短内容：

```markdown
::: keep-together
**局部说明**

该分支的说明文字。
:::
```

普通 Markdown 也可以直接写 `::: keep-together`，直到配对的 `:::` 结束。内部可包含多个段落、列表、图片、公式或表格；嵌套围栏时，外层使用更多冒号。这个标签由核心 DOCX 导出统一处理，所有模板使用相同规则，不需要新增 frontmatter 配置。

块内保留原来的字体、缩进、编号和标题样式，只增加 Word 的段内不分页、与下段同页约束。块的末尾断开与后文的连接；嵌套块服从最外层的同页范围。当前页剩余空间不足时，Word 会尽量将整块移到下一页。内容超过一页时仍可能分页；显式分页符、分节或章标题的另页设置也仍然生效。应包围短内容，不用于禁止整章或长表分页。普通 Markdown 预览不会模拟这些 Word 分页效果。


## Font colors in DOCX styles

Set `font-color` under `docx.styles` to assign a fixed text color. Use a quoted six-digit hexadecimal RGB value, with an optional `#` prefix. This overrides the style's color from the reference DOCX, including theme tint or shade. Omit the setting to keep the existing style color.

```yaml
docx:
  styles:
    Heading 1:
      font-color: '000000'
```

## Renderer outputs

Renderers return Pandoc blocks and send section data through `ctx.section.export(key, value)`. Layouts receive the current section’s immutable snapshot as `ctx.exports`. The engine rejects conflicting writes. An explicit section owns every descendant’s contributions. Uncovered leaves each start a continuous section. An unowned container has `ctx.section is None`. The report keeps each contribution on its original invocation. Configuration lookup via `inject` remains separate.

Use `@renderer("chapter", section=True)` for an independent section. The `page_break` option accepts `"before"`, `"after"`, `"all"` or `"none"`. Its default is `"all"` for isolated sections and `"none"` otherwise. Set `render-disable-section=true` on an embedded instance to opt out of isolation and its implicit page breaks. Explicit page breaks still apply. Consecutive requests share one boundary.

Every invocation in the published `.build.json` tree includes `exports`, defaulting to `{}`. Keep sensitive data out of it. For dynamic headers with `page-layout`, export a nonempty `header-title`. The built-in Markdown renderer supplies one.

## Header styles in layout scopes

Use a `layout="page-layout"` Div with a leading YAML parameter block. Register native callbacks with `@layout` and inspect them with `typeast inspect layouts`. See the [layout contract](src/typeast/docs/layout.md).

````markdown
::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: Document
  right: {title: true}
  style: Header EN
```

Content

:::
````

A style-only layout can wrap a content layout or be nested inside it. Declare standard targets with `writes=LayoutTarget.HEADER_STYLE` or combine them with custom paths such as `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")`. Import `LayoutTarget` from `typeast`. Overlapping targets such as two header content bindings cause a `layout_conflict` diagnostic. Use sibling scopes to change content or restart page numbering. A style change alone preserves the counter.

## Header styles in template frontmatter

The built-in page layout supports selecting a shared paragraph style with `docx.header-style`:

```yaml
renderer: markdown
docx:
  header-style: Header EN
```

Define the actual fonts, size and spacing in shared `docx.styles` or the reference DOCX. The selection is a structural parameter and may be declared directly in Markdown. Empty, non-text, missing and non-paragraph style selections fail clearly.

In an assembly, a document-level selection supplies the default; the layout’s `header.style` may override it; the current part's `docx.header-style` takes highest priority. A part's selection does not leak into following parts. Static headers receive a section boundary when their style changes, and dynamic headers read one title per physical section. Header text and application-level privacy overrides continue to come from their existing configuration. Style changes preserve page-number format and continuation, including numbering inherited from native reference sections; explicit numbering restarts remain effective. Expanded Markdown replay retains the same selections.

For standalone exports, the selection styles existing reference headers while retaining text, fields and media. It does not generate header content. A style-only change in an assembly also preserves native header content and its relationships when creating an independent header story. Layout `header.style` support remains available for shared multi-part scopes; no special group or filename is required for an individual template.
