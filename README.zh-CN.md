# Typeast

[English](README.md) · **简体中文**

Typeast 将 Markdown 文件组合为可编辑的 Word 文档。一个 wheel 包含三个子包，应用模板、样式与业务规则由工作区插件提供。

| 子包 | 职责 | 常用入口 |
| --- | --- | --- |
| [`typeast.engine`](src/typeast/engine/) | Markdown、Pandoc AST、DOCX 写出、扩展协议与执行记录 | `RenderEngine`、`renderer`、`post_parse` |
| [`typeast.workspace`](src/typeast/workspace/) | 配置和插件加载、检查、渲染、发布、构建报告、Word 自动化与 CLI | `inspect_pipeline`、`check`、`render`、`publish` |
| [`typeast.builtins`](src/typeast/builtins/) | 内置解析器、渲染器、布局、Hook 与默认注册清单 | `RENDER_EXTENSIONS`、`WORKSPACE_EXTENSIONS` |

- [扩展开发指南](EXTENDING.zh-CN.md)从零实现一个提示段插件，演示工作区注册、发布校验、文档组合和页眉排版。
- [渲染管线与公开接入点](src/typeast/README.zh-CN.md#渲染管线)说明 Markdown、Pandoc AST 和 DOCX 如何在各阶段之间传递。
- [构建命令](CLI.zh-CN.md)说明 `inspect`、`check`、`render`、`publish`、`verify` 和 `clean` 的用法、参数与输出。

用 `typeast check 入口.md --json` 定位组装错误。先用 `typeast inspect` 浏览扩展，再通过 `typeast inspect renderers markdown` 或 `typeast inspect parsers composable-markdown` 查询详情。用 `typeast inspect pipeline 入口.md --json` 确认配置中的调用顺序和范围。解析器、渲染器、别名和 Hook 用 `summary` 和 `docs` 提供简介与包内 Markdown，详见[扩展元数据与包内文档](src/typeast/README.zh-CN.md#扩展元数据与包内文档)和[查询命令](CLI.zh-CN.md#扩展发现与管线查询)。

文档顶部的语言链接可在同一主题的两个版本之间切换。单项帮助默认使用英文。运行 `typeast inspect renderers markdown --lang zh-CN` 查看简体中文，或使用 `--lang en` 切回英文。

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
typeast check examples/pages/report.zh-CN.md
typeast publish examples/pages/report.zh-CN.md
```

Linux 和 macOS 可用 `source .venv/bin/activate` 激活环境。安装时会一并安装带有 Pandoc 的 `pypandoc-binary`。[示例工作区](examples/workspace.yml)按[组合清单](examples/pages/report.zh-CN.md)中的顺序读取两份 Markdown，生成 `examples/output/report.zh-CN.docx` 和 `examples/output/report.zh-CN.build.json`。报告包含本地路径，分享前请检查其内容。

`python -m typeast` 可运行工作区命令。`python -m typeast.engine` 提供底层展开和导出功能。在 Windows 上使用 Word 自动化时，安装桌面 Microsoft Word 并运行 `python -m pip install ".[word]"`。示例不调用 Word。

## 用 Cookiecutter 创建工作区

激活 Python 3.10+ 虚拟环境后，在 Typeast 仓库根目录运行以下命令。安装 `templates` 可选依赖后，即可用[工作区模板](templates/workspace/)在仓库旁创建独立项目。生成后无需用 Cookiecutter 构建文档。

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input language=zh-CN
cd ../my-report
typeast check pages/report.md
typeast publish pages/report.md
```

打开 `output/report.docx` 查看成品。正文放在 `pages/`，新增章节时复制 `templates/chapter.md`，再将新文件链接加入 `pages/report.md`。共享样式在 `defaults.yml` 中调整。

省略 `--no-input` 可交互选择目录名 `project_slug`、示例语言 `language` 和起步模式 `starter`。语言默认 `en`，可选 `zh-CN`。默认的 `markdown` 模式只使用内置功能。选择 `renderer` 可启用本地插件，示例中会使用带样式的提示段。在同一虚拟环境中回到 Typeast 仓库根目录，运行以下命令即可试用。

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=zh-CN
cd ../book-club
python -m pip install -e ./plugin
typeast inspect renderers reading-note
typeast publish pages/report.md
```

两种模式均提供双语 README，以及按所选语言和模式生成的 `AGENTS.md`。Markdown 模式保留未启用的插件示例，后续可直接开启，无需重新生成工作区。更多扩展方式见[扩展开发指南](EXTENDING.zh-CN.md)。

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

[内置扩展](src/typeast/builtins/__init__.py)通过 `engine.register(...)` 注册。应用可以在 `workspace.yml` 的 `plugins` 列表中用 `factory: module::callable` 指定工厂。工厂接收配置目录和选项，返回的插件在 `install(engine)` 中注册扩展。模板的 `build` 队列决定各阶段执行的步骤及顺序。参阅[资源引用](src/typeast/README.zh-CN.md#资源引用)、[Markdown 语法](src/typeast/docs/markdown.zh-CN.md)与[组合解析器](src/typeast/docs/compose.zh-CN.md)。

已导入的解析器、渲染器、模板别名和六个阶段的回调可通过 `engine.register(*handlers)` 统一注册，支持普通 Python 包中的相对导入。渲染器可用 `@renderer("example", styles=(BODY_STYLES,))` 声明[样式集依赖](src/typeast/README.zh-CN.md#样式集与自动注册)。注册时自动收集依赖，直接传给 `engine.register` 的 `StyleSet` 则对整篇文档生效。批次校验失败时，各项均不登记。文件式扩展仍可使用 `load_extensions`。在模板 frontmatter 中加入 `build.post-parse`（`[blank-compact]`） 即可在统一解析后的 Pandoc AST 中删除紧邻汉字或中文专用标点的普通空格。完整示例、渲染管线和自定义步骤见[核心渲染引擎文档](src/typeast/README.zh-CN.md)。

`ctx.params` 只提供当前实例的局部参数，来源包括模板 frontmatter、[Div 属性和 YAML 参数块](src/typeast/docs/markdown.zh-CN.md#列表布尔值和嵌套参数)。通过 `provide` 在模板或绑定上声明共享值，渲染器用 `ctx.inject("theme.color", default="black")` 读取。必须显式提供默认值。覆盖只作用于当前实例及其后代。样式查询用 `ctx.styles`。详见[共享参数与作用域](src/typeast/README.zh-CN.md#共享参数与作用域)。扩展自身的 `summary`、`docs` 用于查询说明。

扩展可从 `typeast.engine.metadata` 导入 `merge_metadata` 合并参数。`to_meta` 和 `from_meta` 用于和 Pandoc 交换元数据。`RenderEngine.render()` 和 `expand()` 的返回值仍为 Pandoc JSON，数值在这个边界转为文本。`metadata_mapping`、`metadata_list`、`metadata_bool` 和 `metadata_text` 读取指定类型的值，并在报错时显示传入的字段名。

## Python 调用与进度

`publish(source, profile="draft", progress=callback)` 和 `RenderEngine(progress=callback)` 接受一个同步消息回调。Renderer、Layout 和 Hook 用标准库 `logging.Logger` 实例 `ctx.log` 输出日志，进度回调同时接收这些消息。发布报告记录 `build_profile`、`timings_seconds` 和 `elapsed_seconds`。`layouts` [按声明的绑定汇总](CLI.zh-CN.md#构建报告)各个 Word 节上的调用，同名绑定分别计时。

从 `typeast.workspace` 导入 `render_bytes` 和 `publish`。`render_bytes(source)` 返回完成 `post-render` 的 DOCX 字节，不写出成品或报告。需要自动打开成品时，在入口或 profile 的 `build.post-publish` 中选择 `open-output`，例如 `publish(source, profile="interactive")`。打开失败时仍可从已报告的路径找到成品。配置示例见[构建命令](CLI.zh-CN.md#预检渲染和发布)。

## 后处理与 Word

入口可用 `build.pre-publish`（`[git-review, word-update]`）指定 Git 比对和 Word 更新的顺序。注册处理器的插件顺序与执行顺序无关。`--profile draft` 使用工作区或入口为该 profile 配置的队列。常规 Word 动作按队列位置运行，字段和布局步骤执行 Word 收尾。见[后处理注册](src/typeast/README.zh-CN.md#注册后处理器)。

## Word 排版与域更新

Word 先更新所有文档区域中的域和目录，再调用应用的分页回调。已直接修改打开文档的回调可以返回 `typeast.workspace.word.AppliedWordLayout(data)`，其中 `data` 必须反映该次修改，供后续排版检查使用。此时 Word 直接重新分页。若返回修改后的 DOCX 字节，构建器会重新打开文档。最终以 Word 保存的文件为准。

排版稳定前，域缓存可能仍是上次完整刷新的结果，回调需检查当前实际页码。启用 `accepts_loaded_docx` 后，回调可能收到上次修改的镜像。排版稳定后，Word 再次完整刷新并复查。支持 `page_number_verification` 的回调可跳过未变化的目录项，直接核查页码。结果变化会触发完整刷新。验收时核对总页数、目录结果及重新打开后保存的目录缓存。

分页回调可用 `max_layout_changes` 覆盖默认的 30 次排版调整上限。`word_export.passes` 统计全部轮次，`word_export.field_update_passes` 只统计完整刷新，进度会区分这两个阶段。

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

## DOCX 样式中的字体颜色

在 `docx.styles` 下设置 `font-color`。用引号包围六位十六进制 RGB 值，可选 `#` 前缀。指定颜色会覆盖参考文档的样式颜色及主题明暗设置，省略则保留原有颜色。

```yaml
docx:
  styles:
    Heading 1:
      font-color: '000000'
```

## 渲染器输出

渲染器返回 Pandoc 块，并通过 `ctx.section.export(key, value)` 写入节数据。布局从 `ctx.exports` 读取只读快照。同一节不能重复写入同名键。显式节接收全部后代的输出，未被覆盖的叶节点各自建立连续节，无所属节的容器满足 `ctx.section is None`。报告保留每次写入的来源。配置仍通过 `inject` 独立读取。

用 `@renderer("chapter", section=True)` 建立独立节。`page_break` 可选 `"before"`、`"after"`、`"all"` 或 `"none"`。独立节默认 `"all"`，其他情况默认 `"none"`。嵌入实例设置 `render-disable-section=true` 可取消独立节和隐含分页。显式分页仍生效，相邻分页请求合并。

`.build.json` 的调用树为每次调用记录 `exports`，默认为 `{}`，请勿写入敏感信息。`page-layout` 的动态页眉需要非空 `header-title`，内置 Markdown 渲染器会提供此字段。

## 布局作用域的页眉样式

用带有首个 YAML 参数块的 `layout="page-layout"` Div 声明布局。通过 `@layout` 声明原生回调，用 `typeast inspect layouts` 查询。详见[布局约定](src/typeast/docs/layout.zh-CN.md)。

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

只设置样式的布局可以包围内容布局，也能嵌套在其中。从 `typeast` 导入 `LayoutTarget`，用 `writes=LayoutTarget.HEADER_STYLE` 声明标准写入目标，也可用 `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")` 添加自定义目标。两个绑定都写页眉内容时会触发 `layout_conflict`。使用同级作用域可切换内容或重新编号。仅改样式保留原有计数。

## 模板元数据中的页眉样式

用 `docx.header-style` 选择已有的共享段落样式。

```yaml
renderer: markdown
docx:
  header-style: Header EN
```

字体、字号和段间距由共享 `docx.styles` 或参考 DOCX 定义。模板可直接选择样式。空值、非文本值、不存在的样式或非段落样式都会报错。

组合构建以文档级选择为默认值，布局的 `header.style` 可覆盖它，当前部件的 `docx.header-style` 优先级最高。部件的选择不会影响后续部件。静态页眉切换样式时建立分节边界，动态页眉按物理节读取标题。页眉内容和应用的隐私规则仍由原配置决定。切换样式保留页码格式、连续编号、从原生节继承的编号及显式重启设置。展开稿回放时保留选择。

单独导出时，该选项只设置现有页眉样式，保留文字、域和媒体。组合构建中，只改样式并建立独立页眉时，也保留原有内容和关联关系。多个部件可共享布局 `header.style`，单个模板无需特定分组或文件名。
