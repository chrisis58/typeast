# 如何选择插件接入点

[English](extension-points.md) · **简体中文**

先找到要处理的对象。读取历史版本、解析新语法、修改文档内容和设置 Word 版式各有对应的接入点。一个插件可以同时注册多种扩展。

## 按构建顺序选择

| 接入点 | 何时使用 | 交给下一步的结果 |
| --- | --- | --- |
| `@input_provider` | 选择整套输入，如 [`filesystem`](filesystem.zh-CN.md) 的本地文件或 [`git`](git-review.zh-CN.md) 的指定提交 | 上下文管理器提供 `BuildInput`，定位入口、配置和资源 |
| `@hook.pre_parse` | 在组合前调整入口，例如为单章追加文献链接 | 返回原来的或新的 `Template` |
| `@parser` | 识别一种原稿语法，例如 [`composable-markdown`](composable-markdown.zh-CN.md) 展开[组合链接](compose.zh-CN.md) | 返回 Pandoc AST |
| `@hook.post_parse` | 整理组合后的全文，例如[填入图表引用文字](numbered-references.zh-CN.md) | 就地修改 AST，结果随完整解析快照保存 |
| `@hook.pre_render` | 用当前资源准备本次渲染，例如[将 SVG 转成 PNG](svg-rasterize.zh-CN.md) | 在匹配 Transform 前更新 AST 工作副本 |
| `@renderer.transform` | 按选择器添加题注、应用样式或[标记逻辑节](section.zh-CN.md) | 按 `when="enter"` 或 `when="leave"` 编辑、替换或移除节点 |
| `@renderer.write` | Pandoc 写出 DOCX 后，调整匹配的原生段落或表格，例如[同页排版](keep-together.zh-CN.md) | 通过 `ctx.native` 或 `ctx.elements` 修改 Word 对象 |
| `@renderer.layout` | Writer 分节后，设置完整节的[页眉、页码或页边距](layout.zh-CN.md) | 修改 `ctx.section` 对应的 Word 节 |
| `@hook.post_render` | 对草稿和发布稿共同处理，例如统一检查脚注 | 读取 `ctx.data`，返回完整 DOCX 字节 |
| `@hook.pre_publish` | 仅在发布前验收、[审阅差异](git-review.zh-CN.md)或[刷新 Word 域](word-update.zh-CN.md) | 返回 DOCX 字节，或按声明执行 Word 操作 |
| `@hook.post_publish` | 取得实际发布路径后[导出 PDF](export-pdf.zh-CN.md) 或[打开成品](output.zh-CN.md) | 使用 `ctx.docx`，返回 `None` 或 `PostPublishResult` |

在 `[[tool.typeast.plugins]]` 中声明插件工厂，然后在 `Plugin.install(engine)` 中调用 `engine.register(...)` 注册扩展。每种扩展有自己的触发方式。

- 输入提供器由 `--input` 或 Python 的 `input=` 选择。
- Parser 由模板的 `parser` 或默认值选择。
- Hook 由入口的 `build` 队列调度，例如 `@hook.post_parse` 对应 `build.post-parse`。
- Renderer 由引擎按选择器匹配。

## 何时需要输入提供器

`@input_provider` 是工作区的高级接口。读取工作树或 Git 提交时直接使用现有功能即可。若同一入口需要从其他来源读取整套原稿、配置和资源，可以实现自己的提供器。宿主工作区注册提供器并选择输入。`RenderEngine` 和 `RenderPipeline` 只接收选定的文件。到 `pre-parse` 时，profile、输出设置和 Hook 队列已经确定。

在 `Plugin.install(engine)` 中可以一起注册提供器和 Hook。即使外层文档使用归档配置，`pre-publish` Hook 调用 `ctx.render_bytes(input="edition::approved")` 仍会复用宿主注册表。提供器的选项来自宿主，各文档保留各自的渲染选项。请在 `finally` 中释放资源。提供器无法抑制构建错误。如果文件写入或报告编码失败，同时清理也失败，请按顺序读取 `diagnostics`。构建错误排在前面，清理诊断的 `stage` 为 `input`，`extension` 指明提供器。可逐条检查 `input.identity` 来定位相应版本。嵌套调用 `ctx.render_bytes(..., role="baseline")` 时，内层错误的 `input.role` 为 `baseline`，外层清理错误保留自己的输入信息。

