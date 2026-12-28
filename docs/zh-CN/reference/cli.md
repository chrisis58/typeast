# CLI 命令行参考

`typeast`、`python -m typeast` 与 `python -m typeast.workspace` 提供完全相同的工作区命令行。Typeast 自动定位 `pypandoc-binary` 随包提供的 Pandoc，无需修改 `PATH`。Windows 桌面 Word 自动化还需 Microsoft Word 与 `typeast[word]`。

## 命令总览

| 命令 | 管线覆盖范围 | 结果 |
| --- | --- | --- |
| `typeast init [目录名]` | 包内工作区脚手架 | 交互式或通过参数直接创建新工作区 |
| `typeast inspect` | 已注册扩展 | 输入提供器、解析器、渲染器、别名、布局、Hook 与样式集总览表 |
| `typeast inspect inputs\|parsers\|renderers\|layouts\|hooks [NAME]` | 单个分类或扩展 | 简介列表或完整实现与包内帮助正文 |
| `typeast inspect styles [NAME]` | 命名样式集 | 数量与使用方，或样式键与 Python 默认定义 |
| `typeast inspect pipeline entry.md` | 至 `post-parse` 和绑定校验 | 有效队列、部件来源、绑定信息与计划输出路径 |
| `typeast check entry.md` | 至 `post-parse` 和绑定校验 | 校验组合链接、绑定、循环引用、渲染器与有效队列 |
| `typeast render entry.md` | 至 `post-render` | 中间稿 DOCX（要求目标路径尚不存在） |
| `typeast publish entry.md` | 全流程（含 `pre-publish` 与 `post-publish`） | 成品 DOCX、配套 `.build.json` 与发布后动作 |
| `typeast clean` | 工作区 `output-dir` | 清空目录内容，可用 `--dry-run` 预览 |

