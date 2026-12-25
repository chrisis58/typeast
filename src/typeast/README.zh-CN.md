# Typeast 渲染引擎

[English](README.md) · **简体中文** · [完整在线文档站](https://chrisis58.github.io/typeast/zh-CN/)

Typeast 基于 Python 3.10+ 和 Pandoc 解析 Markdown、展开模板、处理文献引用，并通过 `python-docx>=1.1` 写出可编辑的 Word（`.docx`）文档。

- [`RenderPipeline`](engine/pipeline.py) 为极简核心管线，只注册调用方显式传入的扩展。
- [`RenderEngine`](engine/__init__.py) 预注册 `RENDER_EXTENSIONS`（`markdown`、`composable-markdown`、`page-layout`、`blank-compact`、`svg-rasterize`），适合独立渲染。
- [`typeast.workspace`](workspace/__init__.py) 在此基础上增加 `WORKSPACE_EXTENSIONS`（`git-review`、`word-update`、`close-output`、`export-pdf`、`open-output`）、`workspace.yml` 加载、插件机制、输出锁、构建报告与 CLI。

扩展装饰器与上下文类型均可直接从顶层 `typeast` 导入。完整专题指南与配置参考表见[在线文档站](https://chrisis58.github.io/typeast/zh-CN/)（源码位于 [`docs/zh-CN/`](../../docs/zh-CN/)）。

## 渲染管线

**实线边框**表示发布的五个内置阶段，**虚线边框**表示 Hook 队列。每个队列只运行入口有效 `build` 配置中选中的步骤。

![Typeast 阶段、Hook 队列与 check/render/publish 停止边界](docs/pipeline.zh-CN.svg)

| 阶段 | 处理内容 | 命令边界 |
| --- | --- | --- |
| **INIT** | 读取 `workspace.yml`、定位入口、校验 Pandoc、注册内置扩展，并调用各插件的 `install(engine)`。 | 注册后校验引用 |
| **LOAD** | 合并工作区 `defaults`、YAML `include`、入口 frontmatter 与 `--profile`，解析别名、输出路径与有效队列。 | `parser: composable-markdown` 选中组合解析器与 `markdown` 渲染器 |
| **PARSE** | 运行 `pre-parse`、调用选中的 `@parser`（递归装配子模板），并对完整 Pandoc AST 运行 `post-parse`。 | `check` 与 `inspect pipeline` 在工作区 AST 准备后结束 |
| **RENDER** | 运行 `pre-render`、解析激活的 `StyleSet`、自底向上调用 `@renderer`、执行 `ctx.defer()`、由 Pandoc 打包 DOCX、应用样式与物理节、执行 `@layout`，最后运行 `post-render`。 | `render` 写出中间稿 DOCX |
| **PUBLISH** | 运行 `pre-publish`（Git 差异审阅、Word 域与分页自动化），在输出锁保护下写出 DOCX 与 `.build.json`，再以实际路径运行 `post-publish`。 | `publish` 完成全流程发布 |

跨文件引用、锚点去重与子包分层详见[渲染管线与核心架构](../../docs/zh-CN/extending/architecture.md)。

## 展开稿

运行 `python -m typeast.engine entry.md -o expanded.md` 可生成自包含的展开 Markdown，将每个装配部件转为显式 `::: {renderer="..."}` Div，携带首个 `{.yaml .typeast-params}` 块、`typeast.context.source`、保留的 `provide` 作用域与布局绑定。

回放展开稿时自动跳过已消费的源码与 AST 队列（`pre-parse`、`post-parse`、`pre-render`），并按 `typeast.expanded` 核对 profile。详见[展开 Markdown 与回放](../../docs/zh-CN/extending/architecture.md#展开-markdown-与回放)和[Markdown 正文](docs/markdown.zh-CN.md)。

## 资源引用

配置与扩展统一使用 `::` 分隔资源与成员：

- YAML 选择性子树导入：`include: identity.yml::profile.codes`
- 插件工厂：`factory: example.plugin::Plugin`
- 独立验收回调：`validator: example.word::verify`
- 包内扩展帮助：`docs="example::docs/note.md"`

配置优先级、YAML `include` 与 `provide`/`ctx.inject` 详见[工作区与配置体系](../../docs/zh-CN/guide/workspace-and-config.md)。

## 构建配置

只有**入口**合并后的有效 `build` 配置控制 Hook 队列（`pre-parse`、`post-parse`、`pre-render`、`post-render`、`pre-publish`、`pre-publish-append`、`post-publish`）、`output-subdir`、`output-filename` 和 `read-only`。可在顶层 `profiles` 中定义命名覆盖并通过 `--profile NAME` 切换。

- 完整配置指南：[工作区与配置体系](../../docs/zh-CN/guide/workspace-and-config.md)
- 完整 DOCX 与样式属性速查：[DOCX 配置与样式速查](../../docs/zh-CN/reference/docx-options.md)

### 发布后处理

用 `@post_publish("name", requires_word=False)` 声明发布后动作，并通过 `build.post-publish` 启用（内置 [`export-pdf`](docs/export-pdf.zh-CN.md)、[`open-output`](docs/output.zh-CN.md)）。回调通过 `PostPublishContext` 读取实际的 `ctx.docx` 与 `ctx.build_report` 路径，返回 `PostPublishResult(message, outputs=())` 或 `None`。

### 独立验收

在 `workspace.yml` 中配置 `validator: 模块::可调用对象`，然后运行 `typeast verify path/to/file.docx`。回调接收 `(source, output, report, pdf)` 四个路径（对应 `*-word.docx`、`*-word-check.json`、`*-word.pdf`）。

## 扩展元数据与包内文档

所有扩展装饰器均支持可选的 `summary`（单行简介）与 `docs`（`可导入包名::相对路径.md`），由 `typeast inspect` 通过 `importlib.resources` 按需读取。简体中文译文以 `.zh-CN.md` 放在同目录（如 `callout.zh-CN.md`），并在 `[tool.setuptools.package-data]` 中声明打包。

包内内置帮助源文件位于 [`docs/`](docs/)：

- [markdown.zh-CN.md](docs/markdown.zh-CN.md) · [compose.zh-CN.md](docs/compose.zh-CN.md) · [layout.zh-CN.md](docs/layout.zh-CN.md)
- [blank-compact.zh-CN.md](docs/blank-compact.zh-CN.md) · [svg-rasterize.zh-CN.md](docs/svg-rasterize.zh-CN.md) · [git-review.zh-CN.md](docs/git-review.zh-CN.md)
- [word-update.zh-CN.md](docs/word-update.zh-CN.md) · [export-pdf.zh-CN.md](docs/export-pdf.zh-CN.md) · [output.zh-CN.md](docs/output.zh-CN.md)

## 注册生命周期接入点

在 `install(engine)` 中通过 `engine.register(*handlers)` 原子化注册解析器（`@parser`）、模板别名（`template_alias`）、渲染器（`@renderer`）、布局（`@layout`）、`StyleSet` 以及六阶段 Hook（`@pre_parse`、`@post_parse`、`@pre_render`、`@post_render`、`@pre_publish`、`@post_publish`）。

- 在 `post-parse` / `pre-render` 中可用 `with edit_bindings(ctx) as bindings:` 编辑顶层绑定。
- 向下共享参数用 `provide` / `ctx.inject(key, default=...)`；单次渲染临时状态用 `ctx.state`；渲染器向布局传递节级数据用 `ctx.section.export(...)` → `ctx.exports`。
- 用 `ctx.log`（标准库 `logging.Logger`）输出进度日志，用 `ctx.report` 记录 JSON 统计。

详见[生命周期 Hook、样式集与打包](../../docs/zh-CN/extending/lifecycle-and-hooks.md)与[扩展开发指南](../../EXTENDING.zh-CN.md)。

## 注册后处理器

- `@post_render(name)` 接收 `PostRenderContext(data, log, report)` 并返回 DOCX `bytes`（`render` 与 `publish` 均执行）。
- `@pre_publish(name, requires_word=False, layout=False, read_only=False)` 接收 `PrePublishContext`（含 `ctx.entry_metadata`、`ctx.destination`、`ctx.writers`，以及常规 Word 步骤的 `ctx.document`）。
- 声明 `requires_word=True, layout=True` 可返回迭代式 Word 分页回调，接收 `(saved_bytes, document)` 并返回 `None`、`AppliedWordLayout(data)` 或替换后的 `bytes`。

详见[后处理与 Word 自动化](../../docs/zh-CN/extending/word-and-postprocess.md)与[Python API 参考](../../docs/zh-CN/reference/python-api.md)。