仅清理失败时，命令仍以 `1` 退出。使用 `--json` 时，查看 `parse -o` 的 `output` 确认已导出的 AST，查看 `render` 或 `publish` 的 `outputs` 确认已写出的文件。管线检查保留 `coverage.executed` 和 `warnings`，`coverage.planned` 为空。无需为恢复这些信息重新执行回调。

假设要把当前提交里的 CSV 转成 Word 表格。`git` 提供器选择该提交的文件，Parser 把 CSV 解析成 Pandoc `Table`，Write 规则再调整表头边框。只新增 CSV 语法时，写一个 Parser 即可。

```sh
typeast inspect inputs
typeast inspect inputs filesystem --lang zh-CN
typeast inspect inputs git --lang zh-CN
typeast render manuscript/main.md --input git::HEAD
```

省略 `--input` 等效于 `--input filesystem`。工作区内置的 `git` 提供器在临时目录中打开指定提交，保留当前工作树。`--input git::HEAD` 选择要构建的目标，`--diff-base HEAD~1` 为已启用的 `git-review` 指定比较基线。两者可独立使用，详见 [Git 输入与差异审阅](git-review.zh-CN.md)。

## 何时修改 AST

将同一份完整解析快照渲染两次，可以区分三类工作。

- **`post-parse` 决定文档包含什么。** 将要复用的结果写入 AST、元数据或作用域参数。恢复快照时直接使用这些结果。
- **`pre-render` 决定本次渲染需要准备什么。** 根据当前资源准备工作副本。恢复快照后会重新执行这一步。
- **Renderer 决定文档如何呈现。** 引擎按选择器将规则应用到 AST 节点、Word 对象或完整节。

两种 AST Hook 都能通过 `ctx.view` 查询单个章节，Renderer 也能用 `:root` 匹配全文。以交叉引用为例，解析结果可以保留目标 ID。若编号取决于本次变换后的节点顺序，在 Transform 中收集目标，再用 `ctx.defer(...)` 补齐前向引用。延迟回调在全部 Transform 之后、匹配 Write 和 Layout 之前执行。

## 配套接口

下面的能力附着于插件注册或已有阶段，无需另加 Hook 队列。

| 需求 | 接口与使用时机 |
| --- | --- |
| 校验来源参数 | `engine.register_parameter_check(...)` 注册轻量检查，`engine.validate_parameters(...)` 可单独调用。只对胜出的根布局生效时传入 `root_layout=`。 |
| 提供共享样式 | 用 `StyleSpec` 和 `StyleSet` 定义样式，通过 `engine.register(...)` 注册样式集，或用 `engine.register_styles(...)` 注册单项或整组。规则的 `styles=` 可声明依赖。 |
| 暴露参数和帮助 | Parser、Renderer 和 Hook 用 `cli=` 与 `CliOption` 声明参数，通过 `ctx.meta.param(...)` 读取。各类装饰器都支持 `summary=` 和 `docs=`。 |
| 组合子稿 | Parser 用 `ctx.load_template(...)` 加载子稿，用 `ctx.parse(...)` 按子稿的解析器生成 AST。 |
| 声明额外的快照资源 | 在 `pre-parse`、Parser 或 `post-parse` 中调用 `ctx.resources.add(...)`，例如登记渲染时使用的文献库。 |
| 协调多条渲染规则 | 对同一操作使用相同的 `key=`。在本次渲染中用 `ctx.local` 保留节点状态，用 `ctx.state` 跨规则共享数据。 |
| 让 Layout 使用章节信息 | Transform 用 `ctx.section.mark()` 标记节，用 `ctx.section.export(...)` 传递标题。Layout 通过 `ctx.exports` 读取，按需用 `validate=`、`writes=`、`style_keys=` 和 `docx_keys=` 声明校验、写入目标、样式和选项。 |
| 选择发布前的处理方式 | 字节检查可声明 `read_only=True`。操作桌面 Word 用 `requires_word=True`，需要分页回调时再加 `layout=True`。在 `pre-publish` 中可用 `ctx.render_bytes(...)` 将另一份输入独立渲染到 `post-render`。 |

### 同步回调与报告 {#synchronous-callbacks}