`entry.md` 代表必填的 Markdown 模板路径，例如 `manuscript/main.md`。`--config` 只选择工作区配置。省略模板时命令以退出码 `2` 结束。详见[指定目标模板](../guide/workspace-and-config#template-path)。

只有一份 `entry.md` 时，在同目录的 `pyproject.toml` 中加入空表 `[tool.typeast]`，即可运行 `typeast render entry.md -o preview.docx`。需要在工作区之外渲染时，请使用[独立引擎 Python API](./python-api#standalone-engine)。

### 退出码

- `0` — 执行成功
- `1` — 命令执行失败或查询未命中
- `2` — 命令行参数或用法错误

## 通用选项

| 选项 | 适用命令 | 行为 |
| --- | --- | --- |
| `--config file.toml` | 工作区命令 | 只读取指定文件中的 `[tool.typeast]`。省略时向上查找包含该表的 `pyproject.toml` |
| `--profile NAME` | `inspect pipeline`、`check`、`render`、`publish` | 显式选择 profile，优先于 `build.profile` |
| `--set KEY=VALUE` | `inspect pipeline`、`check`、`render`、`publish` | 用 YAML 值覆盖点号分隔的入口字段，可重复传入 |
| `--input PROVIDER:SELECTOR` | `inspect pipeline`、`check`、`render`、`publish` | 选择输入，例如 `git:HEAD`。默认读取当前工作树 |
| `--skip-hook NAME` | `inspect pipeline`、`check`、`render`、`publish` | 本次跳过指定 Hook，包括追加队列中的同名项。可多次传入 |
| `-o, --output file.docx` | `inspect pipeline`、`render`、`publish` | 覆盖最终输出路径 |
| `--dry-run` | `clean` | 列出拟删除的文件、链接和子目录 |
| `--format {auto,rich,plain}` | `inspect`、`check`、`init`、`clean` | 选择结果与诊断信息的显示方式 |
| `--json` | `init`、`inspect`、`check` | 向 stdout 输出单个 UTF-8 JSON 对象（`schema_version: 1`） |
| `--progress {auto,rich,plain}` | `publish`、`render` | 选择 stderr 上的进度显示方式 |
| `--quiet` | `publish`、`render` | 隐藏进度，优先于 `--progress rich`，保留结果和错误信息 |

`check --json` 和 `inspect pipeline --json` 返回生效的 `profile`。参阅[入口覆盖参数](../guide/workspace-and-config#entry-overrides)了解合并顺序和引号用法。

```sh
typeast check manuscript/main.md --set build.read-only=false --json
typeast inspect pipeline manuscript/main.md --set 'build.pre-publish=[]' --set build.output-filename=proof
```
扩展可为自己的 `params` 命名空间[声明有类型的命令行选项](../extending/metadata-and-cli)。通过 `typeast publish --config pyproject.toml --help` 列出可用选项。在组合模板中使用 `typeast inspect renderers reading-note --json` 查看 `detail.cli`。扩展选项与 `--set` 按书写顺序应用，局部绑定仍可覆盖所得默认值。

## 结果展示

```sh
typeast inspect pipeline manuscript/main.md
typeast inspect --format rich hooks --builtins
typeast inspect hooks svg-rasterize --lang zh-CN --format plain
typeast check manuscript/main.md --json
```

`--format` 控制命令结果的展示，`--progress` 控制构建期间的实时进度。运行 `inspect` 时，`--format` 可以放在分类名或 `pipeline` 之前，也可以放在后面。

| 模式 | 行为 |
| --- | --- |
| `auto`（默认） | 在交互终端使用 Rich。管道、重定向文件和 `TERM=dumb` 或 `TERM=unknown` 的终端使用纯文本。结果写入 stdout，诊断写入 stderr，两条输出流分别判断。 |
| `rich` | 强制使用表格、Markdown 帮助和错误面板。重定向后写出静态 UTF-8 文本，不含终端样式控制码。 |
| `plain` | 保留原有的逐行输出与 Markdown 帮助源码。 |

设置 `NO_COLOR` 可关闭颜色并保留布局。脚本调用 `inspect`、`check` 和 `init` 时，`--json` 优先于 `--format`。无论成功或失败，都沿用版本 1 的 JSON 结构。

- `init` 列出本次写入的文件。Rich 视图还会按生成内容显示目录树和适用的后续命令。单独指定 `--format` 时保留交互提问。
- `check` 成功时显示入口与所选 profile。失败时列出诊断码，以及可用的来源文件、字段和修复提示。遇到循环引用时，用树形结构展示引用路径。
- `clean` 显示条目数量和输出目录，预览时在 stdout 逐项列出路径。所有显示模式都将警告与错误写到 stderr。

### 扩展诊断 {#extension-diagnostics}

`check --json` 和 `inspect pipeline --json` 执行相同的预检，直到 `post-parse` 结束。回调失败时，可从诊断对象的 `stage` 和 `extension` 定位执行阶段和扩展名称。扩展之外的错误省略这两个字段。例如，某个 Hook 把第一个块替换成字符串，`diagnostics` 中就会出现如下诊断。

```json
{
  "code": "invalid_ast",
  "stage": "post-parse",
  "extension": "annotate",
  "path": "manuscript/main.md",
  "field": "blocks[0]",
  "message": "blocks[0]: expected a Pandoc block",
  "hint": "Check the extension output at this field against the Pandoc JSON structure."
}
```

`invalid_parser_result` 表示解析器返回的文档结构有误，`invalid_renderer_result` 表示渲染器返回的块列表有误。请使用 `render` 或 `publish` 检查 `pre-render` Hook 和渲染器。详见[扩展执行边界](../extending/lifecycle-and-hooks#ast-validation)。

`check --json` 也会报告 Layout 声明回调的错误。执行 `render` 或 `publish` 时，`defer` 表示延迟回调或最终 AST 校验失败，`invalid_docx` 表示 [DOCX 包校验](../extending/word-and-postprocess#docx-integrity)失败。Python 调用方可捕获 `typeast.DiagnosticError`，通过 `as_dict()` 读取诊断字段，通过 `__cause__` 查看原始异常。

## 构建进度

```sh
typeast publish manuscript/main.md
typeast publish manuscript/main.md > result.txt
typeast publish manuscript/main.md --progress plain 2> build.log
typeast render manuscript/main.md -o preview.docx --progress rich
typeast publish manuscript/main.md --quiet
```

`publish` 和 `render` 都将进度写入 **stderr**。默认的 `auto` 模式在 stderr 连接交互终端时启用 Rich 实时视图。如果 **stdout** 也连接交互终端，DOCX 路径只在摘要中显示一次，末尾不再重复打印 `DOCX:` 行。

脚本可以通过管道或重定向读取 stdout。例如，使用 `> result.txt` 时，构建成功后文件中只有一行 `DOCX: <路径>`，终端仍显示实时摘要。使用 `--progress plain`、`--quiet` 或重定向 stderr 时，stdout 也会保留这行结果。即使指定了 `--progress rich`，重定向 stderr 也不会隐藏 stdout 中的路径。`init`、`inspect` 和 `check` 的 JSON 输出不受影响。

- **`plain`** 逐行输出带时间戳的日志。等待期间每五秒重复提示当前操作。重定向 stderr 或将 `TERM` 设为 `dumb`、`unknown` 时，默认使用此模式。
- **`rich`** 在交互终端原地刷新。重定向时会写入静态摘要，不含光标控制序列。设置 `NO_COLOR` 可关闭颜色。

`publish` 依次展示 `INIT`、`LOAD`、`PARSE`、`RENDER` 和 `PUBLISH`。每次执行的 Hook 都按顺序单独列出耗时，包括重复调用。`render` 在 `RENDER` 结束。工作区在 `post-parse` 完成后、`pre-render` 开始前从 `PARSE` 切换到 `RENDER`，两个队列都为空时也遵循这一边界。Rich 显示的各阶段最终耗时与[构建报告](./build-report)中的 `stage_timings_seconds` 一致。

进度条分别统计已完成的渲染器调用和 `svg-rasterize` 处理的本地 SVG 文件。同一 SVG 被多次引用时只计一次。等待 Pandoc 或 Word 等无法预知总量的操作时，界面显示当前操作和耗时。结束时会列出产物路径和大小。失败时可查看出错的阶段或 Hook、可用的修复提示，以及模板循环引用的路径树。

`publish` 摘要使用[构建报告](./build-report)中的 `elapsed_seconds`，包含发布后动作的耗时。Word 操作连续 15 秒没有进度更新时，纯文本日志和实时界面会提示检查隐藏的对话框以及 `TEMP`、`TMP` 目录的写入权限。Word 会继续运行。需要保留每个操作的日志时，可使用 `--progress plain`。

## 初始化工作区（`init`）

```sh
typeast init .                                      # 初始化当前目录
typeast init . --starter plugin
typeast init . --starter combined --lang zh-CN --json
typeast init my-report                              # 可选，在子目录中创建
typeast init                                        # 可选，交互式选择
```

| 选项 | 行为 |
| --- | --- |
| `project_slug` | 目标目录名或 `.`，传入后进入非交互模式 |
| `-o, --output-dir DIR` | 默认使用当前目录。传入名称时指定父目录，使用 `init .` 时指定工作区本身 |
| `--starter {manuscript,plugin,combined}` | [原稿（默认）、独立插件或组合工作区](../guide/workspace-and-config#starters)。指定后跳过交互提问 |
| `--lang {en,zh-CN,zh}` | 示例语言（`zh` 自动规范化为 `zh-CN`；传入后自动进入非交互模式） |
| `--no-input` | 跳过交互提问，未指定项采用默认值 |
| `--overwrite` | 替换冲突的模板文件。`init .` 始终保留已有的 `pyproject.toml` 配置 |
| `--json` | 以标准 JSON 信封输出 `{path, entry, project_slug, starter, lang, files}`（自动启用 `--no-input`） |

`typeast init .` 先检查工作区配置和所有模板路径，再写入文件。它保留 `.venv/`、`.git/`、锁文件和其他无关文件。JSON 中的 `path` 是实际目录，`project_slug` 从目录名生成。`files` 按相对路径列出写入或追加的文件，跳过的已有文件不在其中。`entry` 是示例原稿的绝对路径，`plugin` 返回 `null`。

- 没有 `pyproject.toml` 时，生成完整的项目文件。已有此文件时，只在末尾追加 `[tool.typeast]` 和模板的插件声明，保留原有字节、注释、依赖、构建后端和其他工具配置。请自行将 Typeast 加入已有项目的依赖。
- 已声明 `[tool.typeast]` 或其子表时返回 `output_exists`。原文件语法错误时返回 `invalid_toml`，`tool` 不是表或使用不可追加的内联表时返回 `invalid_workspace`。`--overwrite` 不会绕过这些检查。
- 在已有 Python 项目中，默认保留根目录下的 `README.md`、`README.zh-CN.md` 和 `.gitignore`，以及各目录已有的 `AGENTS.md`。遇到其他同名模板文件时，默认返回 `output_exists`。`--overwrite` 可以替换这些模板文件。原地初始化拒绝通过链接写入或用文件替换目录。

也可以使用 `typeast init my-report` 创建子目录，默认拒绝已存在的同名目录。`init` 只写入模板文件。推荐使用 `uvx typeast init .`，也可选择 Conda、venv 或 Poetry。各环境的完整命令见[快速开始](../guide/getting-started)。

## 扩展发现与管线查询（`inspect`）

```sh
typeast inspect
typeast inspect --builtins --json
typeast inspect parsers composable-markdown
typeast inspect renderers markdown --lang zh-CN
typeast inspect layouts page-layout --json
typeast inspect hooks word-update
typeast inspect styles
typeast inspect pipeline manuscript/main.md --profile draft --json
```

已有模板中若写了 `parser: markdown`，请删除该字段以使用默认解析器，或改为 `parser: composable-markdown`。`renderer: markdown` 保持不变。

可按扩展类别分别查询解析器和渲染器。`typeast inspect parsers composable-markdown` 返回[原稿语法与 AST 参考](/zh-CN/builtins/composable-markdown)，`typeast inspect renderers markdown` 返回[正文渲染与页眉标题说明](/zh-CN/builtins/markdown)。

- 按名查询帮助默认输出英文，传 `--lang zh-CN`（或简写 `--lang zh`）查看简体中文，`--lang en` 切回英文。
- 传 `--builtins` 可跳过当前工作区插件，仅查询内置扩展（与 `--config` 互斥）。
- 列表查询仅读取 `summary` 与注册元数据；包内 Markdown（`docs`）只在按名查询具体项时按需读取。

| 分类 | 纯文本列头 | 含义 |
| --- | --- | --- |
| `inputs` | `INPUT`、`SUMMARY` | 内置 `git` 输入提供器及自定义 `@input_provider` 扩展 |
| `parsers` | `PARSER`、`SUMMARY` | 内置 `composable-markdown`（支持 `.compose` 链接）及插件解析器 |
| `layouts` | `LAYOUT`、`SUMMARY` | 按名查询包含 `writes`、样式集依赖与完整帮助 |
| `renderers` | `RENDERER`、`SUMMARY` | 别名显示目标映射，如 `note -> markdown` |
| `hooks` | `STAGE`、`HOOK`、`SUMMARY` | 按阶段列出已注册回调（详情含 `requires_word`、`layout`、`read_only`） |
| `styles` | `STYLE SET`、`STYLES`、`RENDERERS` | 样式数量及关联渲染器或 `global`（被布局引用时附加 `LAYOUTS` 列） |

在 `--json` 模式下：
- `inspect --json` 返回紧凑的 `inputs`、`parsers`、`renderers`、`aliases`、`layouts`、`hooks` 与 `styles` 数组。
- 按名查询返回 `detail`，含 `kind`、`docs`（解析后的包内引用或 `null`）、`cli`（声明的选项，如有）和 `documentation`（Markdown 正文、文档字符串或空串）。
- `inspect styles NAME --json` 在 `detail.styles` 中按样式键给出类型、显示名与 Python 默认属性。

### 如何阅读 Rich 视图

`inspect hooks` 按阶段列出已注册的 Hook。Word 列的 **Yes** 表示该 Hook 声明需要桌面 Word。窄终端中，摘要会移到名称下方。按名称查询时，终端会渲染包内 Markdown 帮助并高亮代码示例。

`inspect pipeline` 展示入口和所选 profile 实际安排的 Hook。实线标出引擎默认阶段，虚线标出 Hook。

- **CHECKED** 表示已完成的检查，覆盖模板组装、`post-parse` 和绑定校验。
- **PLANNED** 从 `pre-render` 开始。查询不会渲染 DOCX、调用 Word 或发布文件。输出路径和 Word 标记描述的是发布计划。
- **DOCUMENT ORDER** 按顺序列出部件、实例 ID 和渲染器。工作区内的路径相对于工作区根目录。能对应上的模板和绑定会合并展示，额外的 Div 绑定、布局写入目标和渲染器别名仍会列出。

### `inspect pipeline` 的 JSON 字段

| 字段 | 含义 |
| --- | --- |
| `config`、`source`、`profile`、`plugins`、`pandoc` | 配置文件、入口路径、选中 profile、插件工厂与 Pandoc 版本 |
| `requested_parser`、`parser`、`requested_renderer`、`renderer` | 请求与实际解析后的处理器（未指定解析器时 `requested_parser` 为 `null`） |
| `queues` | 入口合并后的六个阶段有效队列 |
| `templates`、`parts`、`bindings` | 已加载的模板、有序部件与显式 Div 绑定（含 `section`、`page_break`、`section_role`、`section_id`、`scope_index`、`writes`） |
| `ast_schedule` | 按执行顺序排列的整篇 AST 步骤（每项含 `paths`） |
| `output`、`output_read_only`、`requires_word` | 计划输出路径、只读标记及发布队列声明的 Word 依赖 |

## 发布选项（`publish`）

```sh
typeast publish manuscript/main.md --profile draft
typeast publish manuscript/main.md --keep-intermediate --skip-hook git-review
typeast publish manuscript/main.md --diff-base HEAD~1 --input git:HEAD --diff-deletions strike
```

| 选项 | 行为 |
| --- | --- |
| `--keep-intermediate` | 在 `pre-publish` 之前额外保留中间稿到 `<output-dir>/intermediate/`（路径记入 `intermediate_output`） |

`--diff-base COMMIT` 和 `--diff-deletions {comments,strike}` 由 [`git-review`](../builtins/git-review) 声明，分别设置 `params.hook.git-review.base` 与 `params.hook.git-review.deletions`。未指定基准时，Hook 自动查找 HEAD。删除内容默认以批注展示。两个选项均要求有效的 `build.pre-publish` 队列中已安排该 Hook。

`--input git:REV` 单独选择正文版本。`--skip-hook git-review` 从本次构建中移除审阅步骤，可与 `--input` 同时使用。通过 `typeast inspect inputs git` 查看输入提供器的说明。

## 产物清理（`clean`） {#clean}

::: danger 请使用专用输出目录
`typeast clean` 会删除 **`output-dir` 内的全部内容**，包括手工修改的 DOCX、其他来源的 PDF、隐藏文件、链接和空目录。请将原稿、审阅副本和其他需要保留的文件放在目录外。
:::

```sh
typeast clean --dry-run
typeast clean
typeast clean --config pyproject.toml --dry-run
```

预览与实际清理共用同一套遍历和检查逻辑，先列出子项再列出目录，每个条目计数一次。预览不修改权限、不创建锁文件，也不删除任何内容。实际清理保留输出根目录，目录不存在时也不会创建。

- 清理范围取自 [`[tool.typeast]`](../guide/workspace-and-config)，默认为 `pyproject.toml` 旁的 `output/`。通过 `-o` 写到该目录外的文件会保留。
- 清理只看目录范围，不加载插件，也不读取 `.build.json`。插件在任何阶段生成的可丢弃文件都可以放入该目录。
- 清理只移除目录内的链接和目录联接本身，不跟随它们访问目标。输出根目录不能经链接跳转，不能包含工作区或原稿根目录，也不能指向工作区的 Git 或 Typeast 内部目录。
- 工作区正在执行 `render` 或 `publish` 时，整次清理会跳过并发出提示。若其他程序占用某个文件，Typeast 会继续清理其余条目，报告失败并返回非零退出码。关闭占用文件的程序后可以重试。
