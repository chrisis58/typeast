# Typeast 文档渲染引擎

[English](README.md) · **简体中文**

Python 3.10+ 和 Pandoc 负责解析 Markdown、展开模板、处理引文并写入 DOCX。启用 Word 样式或分节配置时，需要在同一个 Python 环境安装 `python-docx>=1.1`。

[核心管线](engine/pipeline.py) `RenderPipeline` 仅注册调用方传入的扩展。[`RenderEngine`](engine/__init__.py) 在此基础上装入内置的渲染扩展，适合独立渲染。需要加载 `workspace.yml`、工作区插件和发布步骤时使用 [`typeast.workspace`](workspace/__init__.py)。[内置实现](builtins/) 按 `parsers`、`renderers` 和 `hooks` 等类别分目录维护。直接使用 `RenderPipeline` 时，需同时注册解析器和渲染器，例如从 `typeast.builtins` 引入 `markdown` 解析器。

扩展开发使用 `typeast` 顶层装饰器。安装与示例见[快速开始](../../README.zh-CN.md#快速开始)。

将下列内容保存为 `source.md`：

```markdown
---
build:
  post-parse: [blank-compact]
---

# 排版 示例

使用 Demo Model 处理数据。Let $x$ be positive.
```

在该文件所在目录运行：

```powershell
python -m typeast.engine source.md -o example.docx
python -m typeast.engine source.md -o example-expanded.md
```

输出路径须未被占用。标题中的普通空格和正文中紧邻汉字的普通空格会删除，英文词组及英文公式两侧的分词空格保留。源文件保持原样；展开稿可直接生成 DOCX，也可作为另一个 `composable-markdown` 清单的子模板。

## 渲染管线

下图是 `typeast publish` 的完整路径。`check` 和 `render` 使用同一套工作区配置，并分别在解析后、渲染后结束。各命令的参数和输出见[构建命令](../../CLI.zh-CN.md)。

```mermaid
flowchart TD
    Source["workspace.yml、入口 Markdown、命令参数"] --> Init["INIT 初始化与注册"]
    Init --> Load["LOAD 合并配置并解析模板别名"]
    Load --> PreParse["pre-parse 依次变换入口 Template"]
    PreParse --> Parse["PARSE 由 Parser 生成 Pandoc AST"]
    Parse --> PostParse["post-parse 处理 Pandoc AST"]
    PostParse --> PreRender["pre-render 准备 AST 和渲染资源"]
    PreRender --> Render["RENDER 分派渲染器，经 Pandoc 写出 DOCX"]
    Render --> PostRender["post-render 整理中间 DOCX"]
    PostRender --> PrePublish["pre-publish 处理 DOCX 或调用 Word"]
    PrePublish --> Publish["PUBLISH 写出成品 DOCX 和构建报告"]
    Publish --> PostPublish["post-publish 处理实际写出的成品"]
```

| 阶段 | 输入与结果 | 阶段边界 |
| --- | --- | --- |
| INIT | 读取工作区配置，定位入口，检查 Pandoc。引擎注册内置扩展，再由插件的 `install(engine)` 登记解析器、渲染器、别名、样式和 Hook。 | 注册完成后校验扩展引用。 |
| LOAD | 读取 Markdown，合并 YAML include、frontmatter、适用的工作区默认配置和所选 profile。随后解析模板别名，读取入口输出设置和所需队列。 | `parser: composable-markdown` 选择 `composable-markdown` 解析器和 `markdown` 渲染器。 |
| PARSE | 入口 `pre-parse` 队列传递 `Template`。选定的 Parser 读取最后返回的模板并生成文档，随后 `post-parse` 处理完整的 Pandoc AST。 | `check` 在 `post-parse` 和工作区 AST 准备回调完成后结束。 |
| RENDER | 先运行 `pre-render`，例如准备 SVG 资源。引擎为每次内容渲染创建 `RendererContext`，先处理嵌套渲染器，再把处理后的块交给父渲染器。全部渲染完成后执行 `ctx.defer(...)` 注册的回调。Pandoc 对最终 AST 执行 Citeproc、嵌入资源并打包 DOCX。CONTENT 阶段记录绑定边界，WRITE 阶段套用样式和建立物理节，LAYOUT 阶段调用排版扩展，再执行 `post-render`。 | `render` 把整理后的 DOCX 写为中间稿。 |
| PUBLISH | `pre-publish` 接收中间 DOCX，按队列执行 Git 比对、Word 更新等处理。构建器写出成品和报告，再向 `post-publish` 传入实际输出路径。 | `publish` 默认在内存中交接中间稿。`--keep-intermediate` 可另存发布前版本。 |

INIT 和 LOAD 由引擎管理，开放的队列接入点是图中的六个 Hook。PARSE 根据模板选择[一个解析器](#注册解析器和模板别名)，组合解析器可以继续调度子解析器。`render(ctx)` 是 RENDER 内部的内容分派接口。其调用次序由部件顺序决定，hook 的次序由有效队列决定。详见[生命周期接入点](#注册生命周期接入点)。

[内置扩展清单](builtins/__init__.py)通过 `engine.register(...)` 默认注册。底层 `RenderEngine` 注册 `RENDER_EXTENSIONS`，包括 `markdown` 和 `composable-markdown` 解析器、`markdown` 渲染器、`page-layout` 区域排版，以及 `blank-compact`、`svg-rasterize`。工作区 `WorkspaceEngine` 再注册 `WORKSPACE_EXTENSIONS`，包括 `git-review`、`word-update`、`close-output`、`export-pdf` 和 `open-output`。注册只决定可用范围，模板、别名和有效队列决定哪些扩展运行。

组装时可跨文件使用 Markdown 引用定义。比如 `a/use.md` 写 `![图][fig]`，`b/defs.md` 写 `[fig]: plot.png`，引擎读取 `b/plot.png`。

同一模板重复出现时，第一次保留显式锚点（例如 `#intro`），后续实例为冲突锚点加上部件 ID 前缀（例如 `#part-chapter-2--intro`）。实例内部的锚点链接随之更新；其他模板写 `#intro` 时仍指向第一次出现的位置。不同模板声明同一个全文 ID 时，错误信息列出两个来源。

## 展开稿

展开和手写 Markdown 共用 [Div 绑定语法](docs/markdown.zh-CN.md)。例如下面的部件等价于关联了 `markdown` 渲染器的子模板。Div 的 ID 和来源路径均可省略。

````markdown
::: {renderer="markdown"}

```{.yaml .typeast-params}
typeast:
  context:
    source: chapters/intro.md
docx:
  page-numbering: {format: decimal, start: 1}
```

正文

:::
````

只有 `renderer` 属性触发块分派。普通类名、ID 以及 YAML 代码示例均不会触发。构建报告按树记录绑定的位置和逻辑节归属。引擎先处理子绑定，再调用父渲染器，最后处理入口。`composable-markdown` 展开成相同的显式 Div，支持重复引用和嵌套组合。

`ctx.blocks` 接收去掉首个参数块后的正文。`ctx.params` 合并普通属性、YAML 和所选局部 profile。入口渲染器也只接收自己的局部参数。普通字段不会自动向下传递。模板、include 和参数块中的字符串都按纯文本读取，`"**示例**"` 保留星号。布尔值、数值、列表、映射和 `null` 对应 Python 原生值，编号请加引号。

### 共享参数与作用域

在工作区默认配置、入口、子模板或绑定的 YAML 参数块中声明 `provide`。下面的入口选择 `draft` 时，所有后代默认使用灰色，字号仍为 11。

```yaml
parser: composable-markdown
provide:
  theme: {ink: black, size: 11}
profiles:
  draft:
    provide:
      theme: {ink: gray}
```

渲染器从当前作用域读取共享值。每次读取都必须用关键字指定 `default`，允许显式传入 `None`。

```python
from typeast import renderer

@renderer("note")
def note(ctx):
    ink = ctx.inject("theme.ink", default="black")
    ctx.report["ink"] = ink
    return ctx.blocks
```

- 工作区默认配置与入口按常规配置顺序合并。入口统一选择 profile，子模板和嵌套 Div 可用同名 profile 覆盖各自的 `provide`。
- 声明作用于当前实例和整棵子树。进入子节点时递归合并映射，同名列表、标量或 `null` 整体替换。离开节点后，父级与兄弟节点仍看到各自的值。同一模板多次引用时分别计算。
- 用点分路径访问嵌套映射，映射键须为非空字符串且不能含点。路径缺失时才返回默认值，显式的 `false`、`0`、空字符串、空列表和 `null` 均有效。读取到的映射只读，列表转为元组。
- 引擎向下传递作用域，随后自底向上调用渲染器。父渲染器无需先运行，也没有运行时写入共享参数的接口。AST hook 可在渲染前修改声明。展开稿保留声明，交给 Pandoc 写出成品前移除 `provide`。

迁移旧扩展时，将原来从 `part.document_meta` 获取的共享业务字段移入 `provide`，改用 `ctx.inject`。当前模板的专属字段用 `ctx.params`。查询已解析的 Word 样式用 `ctx.styles[key]` 或 `ctx.styles.display_name(key)`，后者也接受 `StyleSpec`。跨部件引用登记等一次渲染中的可变状态仍使用 `ctx.state`。

插件可通过 `engine.register_parameter_check(callback)` 校验配置。函数签名为 `callback(name, params, path, *, renderers)`，分别接收渲染器名、当前参数、源路径及入口使用的渲染器名称集合。仅校验入口时提供非空集合，范围包括嵌套绑定。校验单个绑定和展开后消失的中间模板时集合为空。发现冲突时抛出 `ValueError`。若需改变共享参数或构建结构，请在相应的解析 hook 中处理。

### 展开与回放

展开稿保存生成时已合并的有效参数。`typeast.expanded` 标记已处理的展开稿，并记录生成时选用的 profile。回放可省略该名称或再次指定它。回放不再执行已消费的源码和 AST 队列，忽略默认配置及其 profile 中的 `parser`、`renderer`、`provide`、`pre-parse`、`post-parse` 和 `pre-render`。显式配置非空的源码或 AST 队列会报错。发布相关队列仍按入口配置处理。修改源码步骤或切换构建方案时，请用原入口重新生成展开稿。旧版的 `part-params` 和 `part-sources` 表已移除，旧展开稿也请重新生成。

## 资源引用

Typeast 用 `::` 分隔资源和要读取的成员。普通 YAML 文件路径仍表示完整导入。

| 位置 | 示例 | 用途 |
| --- | --- | --- |
| 模板或 YAML 的 `include` | `identity.yml::profile.codes` | 仅导入指定路径，保留原有键层级 |
| 工作区 `plugins[].factory` | `example.plugin::Plugin` | 加载 Python 模块中的插件工厂 |
| 工作区 `validator` | `example.word::verify` | 加载 Python 模块中的验收回调 |
| 扩展 `docs` | `example::docs/note.md` | 读取 Python 包内的 Markdown 资源 |

工作区配置和扩展声明中的旧单冒号引用需要改为双冒号。Git 审阅会在内存中转换旧快照中的工厂和验收回调。Python 打包工具在 `pyproject.toml` 中声明命令入口的语法不变。

## 引用 YAML 配置

所有模板的 front matter 都支持顶层 `include`，可指定单个 `.yaml` / `.yml` 文件，或按顺序列出多个文件：

```yaml
---
include:
  - config/common.yml
  - config/print.yaml
parser: composable-markdown
build:
  pre-publish: [git-review, word-update]
docx:
  styles:
    Body Text:
      size-pt: 12
---
```

单文件可写 `include: format.yml`。文件内容须为 YAML 映射；允许空文件、UTF-8 BOM 和标准 YAML 文档分隔符。被引用的 YAML 也可以声明 `include`。

如需筛选字段，在文件名后加 `::` 和点分路径。下面的模板会完整导入 `defaults.yml`，再从 `identity.yml` 读取 `profile.codes`。同级的 `profile.name` 不会随第二项导入。

```yaml
include:
  - defaults.yml
  - identity.yml::profile.codes
```

引擎先递归解析目标文件的 `include`，再选择指定子树，最后按原顺序合并。选择 `profile.codes` 得到 `profile: {codes: ...}`，值可以是映射、列表、标量或 `null`。可多次引用同一文件选取不同字段。路径逐级匹配映射键，不支持列表下标和键名中的字面点。空路径、空段、缺失字段或穿过非映射值都会报错。筛选只影响本次导入，其他来源中已有的字段仍然保留。

路径相对于声明 `include` 的 Markdown 或 YAML 文件解析。合并顺序为列表从前到后，最后由当前文件覆盖：映射递归合并，列表和标量整体替换，包括显式的 `false` 和空列表。可在 YAML 中定义 `renderer`；它在配置合并后选择。`include` 是加载指令，消费后不会作为普通参数传给渲染器，也不会残留在展开稿中；展开稿包含已合并的配置，可独立重放。

这里只调整 include 自身的路径基准，不重写配置值中的资源路径；例如 `docx.reference-doc` 仍相对于入口 Markdown 解析。不存在的文件、非 YAML 后缀、非映射内容、无效 include 类型及循环引用均会明确报错，并指出相关文件。普通的正文模板链接仍使用 Markdown 清单。

## 构建配置

入口的有效 `build` 配置决定各阶段的 hook 队列、输出路径和文件只读状态。`docx` 控制版式。

Div 属性和 `typeast-params` 参数块中的 `build` 及其所有子项都不会覆盖入口配置。引擎从所有渲染器的 `ctx.params` 中移除 `build`、`profiles`、`docx` 和 `provide`。扩展应使用自己的参数名，避免依赖这些构建字段。

下面的入口配置在 Word 更新前运行 Git 审阅，并指定成品文件名。

```yaml
build:
  pre-publish: [git-review, word-update]
  output-filename: "My report"
```

### 构建 profile

入口模板可以在顶层 `profiles` 声明命名覆盖。以下示例的默认队列执行 Git 审阅和 Word 更新，`draft` 输出到 `output/preview/`，省略 Git 审阅和 Word 更新，发布后直接打开。

```yaml
build:
  post-parse: [blank-compact]
  pre-publish: [git-review, word-update]
profiles:
  draft:
    build:
      output-subdir: preview
      pre-publish: []
      post-publish: [open-output]
```

`typeast publish layout.md --profile draft` 选择该配置。省略 `--profile` 时直接使用默认配置。profile 名称必须存在，`draft` 与其他名称遵循同样的规则。

先合并工作区默认配置、include 和入口字段，再把所选 profile 合并到入口 frontmatter，最后选择渲染器并解析别名。映射按键合并，标量和列表整体替换，空列表清空继承的队列。可覆盖 `renderer`、`docx` 或扩展字段。入口统一选择 profile 名称。每个子模板和嵌入式渲染器都可声明[同名的局部参数覆盖](docs/markdown.zh-CN.md#局部-profile-与来源路径)，缺少同名项时沿用自身参数。局部覆盖不能更改 `renderer`、`include` 或再嵌套 `profiles`。所有构建选项仅由入口决定。

若 profile 只需在入口的发布前队列末尾增加步骤，可设置 `build.pre-publish-append`。例如 `profiles.interactive.build.pre-publish-append: [close-output]` 在入口的 `build.pre-publish` 之后关闭旧成品窗口。原队列已有同名步骤时保留原位置。

`render` 和 `publish` 共用输出路径规则。`build.output-subdir` 为工作区 `output-dir` 下的相对目录，省略该字段时，`render` 默认写到 `<output-dir>/intermediate/`，`publish` 默认写到 `<output-dir>/`。两条命令都保留入口相对于 `source-root` 的子目录。`build.output-filename` 指定文件名，省略时沿用入口文件名。缺少后缀时自动补 `.docx`。工作区默认配置与模板合并后应用所选 profile，命令行 `-o` 可覆盖整个配置路径。

生成的中间和正式 DOCX 默认在写入目标路径前设为文件系统只读。用 `build.read-only: false` 允许编辑，可在模板、默认配置或所选 profile 中设置。构建报告记录本次发布的只读状态与文件校验值。重新发布时，Windows 上可替换经构建报告确认的上一版只读成品，遇到占用仍会编号另存。

profile 可覆盖中间稿的默认子目录和文件名。profile 名称不会自动出现在路径里。

```yaml
profiles:
  preview:
    build:
      output-subdir: preview
      output-filename: report.docx
```

在 `source-root` 根目录的 `layout.md` 上运行 `typeast render layout.md --profile preview`，会写出 `output/preview/report.docx`（工作区 `output-dir` 为 `output` 时）。如果该路径已存在，`render` 会报错。`publish` 遇到文件占用时会编号另存。

`render` 和 `publish` 都执行所选的 `build.post-render`。只有 `publish` 继续执行 `build.pre-publish`。`check` 和 `publish` 校验入口发布队列。`render` 和 `render_bytes` 不解析发布 Hook。`git-review` 和使用构建器 Word 会话的步骤必须放在 `pre-publish`。连续的普通 Word 动作共享一个会话并在动作间保存；`word-update` 和具备布局驱动的处理器执行目录、域和分页收敛。

从 `typeast.workspace` 导入 `render_bytes(source, *, config=None, profile=None, progress=None, historical=False)`，可在内存中取得完成 `post-render` 的 DOCX 字节。它不运行发布步骤，也不写中间稿、成品或报告。`historical=True` 用于读取历史配置，允许缺失的 profile 回退到该版本的默认配置。历史模式跳过输出队列校验，返回的字节仅用于比较，不能当作已验收的发布稿。

`git-review` 为干净工作树解析当前 HEAD 的 SHA，同时保留工作树作为渲染来源。目标与基准 SHA 相同且前面没有可能修改文档的发布步骤时，跳过基准渲染和比对。其他情况下，`git-review` 在自己的队列位置读取基准快照，调用 `render_bytes(..., historical=True)`，将基准与此时收到的目标 DOCX 做结构化 XML 比对，返回标注稿并将统计写入本次调用的 `ctx.report`。基准跳过全部发布阶段。目标上排在审阅之前的字节处理或 Word 操作都可能改变比对结果。建议把 `git-review` 放在 `pre-publish` 队首，让两版都以 `post-render` 的结果参与比较。

`--no-diff` 从本次有效队列移除审阅步骤，显式比较参数要求队列包含 `git-review`。历史 Git 快照可读取上一版合并的队列，也可读取旧版的 `build.preprocess` 和 `build.postprocess`。自动比对遇到已移除的基准配置时，会指出需要迁移的字段，在 `git-review` 的报告中记录 `skipped: legacy-configuration`，并继续发布当前内容。显式指定同一个旧基准会报错。插件可用 `typeast.engine.metadata.LegacyConfigurationError` 标记已移除的配置字段。底层 `RenderEngine` 和 `render_docx` 只负责渲染。

### 保留中间 DOCX

`render` 会把 `post-render` 完成后的 DOCX 写到配置路径。执行 `publish layout.md --keep-intermediate` 时，也可在进入 `pre-publish` 前保存同一份中间结果，供检查发布前的内容和版式。

保留路径固定在工作区 `<output-dir>/intermediate/` 下，沿用入口的相对子目录及有效的 `build.output-filename`。命令行 `-o` 只覆盖成品路径。中间稿遇到同名文件或与成品路径重合时会编号另存。发布成功后，构建报告的 `intermediate_output` 记录中间稿的实际路径。发布前处理失败时，已写出的中间稿可以用于排查。

### 模板预检

```text
typeast check layout.md
typeast check layout.md --profile draft
```

`check` 使用与构建相同的工作区、插件、YAML include 和 profile 解析，支持 `--config`。它检查入口、组装部件和显式 Div 绑定的渲染器是否已注册、子模板是否可读取、组装是否存在循环，以及有效的前处理与入口后处理队列是否合法。成功返回 0，检查失败返回 1。

检查依次加载配置、运行 `pre-parse`、调用 Parser 解析模板和动态子模板，再运行 `post-parse`。SVG 栅格化等 `pre-render` 步骤从 `render` 开始执行。预检不渲染 DOCX，也不运行 Git 比对或 Word。

用 `check --json` 可读取结构化错误。需要查看已解析的别名、动态模板、队列和预定输出时，使用 [`inspect pipeline`](../../CLI.zh-CN.md#扩展发现与管线查询)。同一个 `Template` 对象多次传给 `typeast.builtins.assemble` 时，每个实例独立持有参数，入口的 AST 队列不会随引用次数增加。

### 关闭旧 Word 窗口

内置 `close-output` 是 `pre-publish` 步骤。它在 Windows 中尝试关闭指向目标 DOCX 或其编号副本的已保存窗口。有未保存修改的窗口保留，目标仍被占用时按编号另存。它从 `engine.publish_destination` 读取预定路径。可在 `build.pre-publish` 中选择，或用 profile 的 `build.pre-publish-append: [close-output]` 追加到队尾。

### 发布后处理

`build.post-publish` 由入口或所选 profile 决定，可用 `[]` 清空。内置 [`export-pdf`](docs/export-pdf.zh-CN.md) 使用桌面 Word 导出同名 PDF，`open-output` 打开本次发布的 DOCX。[交互式 profile 示例](../../CLI.zh-CN.md#预检渲染和发布)展示了如何配合 `close-output` 使用。

需要桌面 Word 的发布后动作可声明 `requires_word=True`，供 `inspect` 识别依赖。发布后动作自行管理 Word 会话，回调参数保持不变。

用 `@post_publish("名称")` 声明回调，在插件的 `install(engine)` 中用 `engine.register(callback)` 注册。它接收 `PostPublishContext`，其中的 `docx`、`build_report` 是本次实际写出的绝对路径，`workspace` 和 `profile` 提供工作区及所选配置。目标正在被其他发布使用或因占用无法替换时，本次发布另存为带数字后缀的文件，两条路径都使用新文件名。发布和清理共用工作区根目录下的 `.typeast/locks/outputs.lock`。将规范化的实际输出绝对路径映射到 31 位偏移，非阻塞地锁定该偏移处的一个字节，无需写入或扩展文件。不同路径偶然映射到同一位置时按占用处理。发布进程持锁至最终报告写完，退出时操作系统释放区间锁。回调可返回 `PostPublishResult(message, outputs=())` 记录消息和衍生产物，也可以返回 `None`。

插件写入 `ctx.report` 的数据须可序列化为 JSON。路径应转为字符串，数值须有限。发布时先校验报告数据，再替换 DOCX。首次写入配套报告失败时，引擎在锁内尝试恢复原 DOCX 或移除本次新建的 DOCX。`clean` 会跳过正在发布的成品及关联报告。

发布后动作失败时命令以非零状态退出，后续动作停止，已写出的 DOCX 和构建报告保留。报告的 `post_publish` 数组记录实际运行的动作及失败原因。自动打开属于发布后动作，报告表示已请求打开，验收是否通过由校验器决定。

### 独立验收

`typeast verify <DOCX>` 读取工作区的 `validator: 模块::可调用对象`，把输入路径、`*-word.docx`、`*-word-check.json` 和 `*-word.pdf` 的预定路径传给回调。未配置 `validator` 时命令报错。验收规则和实际写出的产物由回调实现。

## 配置

### 样式集与自动注册

用 `StyleSpec` 定义单个 Word 样式，再用 `StyleSet` 将相关样式组织成具名集合。渲染器直接引用样式集对象。注册渲染器时引擎会自动登记依赖，多个渲染器可以导入并使用同一个对象。

```python
from typeast import StyleSet, StyleSpec, renderer

BODY = StyleSpec("Example Body", "paragraph", display_name="示例正文",
                 options={"size-pt": 12, "line-spacing-pt": 20})
BODY_STYLES = StyleSet("example.body", styles=(BODY,))

@renderer("example", styles=(BODY_STYLES,))
def render_example(ctx):
    return [BODY.wrap(ctx.blocks)]

def install(engine):
    engine.register(render_example)
```

- `example.body` 是当前引擎内唯一的样式集名称。名称用字母、数字、下划线或短横线组成，可用点分段。`styles` 接受 `StyleSet` 对象序列，传字符串会报错。样式集至少包含一个 `StyleSpec`。
- 每次构建在首个部件渲染前统一解析样式。展开后保留的 Renderer 和 Layout 的依赖都参与选择，别名按解析后的目标处理。若组合解析器已将父模板展开为子部件，父模板未执行的普通渲染器不会启用其样式集。作用域限定哪些文档启用该样式集，启用后整篇文档共享样式。
- `engine.register(BODY_STYLES)` 使该集合对所有文档生效，也可与渲染器同批注册。全局注册优先于局部作用域。重复引用同一对象会合并作用域。不同对象使用同一集合名或同一 Word 样式键会导致整批注册失败。拆分模块时应导入原对象，避免按名称重新创建。
- 原有 `engine.register_styles(BODY, renderers={"example"})`、`engine.register(styles=(BODY,))` 和 `scoped_styles` 仍然可用。直接注册的单个样式没有集合 ID。通过 `engine.register_styles(BODY_STYLES, renderers={"example"})` 手工关联的样式集也能双向查询。
- 入口 `docx.styles` 显式覆盖某个已注册的样式键，或页眉显式选择该样式时，即使没有调用其渲染器，也会启用所属样式集。同一键由多组共用时，显式覆盖会启用所有所属集合。这样全工作区共用的局部覆盖可以获得完整的基础定义。
- 样式覆盖顺序为「Python 默认 → 工作区默认 → 入口 include → 入口声明」。YAML 在 `docx.styles` 下引用 `BODY.key`（`Example Body`）。集合 ID 用于发现和报告，Word 内部样式 ID 由参考文档或写入器确定。

用 `typeast inspect styles` 浏览集合。`STYLES` 列是集合内的样式数量，`RENDERERS` 列列出关联的渲染器，全局集合显示 `global`。用 `typeast inspect styles example.body --json` 查看 Python 默认值，`typeast inspect renderers example` 查看依赖。构建后可从 `engine.active_style_sets` 或工作区报告的 `style_sets` 读取生效的集合名称。

自定义 Word 样式可用 `docx.styles.<样式键>.display-name` 指定显示名称。配置和渲染器继续使用原样式键，文档保留内部样式 ID。已有流程按旧名称查找样式时，可以同时设置 `retain-name-alias: true`。Word 也可能把别名显示在样式列表里。Word 内置样式由界面语言本地化。只声明 `display-name` 的条目可用于可选样式，样式存在时才改名。

在入口模板（如 `layout.md`）的 `docx.typography` 配置文档级混排与兼容设置。单文件、章节组装和展开稿回放均支持。

```yaml
docx:
  typography:
    punctuation-compression: true
    balance-fullwidth-halfwidth: true
    compatibility-mode: 15
```

`punctuation-compression` 为布尔值，开启时写入 `compressPunctuation`，关闭时写入 `doNotCompress`。`balance-fullwidth-halfwidth` 为布尔值，显式设置 `balanceSingleByteDoubleByteWidth` 的开关。`compatibility-mode` 支持整数 11、12、14、15。DOCX 写出时也接受带引号的数字。

以上设置在 Pandoc 生成 DOCX 后应用，更新已有节点。省略的项目沿用生成文档的设置，其他兼容选项继续保留。

### Renderer 输出

`@renderer("chapter", section=True)` 声明独立节，所有后代向同一节写入。未被祖先节覆盖的叶子默认创建连续节，无节容器的 `ctx.section` 为 `None`。`page_break` 可选 `"before"`、`"after"`、`"all"`、`"none"`，默认随独立节前后分页。嵌套复用时可设置 `render-disable-section=true`。Renderer 用 `ctx.section.export(key, value)` 写入当前节并返回 Pandoc 块列表。Layout 通过 `ctx.exports` 读取当前节的只读快照。`provide / inject` 继续用于共享配置。详细示例见 [Renderer 与 Layout 的数据传递](docs/layout.zh-CN.md#从-renderer-读取输出)。

### 区域排版扩展

可以在 frontmatter 中用 `layout: page-layout` 绑定整份模板，和 Renderer 共享局部参数。组合入口使用 `::: {layout="page-layout"}` 包围子模板清单，在首个 `.yaml .typeast-params` 块中声明 `header` 和 `page-numbering`。原有 `docx.layout-groups` 配置表已移除。普通 Div 的 class 不再选择排版逻辑。扩展用 `LayoutTarget` 声明标准写入范围，也可混用自定义路径。详见 [Layout 绑定、参数与开发接口](docs/layout.zh-CN.md)。

组合解析器保留完整的 Layout 容器、参数与嵌套顺序，回放时重新建立逻辑作用域。分节属性放在独立的 1 pt 空段上，避免两端对齐的正文最后一行被拉伸。

### 页面和文档默认值

以下配置可以直接用于入口或由 `include` 引入的 YAML。

```yaml
docx:
  page-size: A4
  margin-cm: 3
  header-distance-cm: 2.2
  footer-distance-cm: 2.2
  compress-images: false
  defaults:
    font-east-asian: 宋体
    font-latin: Times New Roman
    language: en-US
    language-east-asian: zh-CN
  grid:
    type: lines
    line-pitch-pt: 15.6
  styles:
    Normal:
      widow-control: false
      kerning-pt: 1
    Header:
      type: paragraph
      built-in: true
      snap-to-grid: false
      border-bottom-pt: 0.5
      border-bottom-space-pt: 1
```

- `page-size` 支持 A4、A3、Letter。`margin-cm` 设置四边等宽的正数边距。`header-distance-cm` 和 `footer-distance-cm` 按厘米设置距纸张顶边和底边的距离，允许零。左右页眉使用可用版心宽度计算制表位。
- 未指定 `reference-doc` 且设置了纸张时，写入器先将页面尺寸和边距写入 Pandoc 自带空白文档的临时副本，供 Pandoc 在生成图片和表格时计算版心。临时文件随构建清理。显式参考文件仍可选用，布局阶段再应用声明的页面属性。
- `initial-header-style` 给第一节的默认页眉指定已定义的段落样式，需要时创建空白页眉。`header-style` 继续用于选择已有页眉的样式。`compress-images: false` 要求 Word 保存时关闭图片自动压缩。
- `defaults` 写入 `w:docDefaults`，设置文档级的西文和东亚字体、语言。默认保留未指定的属性。`reset: true` 先清除既有文档默认值，再写入本组属性。命名样式仍可覆盖这些值。
- `grid.type` 支持 `default`、`lines`、`linesAndChars`、`snapToChars`，省略时为 `lines`。`line-pitch-pt` 指定正数行距，单位为磅。
- 样式中 `built-in: true` 将 Word 内置样式声明为内置类型，避免 Word 另建同名目录或页眉样式。`inherit: false` 移除样式的父级，`kerning-pt` 设置字距调整起始字号。段落可设置 `snap-to-grid`、`widow-control`。`border-bottom-space-pt` 与 `border-bottom-pt` 一起使用，接受 0 至 31 的整数磅值。

`docx.styles` 按 Word 样式名称配置，如 `Normal`、`Body Text`、`Heading 1`，也可配置由 Pandoc `custom-style` 生成的段落或字符样式。不存在的样式须显式声明 `type: paragraph` 或 `type: character` 才会创建，避免把名称拼写错误静默当作新样式。

`docx.page-number-position: {relative-to: bottom-margin, offset-pt: 0}` 则使用相对定位：以页面下页边距区域的起点为参考，页码文本框从该位置向下排列。`offset-pt` 为有正负的磅值：正值向下、负值向上，0表示贴参考线。使用原生DrawingML锚点，不从纸张底边换算绝对距离；可通过 `docx.page-size` 与 `docx.margin-cm` 或可选参考文件提供纸宽和左右页边距。文本框无内边距和可见边框，内部保留可编辑PAGE域和Footer样式，适用于Word 2010及以上。该入口配置对所有编号节及数字格式统一生效；文本框边界与字形墨迹边界仍有字体度量差异。

相对定位文本框内的页码使用Word原生复合PAGE域，并显式指定Arabic/ROMAN/roman格式。域未锁定，不写入强制自动刷新的dirty=true，也不开启全文域更新或外部链接更新，避免打开文档时出现通用域更新确认。实际页号由排版软件逐页计算；初始缓存不代表连续页的计算结果。目录仍可在Word中手动更新，导出端尚不计算目录分页结果。

| 样式字段 | 含义 |
| --- | --- |
| `font` | 同时设置中西文字体 |
| `font-latin`、`font-east-asian` | 分别设置西文与东亚字体，优先于同一配置中的 `font` |
| `size-pt`、`bold` | 磅值字号、是否加粗；段落和字符样式均可使用 |
| `alignment` | left、center、right、justify |
| `line-spacing` / `line-spacing-pt` | 倍数 / 固定磅值；二者选一 |
| `space-before-pt`、`space-after-pt` | 段前、段后磅值，允许0 |
| `space-before-lines`、`space-after-lines` | 按行设置段间距；每一侧与对应磅值字段分别选一 |
| `first-line-chars` | 首行缩进字符数，0表示不缩进；字号已知时同步写入点值备用量 |
| `left-indent-pt` / `left-indent-chars` | 左缩进，按磅或字符，二选一 |
| `hanging-indent-pt` / `hanging-indent-chars` | 悬挂缩进，按磅或字符，二选一；与首行缩进互斥 |
| `outline-level` | 大纲级别1—9，或body（正文）；自定义标题可据此进入自动目录 |
| `numbering: false` | 禁用参考样式继承的编号，防止参考DOCX中的编号ID在Pandoc重建编号表后误指向项目符号 |
| `page-break-before`、`keep-with-next`、`keep-together` | 段前分页、与下段同页、段内不分页，均为布尔值 |
| `border-bottom-pt` | 段落下边线宽度，0表示取消下边线 |

字符样式只接受字体、字号和加粗等文字属性。Word 的样式继承规则继续生效；扩展宜引用命名样式，使入口能够统一配置排版。

`type: table` 可创建原生Word表格样式。其 `table` 配置接受 `borders`（top、bottom、left、right、insideH、insideV，磅值，0表示无线）、`header-border-bottom-pt`、`cell-padding-pt`、`body-row-min-height-cm`（正数，仅数据行最小高度，内容可撑高，重复表头不受影响）、`vertical-alignment`（top/center/bottom）及 `alignment`（left/center/right）。Pandoc Table 属性 `custom-style` 引用该样式；单元格内容仍可通过段落样式独立设置。表头横线保留 firstRow 条件样式，并对具有重复表头标志的表格将实际横线设置在最后一行表头下，支持多行合并表头。当一个表头单元格在下一行分成多个子列时，还会按相同线宽补分组下边线；纵向合并的延续单元格不会被中间横线截断。

`table.allow-row-split: false` 通过表格样式的行属性禁止一行在页间拆分，适合需要保持成组内容同页的布局；省略时沿用参考样式。

扩展返回Raw OpenXML时，`w:pStyle` / `w:rStyle` 也可填写样式名称。写入后会将尚不是有效样式ID的名称解析为当前参考文档的实际ID，使原生域结果能使用入口配置的样式。

`docx.reference-doc` 可指定参考 DOCX，路径相对于入口 Markdown。Pandoc 使用其中的样式和页面设置，随后应用入口的 `docx.styles`、页边距及Layout 容器配置。参考文档的正文不会自动导入；需要内容时由自定义渲染器生成。导出展开稿时会重新计算参考文档路径。

`docx.page-numbering` 可写在入口或需要切换编号的任意子模板上。入口提供文档默认值，内置 Layout 可以指定区域页码，子模板显式声明的字段优先。部件声明会在其开头建立新节，后续未声明的部件接续当前节。省略 `start` 时连续计数，省略 `format` 时沿用当前编号格式。支持 `upperRoman`、`lowerRoman` 和 `decimal`。页脚居中插入 Word 的 PAGE 域。

```yaml
docx:
  page-numbering:
    format: upperRoman
    start: 1
```

文档默认页码应使用 `docx.page-numbering`。根级 `page-numbering` 只可作为已绑定 Layout 的局部参数，例如 `layout: page-layout`。YAML include、工作区默认配置及展开稿 `typeast-params` 块内的部件参数均使用相同结构；任意 Markdown 都可以独立作为入口。子模板的页码设置作用于该部件，其他文档级 `docx` 设置仍由当前入口决定。

## 自定义渲染

在扩展文件中用 `@renderer("名称")` 声明内容渲染器。每次调用只接收一个位置参数 `ctx`，类型为 `RendererContext`，返回 Pandoc 块列表。旧扩展如导入了 `Part`，请改为导入 `RendererContext`。以下 `extensions/notes.py` 把正文渲染为引用块。

```python
from typeast import RendererContext, renderer

@renderer("note")
def render_note(ctx: RendererContext):
    return [{"t": "BlockQuote", "c": ctx.blocks}]
```

在模板 front matter 中写 `renderer: note`。从项目根目录运行：

```powershell
python -m typeast.engine note.md --extension extensions/notes.py -o note.docx
python -m typeast.engine note.md --extension extensions/ -o expanded.md
```

`--extension` 可重复传入。目录按文件名顺序加载当前层公开的 `.py` 文件，跳过以 `_` 或 `.` 开头的文件。扩展文件可声明多项解析器、渲染器和 Hook，重复名称会报错。原先返回子模板的渲染器可迁移为 `@parser` 并返回 `typeast.builtins.assemble(ctx, children)`，通过 `template_alias` 保留原有入口名称。样式依赖声明在实际使用样式的 Renderer 或 Layout 上。

渲染器可声明为函数、插件实例方法或实现 `render(ctx)` 的无参类。实例方法使用 `@renderer("note")` 装饰 `def render_note(self, ctx)`，在插件安装时调用 `engine.register(self.render_note)` 保留实例状态。注册类时，引擎为每个类创建一个实例。模板配置由 LOAD 合并，源码准备由 `pre-parse` 执行。

### 扩展元数据与包内文档

`@parser`、`@renderer`、`@layout`、`template_alias` 和六种 Hook 装饰器共用两个可选的描述字段。原有只提供名称的写法仍然生效。渲染器的 `section` 和 `page_break`、Hook 的阶段和执行标志、别名目标等继续控制运行行为。

| 字段 | 约定 |
| --- | --- |
| `summary` | 单行简介。省略时取回调 docstring 首行。类渲染器优先使用 `render` 方法的 docstring，再回退到类文档。 |
| `docs` | `Python导入包名::包内相对路径.md`。省略时，详情采用完整 docstring。 |

以下示例将同一份说明用于一个渲染器和一个 Hook。一个 Python 模块可以注册多个扩展，各自指定说明文件或共享文档。

```python
from typeast import pre_parse, renderer

@renderer("callout", summary="将提示内容排成引用块。", docs="my_plugin::docs/callout.md")
def render_callout(ctx):
    return [{"t": "BlockQuote", "c": ctx.blocks}]

@pre_parse("trim-note", summary="清理提示文字首尾的空行。", docs="my_plugin::docs/callout.md")
def trim_note(ctx):
    ctx.template.body = ctx.template.body.strip("\n")
    return ctx.template
```

在插件的 `install(engine)` 中用 `engine.register(render_callout, trim_note)` 注册。把语法、参数、限制和可复制的示例写在 `src/my_plugin/docs/callout.md`。使用 setuptools 的项目在 `pyproject.toml` 中声明包数据。

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md"]
```

资源引用使用可导入的 Python 包名，即使发行包名和导入名不同。路径从包根目录起算，使用正斜杠，不能使用绝对路径、空路径段、`.` 或 `..`。文件采用 UTF-8 编码。通过 `importlib.resources` 读取，无需用户提供安装目录或源码目录。

```text
typeast inspect
typeast inspect renderers callout
typeast inspect hooks trim-note --json
```

默认英文帮助放在 `callout.md`，简体中文帮助放在同目录的 `callout.zh-CN.md`。使用 `typeast inspect renderers callout --lang zh-CN` 查看中文版。没有翻译时，仍读取扩展声明的原文件。

注册时校验引用格式。构建和清单查询不会加载 Markdown。单项查询只读取所选扩展的文档，文件不存在或无法读取时返回 `documentation_error`。发布插件前，在独立环境安装实际 wheel，配置工作区插件并检查 `detail.documentation` 是否包含预期示例。输出字段见[扩展发现与管线查询](../../CLI.zh-CN.md#扩展发现与管线查询)。

### 注册解析器和模板别名

模板的 `parser` 选择源码到 Pandoc AST 的转换方式，`renderer` 决定 RENDER 阶段如何处理块。两个字段默认都是 `markdown`。入口可在所选 profile 中指定解析器。子模板在自身 frontmatter 顶层选择解析器，局部 profile 只能覆盖参数。Div 绑定发生在解析之后，只能选择实际的 Renderer。

```python
from typeast import parser, template_alias
from typeast.builtins import assemble

@parser("chapter-list", summary="每行一个章节路径。")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)

chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

在插件安装时调用 `engine.register(chapter_list, chapters)`。使用 `parser: chapter-list` 或 `renderer: chapters` 即可。别名同时选择 Parser 和 Renderer，显式指定冲突的 Parser 会报错。组合入口的写法见[组合清单语法](docs/compose.zh-CN.md)。

`ParserContext` 提供 `template`、入口选择的 `profile`、`log` 和 `report`。`ctx.load_template(source)` 根据当前模板解析路径或加载动态 `Template`，也可传入 `relative_to=另一模板路径`。`ctx.parse(child)` 调用子模板的解析器并检查循环引用。只有入口决定构建队列。解析器须返回 Pandoc 文档字典，保留 `pandoc-api-version` 整数数组及 `blocks` 列表，块须有 `t` 类型名。管线用入口参数填充 `meta`。普通 Markdown 解析可直接调用 `typeast.engine.parse_markdown(ctx.template.body, ctx.template.path.parent)`。

### 注册生命周期接入点

六个装饰器均可从 `typeast` 导入。插件在 `install(engine)` 中调用 `engine.register(*handlers)`，可在同一批次登记渲染器、别名与任意阶段的回调。注册决定可用名称，入口模板或所选 profile 的队列决定实际执行顺序。每个 hook 名称只注册一次。步骤写入错误队列时，预检会提示正确的字段。

| Python 装饰器 | 模板队列 | 输入与结果 | 示例 |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext`。返回修改后的 `Template`。 | 上例的 `trim-note` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext`。就地修改组装后的 Pandoc 块及部件参数。 | `blank-compact` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext`。在分派渲染器前更新 AST 和资源。 | `svg-rasterize` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext`。读取 `ctx.data` 并返回准备好的中间 DOCX 字节。 | 自定义 DOCX 格式处理器 |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext`。读取 DOCX 字节或打开的 Word 文档，按[后处理契约](#注册后处理器)返回结果。 | `git-review`、`word-update`、`close-output` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext`。读取实际成品和报告路径，可返回 `PostPublishResult` 记录结果。 | `export-pdf`、`open-output` |

六个阶段的 Hook 均按位置接收一个参数 `ctx`，上下文类型可以直接从 `typeast` 导入。六个队列都由入口的有效配置决定。按数组顺序执行，重复的队列项分别调用和计时。底层 `RenderEngine.render(...)` 从模板生成 Pandoc AST 字典，`render_docx(...)` 从模板生成 DOCX 字节。自 `post-render` 起由工作区构建命令执行。加载文件式扩展时，`engine.load_extensions(...)` 也使用统一注册。

入口的有效 `build.pre-parse` 队列决定源码处理顺序。解析器和别名不会向队列插入步骤。工作区 `pre-publish` 回调可用 `ctx.entry_metadata` 读取加载时合并了默认值、include 和 profile 的入口元数据快照，格式为 Python 原生值组成的字典。该快照与后续 AST 修改分离，请按只读方式使用。

`PreParseContext` 只提供 `template`、`log` 和 `report`。每个回调必须返回当前模板或新的 `Template`，结果传给下一项，最后交给 Parser。组合入口收到的是清单正文。需要处理所有已组装内容时，使用 `post-parse`。

```python
from dataclasses import replace
from typeast import pre_parse

@pre_parse("trim")
def trim(ctx):
    return replace(ctx.template, body=ctx.template.body.strip())
```

原先设置 `ctx.reader` 的扩展请改用 `@parser`。自定义组装可在解析器中返回 `typeast.builtins.assemble(ctx, children)`。旧的 `renderer_alias` 改为 `template_alias`，别名直接选择解析器，不再修改 Hook 队列。

`@post_parse` 和 `@pre_render` 每个队列项对整个文档调用一次。`ctx.ast["blocks"]` 是 Pandoc 块列表，包含显式绑定与参数代码块。`ctx.ast["meta"]` 使用原生 YAML 值，可整体替换为字典。需要逐个处理顶层绑定时，从 `typeast` 导入 `edit_bindings`，使用 `with edit_bindings(ctx) as bindings:`。遍历 `bindings` 得到 `(renderer, params, blocks)`，没有顶层绑定时得到入口。正常退出 `with` 时写回就地修改。修改嵌套绑定请直接编辑 AST，同一步内不要通过两种视图同时修改同一字段。相对资源以 `ctx.resource_base` 即入口目录为基准。[`svg-rasterize`](docs/svg-rasterize.zh-CN.md) 在 `pre-render` 中跨部件复用转换结果。

```python
from typeast import post_parse

@post_parse("count-blocks")
def count_blocks(ctx):
    count = len(ctx.ast["blocks"])
    ctx.log.info(f"顶层块数 {count}")
    ctx.report["blocks"] = count
```

Parser、Renderer、Layout 和 Hook 统一使用 `ctx.log` 和 `ctx.report`。`ctx.log` 是 Python 标准库的 `logging.Logger`，支持 `ctx.log.info("处理了 %d 项", count)`。日志通过构建进度回调输出，不配置应用的根日志器。每次调用都有独立的报告字典，写入 JSON 兼容值。Hook 报告在 `hooks` 中按阶段和调用顺序保存，同名步骤各自保留记录。发布时写入 [构建报告](../../CLI.zh-CN.md#构建报告)，纯渲染可通过 `engine.trace.parsers`、`engine.trace.hooks` 和 `engine.trace.renderers` 读取本次执行记录。生成 DOCX 时，`engine.trace.layouts` [按绑定汇总 Layout 报告](docs/layout.zh-CN.md#构建报告)，同一绑定逐节执行的回调各自保留非空的 `ctx.report`。

`engine.trace.renderers` 与 `.build.json` 中的 `renderers` 结构相同。部件按文档顺序排列，绑定到 Div 的渲染器记录在所属节点的 `children` 数组中。渲染器依次接收已处理完子节点的内容，父节点的 `elapsed_seconds` 不计入子节点耗时和 `ctx.defer()` 延后的工作。每个节点自动记录 `exports`，省略输出时为 `{}`。层级与计时由引擎维护。`ctx.report` 只记录扩展自行提供的统计信息。两者都应避免包含敏感数据。

渲染抛出异常时，可以在下一次渲染前检查内存中的 `engine.trace.renderers`。失败节点保留 `error` 和已写入的 `report`。因子节点失败而未能启动的祖先也标记为 `failed`，其耗时为零，报告为空。

内置 `blank-compact` 是 AST 步骤，仅在有效 `build.post-parse` 列表中启用。它删除可见文字中任一侧紧邻汉字或中文专用标点的普通空格，并逐项处理标准 `keywords` 列表。英文分词空格、软换行、不换行空格、公式内容、代码、链接目标、引用与文档结构保留。在组合入口启用时，作用于展开后的所有部件。

在仅检查单个源文件时，`engine.source_parameters(template, tree)` 接收 `Template` 和 `parse_markdown` 解析的正文，按文档顺序返回入口和各绑定的 `(来源路径, 参数字典)`，并就地将相对资源转换到入口目录。该方法不运行 hook 和渲染器。

扩展的 `ctx.path` 指向当前来源文件。`typeast.context.source` 相对于直接上层来源文件的目录解析，省略时继承上层路径。入口的来源以入口文件为基准。此字段只给出路径，不会读取该文件。

展开稿中的 `part-style-defaults` 标记引擎写入且与未启用集合共用的默认样式键，防止回放时把它们当作入口显式覆盖。实际依赖由保留下来的 Renderer 和 Layout 决定。

排版作用域由 [Layout](docs/layout.zh-CN.md) 管理。`RendererContext` 不再暴露布局组字段。

`ctx.state` 是一次渲染调用内所有部件共享的临时字典，扩展应使用自己的命名空间；它不进入文档元数据，也不跨渲染调用保留。`ctx.defer(callback)` 注册所有部件完成后执行的无参数回调，可检查跨部件引用或补齐已返回AST节点的内容；异常会中止导出。这些机制不绑定文档类型。

版式资源随扩展分发。在模块顶层用 `resource_path(__file__, "assets/logo.png")` 固定默认文件；即使由 front matter 选择其他版式资源，也按扩展脚本目录解析。仅当参数明确约定为“作者提供的文件”时，用 `resource_path(ctx.path, plain(value))`。文件操作使用返回的绝对 `Path`。

扩展返回的 Pandoc `Image` 节点必须为本地图片提供绝对路径，可用 `image_target(path)` 编码。引擎会在分派时为 Markdown 正文中的相对图片解析路径，因此扩展可直接返回、复制或包裹 `ctx.blocks`。扩展返回未解析的本地图片路径时，引擎会报告渲染器名和路径。见上文的渲染器和前处理器示例。

Python 调用可复用同一个引擎实例：

```python
from pathlib import Path
from typeast import RenderEngine, render_docx

engine = RenderEngine()
engine.load_extensions("extensions")
output = Path("example.docx")
output.write_bytes(render_docx("note.md", engine=engine, output_dir=output.parent))
```

工作区 `render`、`publish` 和底层 `python -m typeast.engine` 按各自的 DOCX 输出目录换算本地附件超链接。`--keep-intermediate` 另存时会按中间稿目录调整链接，不重复执行渲染器或后处理。Git 历史目标中的附件链接指向当前工作区对应位置，读取附件时需要该文件仍在原位。Python 调用 `render_docx` 可用 `output_dir` 指定输出目录，省略时使用入口模板目录。图片始终按来源位置读取并嵌入。



## HTML 表格输入

Markdown 中的 HTML `<table>` 在分派渲染器之前转换成原生 Pandoc `Table`。支持 `rowspan`、`colspan`、`thead` 和 `colgroup` 中的百分比列宽（`<col style="width: 40%" />`）。普通 `<col>` 空标签同样可用；代码示例不参与转换。转换不定义题注或文档样式，这些继续由选用的渲染器决定。

读取器先解析 Markdown，再借助 Pandoc HTML reader 取得表格结构；单元格中的引用、数学、脚注、链接和图片节点保留，组合入口继续按所属源文件解析相对资源。该流程统一用于独立 Markdown、组合入口和展开稿，不根据文件名判断。


## 注册后处理器

用 `@post_render` 声明渲染后字节处理，用 `@pre_publish` 声明写出前的字节或 Word 处理。以下示例注册 `build.post-render` 中可用的字节处理器。

```python
from typeast import PostRenderContext, post_render

@post_render("example")
def edit_docx(ctx: PostRenderContext):
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data

def install(engine):
    engine.register(edit_docx)
```

`post-render` 和 `pre-publish` 的 `ctx.data` 是本步输入的 DOCX `bytes`。字节步骤直接返回处理后的 `bytes`。`post-render` 只接收 `ctx.data`、`ctx.log` 和 `ctx.report`。发布前需要入口配置或 Word 文档的操作放在 `pre-publish`。

| 适用阶段 | 字段 |
| --- | --- |
| `pre-publish` | `ctx.entry` 是入口 `Path`，`ctx.entry_metadata` 是本次调用独立的入口参数字典副本，`ctx.profile` 是选中的配置名或 `None` |
| `pre-publish` | `ctx.destination` 是预定输出路径，`ctx.config_path` 是工作区配置路径。`ctx.writers` 是本次发布前队列中可改写文档的 Hook 名称元组，保留顺序和重复项，排除 `read_only=True` 的步骤 |
| `pre-publish` 普通 Word 操作 | `ctx.document` 是打开的原生 Word COM 文档，其他发布前步骤该字段为 `None` |
| `post-publish` | `ctx.docx` 和 `ctx.build_report` 是实际发布的 DOCX 与报告路径，遇到文件占用时可能与预定路径不同 |

无需修改 DOCX 的发布前字节步骤可声明 `@pre_publish(name, read_only=True)`，例如 `close-output`。此时返回值必须与输入逐字节相同，否则发布失败。Word 步骤不能使用此声明。`read_only` 只约束 Hook 的返回内容，成品文件的只读属性由 `build.read-only` 单独控制。

`@pre_publish(name, requires_word=True)` 声明的普通 Word 步骤通过 `ctx.data` 和 `ctx.document` 取得已保存的字节和打开的文档，可返回替换字节，或就地修改并返回 `None`。构建器会保存后继续执行队列。

需要在重分页后反复检查的处理器同时声明 `requires_word=True, layout=True`。该工厂通过 `ctx.data` 读取输入，返回分页回调 `(saved_bytes, document)` 或 `None`。回调返回新字节时重开私有文档，或返回 `AppliedWordLayout(data)` 表示已在打开的文档中修改；`None` 表示当轮布局无需修改。完成域刷新、保存和重开验收后才执行下一项。没有目录且工厂未提供分页回调时，无需打开 Word。