插件工厂、`install(engine)`、参数校验、Renderer、Hook、Parser 和 `ctx.defer()` 使用同步函数。回调把本应完成的工作作为协程或生成器返回时，Typeast 会停止并指出对应扩展。延迟回调失败时可看到注册它的 Transform。`writes=` 等布局参数仍可提供可迭代对象。输入提供器使用同步上下文管理器。

`ctx.report` 每层对象都用字符串键。请写入 UTF-8 文本、有限数值和其他 JSON 值。记录文件名可写 `ctx.report["source"] = ctx.path.name`。替换成品前，Typeast 会检查此前收集的统计，并指出无效数据的来源和字段，例如 `report.rows[0].size`。选项候选值和样式中的数值也必须有限。

版本 3 的 `.build.json` 按阶段把每次 Hook 调用写入 `hooks`，同名项保留执行顺序。`post-publish` 返回的 `message`、`outputs` 与插件统计 `report` 同级。按完整标识在 `renderer.definitions` 中查找 Renderer 的定义，调用记录见 `renderer.transform`、`renderer.write` 和 `renderer.layout`。Renderer 统计为空时省略 `report`。

`@hook.post_publish` 可返回 `None` 或 `PostPublishResult`。只需提供说明时可返回 `PostPublishResult("已检查")`。保存一个文件后，返回 `PostPublishResult("已保存", (path,))`。`message` 是字符串，`outputs` 是 `pathlib.Path` 元组，默认值为 `()`。说明和路径都要能编码为 UTF-8。路径不能含空字符（`NUL`）。

返回值无效时，`invalid_post_publish_result` 会指出 `result`、`result.message`、`result.outputs` 或具体的路径项，例如 `result.outputs[1]`。Typeast 不登记这组路径。若只有 `ctx.report` 无效，调用仍会失败，但[已登记的产物](output.zh-CN.md)会保留。

安装的 wheel 提供类型标注。`workspace.publish()` 接收入口路径。使用 `workspace.render()` 或 `workspace.render_bytes()` 复用 `ParsedDocument` 时，在解析阶段选择 profile 和输入来源。

### 使用编译后的插件

`@parser`、`@renderer.*`、`@hook.*` 和 `@input_provider` 都可以直接装饰编译后的回调。回调必须可调用、允许写入声明属性，且只能声明一次。装饰器返回原对象。没有 `__name__` 的 Renderer 回调需显式指定 `name=`。例如用 Cython 编译插件类时，使用支持 Python 属性和方法绑定的 `def` 与 `binding=True`。

将匹配当前 Python 和平台的 wheel 安装到运行 Typeast 的环境。在 `[[tool.typeast.plugins]]` 中设置 `factory = "demo_notes.plugin::Plugin"`，省略本地 `path`。插件仍在 `install(engine)` 中注册回调。要随包提供预设和离线帮助，需将 YAML 和 Markdown 文件打入 wheel。用 `typeast inspect renderer transform::guide-note --json` 核对注册信息。若运行时无法读取签名，`detail.signature` 为 `null`，仍可查看 `summary` 和 `docs`。

### 报告可继续处理的问题 {#callback-warnings}

Parser、Renderer 和生命周期 Hook 在遇到问题但仍能继续时，可以调用 `ctx.warn(code, message, *, path=None, field=None, hint=None, line=None, column=None)`。例如，Transform 改用文档默认样式时可以调用 `ctx.warn("unknown_tone", "已采用文档默认样式", field="tone", hint="请选择 info 或 caution。")`。请提供稳定的警告码和可读的说明。行号与列号从 1 开始，未知时省略。

Typeast 自动补齐阶段、扩展和来源路径。规则命中的节点记录在 `origin` 中。`ctx.defer(...)` 回调的阶段为 `defer`，仍可定位登记它的 Transform。可以用 `path=` 指明具体素材。`post-publish` 默认指向实际发布的 DOCX。

普通日志用 `ctx.log.warning(...)`，单次调用的统计写入 `ctx.report`，需要中止时用 `raise DiagnosticError(...)`。只有实际执行的回调才可能发出警告。对比 `typeast inspect pipeline manuscript/main.md --final --json` 与 `typeast publish manuscript/main.md --quiet --json`，后者还会执行 DOCX 处理和发布步骤。即使构建成功也请查看 `warnings`。进度事件通过 `event.diagnostic` 携带相同的结构化警告。

### 用现有节点生成文档

解析器可用 `ctx.document()` 创建空文档，或通过 `ctx.document(blocks=[table], meta=metadata)` 传入原生 Pandoc 块和带类型标签的元数据。每次解析入口时，管线复用首次取得的 Pandoc API 版本。联合读取和通过校验的 `ctx.parse(child)` 结果都能提供版本，父模板和后续子模板无需重复探测。若尚无版本，管线按需探测一次。

同一次解析中，`pandoc-api-version` 的前两项必须一致，补丁版本可以不同。遇到冲突时，`invalid_parser_result` 会标明解析器、文件和双方的版本。请用兼容的读取器重新生成节点。

### 版心宽度

需要指定纸张和版心时，在转换前设置 `docx.page-size` 和 `docx.margin-cm`。Writer 先从 `docx.reference-doc` 首节读取缺失的尺寸，仍有缺项时使用[页面默认值](layout.zh-CN.md#paper-defaults)。双面装订可用 `{top: 2, bottom: 2.5, inside: 3, outside: 1.5}`，固定左右边距则将 `inside` 和 `outside` 换成 `left` 和 `right`。Writer 缩放图片时会计入参考文档的装订线。装订线对页眉和页码的影响见[区域排版](layout.zh-CN.md)。在 Layout 中事后调整节的边距不会改变已放置的图片尺寸。

### 为匹配的段落单独设置格式 {#native-formatting}

用 `docx.styles` 设置可复用的样式。遇到 YAML 没有对应选项的 Word 属性时，可以用 Write 规则直接修改匹配的对象。例如，只对零件编号关闭拼写和语法检查，其余正文和共用段落样式保持不变。

```markdown
::: {.part-number}

AX-2048 **Rev B**

:::
```

```python
from docx.text.paragraph import Paragraph
from typeast import WriteContext, renderer


@renderer.write("Div.part-number > Para", name="part-number")
def part_number(ctx: WriteContext) -> None:
    paragraph = ctx.native
    if isinstance(paragraph, Paragraph):
        for run in paragraph.runs:
            run.font.no_proof = True
```

用 `engine.register(part_number)` 注册规则。Pandoc 生成 DOCX 后，Write 规则可以用 `ctx.native` 访问单个段落或表格，用 `ctx.elements` 访问一组对象。

**一次修改会影响哪里？** 选择器决定哪些节点会触发规则，修改的 Word 对象决定格式会影响哪些内容。

| 操作 | 影响范围 |
| --- | --- |
| `run.font.no_proof = True` | 只跳过当前文字片段的拼写和语法检查，其他片段保留原有设置。 |
| `paragraph.paragraph_format.keep_together = True` | 只让当前段落内的各行保持在同一页。 |
| `paragraph.style = "Parts"` | 只给当前段落应用已有的 Parts 样式。 |
| `paragraph.style.font.no_proof = True` | 修改共用样式的定义。其他继承此设置的段落也会受到影响，包括选择器没有命中的段落。 |

可复用的样式定义优先放在 `docx.styles` 或参考 DOCX 中。设置完整节时，在 `@renderer.layout` 中修改 `ctx.section`。该规则还可以用 `ctx.document` 访问整篇文档。

### 可编辑图表与共享样式

在 Write 中把原生图表关联到所在的 Word 部件，把内嵌数据关联到图表本身。Typeast 在 DOCX 输出边界检查图表。内部关联断开或缺少内容类型声明时返回 `invalid_docx`，通过 `field` 定位部件。仅使用缓存值时可以省略 `externalData`。引擎不会访问外部工作簿或判断数据是否正确。

在 `docx.styles` 或 `StyleSpec` 中设置 `small-caps` 和可正可负的 `letter-spacing-pt`。段落的 `tab-stops` 为列表，例如 `[{position-pt: 120, alignment: right, leader: dots}]`。表格里的数字可使用 `decimal` 对齐。设为 `[]` 可移除样式直接设置的制表位。

### 表格样式与行高

Writer 在 Write 前按 Word 样式的 `style_id` 记录 `body-row-min-height-cm`，在 Layout 后按表格最终的样式 ID 应用默认值。样式改名后仍保留原值，其他 ID 的样式复用旧名时不会继承该值。Writer 跳过已删除的样式 ID。重复表头、显式高度和显式自动行高不受影响。将 `row.height` 和 `row.height_rule` 都设为 `None` 可恢复样式默认值。
