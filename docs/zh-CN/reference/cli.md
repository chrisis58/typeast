# CLI 命令行参考

`typeast`、`python -m typeast` 与 `python -m typeast.workspace` 提供完全相同的工作区命令行。工作区构建需要 Pandoc 3.7 或更高版本。Typeast 通过 `pypandoc` 定位可执行文件，依赖中已包含 `pypandoc-binary`。如需指定程序路径，可设置 `PYPANDOC_PANDOC`。Windows 桌面 Word 自动化还需 Microsoft Word 与 `typeast[word]`。

## 命令总览

| 命令 | 管线覆盖范围 | 结果 |
| --- | --- | --- |
| `typeast init [目录名]` | 包内工作区脚手架 | 交互式或通过参数直接创建新工作区 |
| `typeast parse entry.md` | [执行到 `post-parse`](#parse) | 组装 AST，校验结构和来源参数，可选导出 Pandoc JSON |
| `typeast render entry.md` | 至 `post-render` | 中间稿 DOCX（要求目标路径尚不存在） |
| `typeast publish entry.md` | 全流程（含 `pre-publish` 与 `post-publish`） | 成品 DOCX、配套 `.build.json` 与发布后动作 |
| `typeast inspect` | 已注册扩展 | 输入提供器、解析器、规则、Hook 和样式集总览 |
| `typeast inspect inputs\|parsers\|renderer\|hooks [NAME]` | 分类或扩展 | 概览表或实现详情与帮助 |
| `typeast inspect styles [NAME]` | 命名样式集 | 数量与使用方，或样式键与 Python 默认定义 |
| `typeast inspect pipeline entry.md` | 至 `post-parse` 和规则规划 | 有效队列、来源、规则匹配与发布计划 |
| `typeast inspect pipeline entry.md --final` | 至最终 AST | 实际执行的 Transform 和最终的 Write、Layout 计划 |
| `typeast clean` | 工作区 `output-dir` | 清空目录内容，可用 `--dry-run` 预览 |

`entry.md` 代表必填的 Markdown 模板路径，例如 `manuscript/main.md`。`--config` 只选择工作区配置。省略模板时命令以退出码 `2` 结束。详见[指定目标模板](../guide/workspace-and-config#template-path)。

只有一份 `entry.md` 时，在同目录的 `pyproject.toml` 中加入空表 `[tool.typeast]`，即可运行 `typeast render entry.md -o preview.docx`。需要在工作区之外渲染时，请使用[独立引擎 Python API](./python-api#standalone-engine)。

### 执行到 PARSE {#parse}

每次构建只需选一条命令。三个命令都从 `INIT` 开始。`LOAD` 阶段解析 profile、覆盖参数和配置的 Hook 队列，包括发布 Hook 的名称和所属阶段。未注册的 Hook 即使要到后面才执行，也会在这里报错。`PARSE` 阶段执行 `pre-parse`、Parser 和 `post-parse`，检查 AST 结构并校验各来源的参数。请让这些阶段的插件回调保持轻量。

修改原稿后，可运行 `typeast parse manuscript/main.md --json`。Typeast 默认不生成文件，在 `pre-render` 之前结束，跳过 Renderer 回调和 Word 自动化。

`render` 接着执行 `pre-render`，在 `post-render` 结束后写出中间 DOCX。`publish` 继续执行至 `post-publish`。两者都能直接运行。解析成功无法保证后续规则匹配或 DOCX 输出成功。

用 `inspect pipeline` 预览解析后 AST 上的规则匹配，用 [`--final`](#inspect-final) 查看转换后的结果。只需检查已加载的配置时，可以调用 [`engine.validate_parameters(source)`](./python-api#validate-parameters)，无需解析 Markdown。

#### 导出组合后的 AST {#parse-output}

```sh
typeast parse manuscript/main.md -o output/main.ast.json --json
pandoc -f json -t plain output/main.ast.json
```

第二条命令要求终端能在 `PATH` 中找到 `pandoc`，Typeast 不会修改 `PATH`。要在 Python 中调用与 Typeast 相同的程序，参见 [`pandoc()`](./python-api#pandoc)。

`parse` 的两个选项可以单独使用，也可以同时使用。

| 选项 | 输出位置 | 内容 |
| --- | --- | --- |
| `-o FILE.json` 或 `--output FILE.json` | 新建的 UTF-8 文件 | 执行 `post-parse` 并通过参数校验后的标准 Pandoc 文档，包含 `pandoc-api-version`、`meta` 和 `blocks` |
| `--json` | 标准输出 | 单个[诊断对象](./build-report)。成功时包含 `source` 和生效的 `profile`。成功导出后增加绝对路径 `output`。标准输出中没有 AST。 |

相对输出路径从当前工作目录解析。Typeast 会创建缺失的父目录。每次导出请选用新的 `.json` 文件名。路径已存在时返回 `output_exists`，退出码为 `1`。使用其他后缀或 `-o -` 时返回 `invalid_arguments`，退出码为 `2`。使用 `--json` 时，分别检查 `ok` 和 `output`。若导出后输入提供器清理失败，退出码为 `1`，`output` 仍指向本次写出的文件。重试时请换用新路径。

文件保留 `post-parse` 补写的引用编号等改动，以及 Pandoc 的 ID、class、属性和文档元数据。资源路径仍相对于入口文件所在目录。按本例转换包含本地图片的文档时，可以给 Pandoc 加上 `--resource-path=manuscript`。

`parse --json` 成功时返回 `input.provider`、`input.identity` 和相对于工作区根目录的 `resource_base`。默认输入是 [`filesystem`](../builtins/filesystem)，`identity` 为 `null`。例如，运行 `typeast parse manuscript/main.md --input git::HEAD -o doc.json --json` 后，应将对应提交的资源交给 Pandoc。标准 Pandoc JSON 只保存资源引用。需要核对文件指纹时，使用 [Python 解析快照](./python-api#restore-parse)。

导出时省去 `build`、`params`、`provide` 等控制字段和内存中的来源、作用域关联。需要查询局部参数或定位节点所在的源文件时，使用 [`typeast.workspace.parse()` 和 `read_source()`](./python-api#parsed-tree)。

需要[可恢复的解析结果](./python-api#restore-parse)时，在 Python 中调用 `ParsedDocument.to_json()`。其中的 `pandoc` 与 `-o` 导出的文档相同，恢复渲染需要的扩展信息单独保存在 `typeast` 中。

### 退出码

- `0` — 执行成功
- `1` — 命令执行失败或查询未命中
- `2` — 命令行参数或用法错误

使用 `init`、`parse`、`render`、`publish` 或 `inspect` 时，加 `--json` 可在以上三种退出码下从 stdout 读取单个 UTF-8 JSON 对象。缺少必填参数、选项值不在允许范围内或选项冲突时，命令返回 `2`，并在 `diagnostics` 中给出 `invalid_arguments` 和帮助提示。例如，`typeast parse --json` 缺少模板路径。补上路径后可执行 `typeast parse manuscript/main.md --json`。

## 通用选项

| 选项 | 适用命令 | 行为 |
| --- | --- | --- |
| `--config file.toml` | `inspect`、`parse`、`render`、`publish`、`clean` | 只读取指定文件中的 `[tool.typeast]`。省略时向上查找包含该表的 `pyproject.toml` |
| `--profile NAME` | `inspect pipeline`、`parse`、`render`、`publish` | 显式选择 profile，优先于 `build.profile` |
| `--set KEY=VALUE` | `inspect pipeline`、`parse`、`render`、`publish` | 用 YAML 值覆盖点号分隔的入口字段，可重复传入 |
| `--input PROVIDER[::SELECTOR]` | `inspect pipeline`、`parse`、`render`、`publish` | 默认 `filesystem` 直接读取当前文件，不接受选择值。`git::HEAD` 读取指定提交 |
| `--skip-hook NAME` | `inspect pipeline`、`parse`、`render`、`publish` | 本次跳过指定 Hook，包括追加队列中的同名项。可多次传入 |
| `-o, --output file.json` | `parse` | 将 [`post-parse` 后的 AST](#parse-output) 写入新的 Pandoc JSON 文件 |
| `-o, --output file.docx` | `inspect pipeline`、`render`、`publish` | 分别指定计划路径、中间稿路径或成品路径，相对路径从当前工作目录解析 |
| `--dry-run` | `clean` | 列出拟删除的文件、链接和子目录 |
| `--explain SELECTOR` | `inspect pipeline` | 列出匹配的节点、候选规则、选择器优先级与选中结果 |
| `--final` | `inspect pipeline` | 执行 AST 回调，检查最终规则匹配。与 `--explain` 合用可对照两棵树 |
| `--format {auto,rich,plain}` | `inspect`、`parse`、`init`、`clean` | 选择结果与诊断信息的显示方式 |
| `--json` | `init`、`inspect`、`parse`、`render`、`publish` | 向 stdout 输出单个 UTF-8 JSON 对象（`schema_version: 3`） |
| `--progress {auto,rich,plain}` | `publish`、`render` | 选择 stderr 上的进度显示方式 |
| `--quiet` | `publish`、`render` | 隐藏进度和普通警告，优先于 `--progress rich`。文本模式在 stderr 保留错误和编号另存提示。使用 `--json` 时从 stdout 读取全部警告 |

`parse --json` 和 `inspect pipeline --json` 返回生效的 `profile`。参阅[入口覆盖参数](../guide/workspace-and-config#entry-overrides)了解合并顺序和引号用法。

```sh
typeast parse manuscript/main.md --set build.read-only=false --json
typeast inspect pipeline manuscript/main.md --set 'build.pre-publish=[]' --set build.output-filename=proof
```

扩展可以为自己的 `params` 命名空间[声明带类型的 CLI 选项](../extending/metadata-and-cli)。`parse`、`render`、`publish` 和 `inspect pipeline` 支持同一组扩展选项，指定相同的 `--config` 时，`--help` 会列出相同的扩展选项。传参不会启用 Hook，也不会让构建多执行一个阶段。显式指定 Hook 参数时，该 Hook 必须在应用 `--skip-hook` 后仍留在队列中，否则报 `inactive_hook`。跳过未注册的 Hook 会报 `unknown_hook`。扩展选项和 `--set` 按书写顺序生效，局部参数可以覆盖最终默认值。在组合工作区中，运行 `typeast inspect renderer transform::reading-note --json` 可查看 `detail.cli`。

## 结果展示

```sh
typeast inspect pipeline manuscript/main.md
typeast inspect --format rich hooks --builtins
typeast inspect hooks svg-rasterize --lang zh-CN --format plain
typeast parse manuscript/main.md --json
```

`--format` 控制命令结果的展示，`--progress` 控制构建期间的实时进度。运行 `inspect` 时，`--format` 可以放在分类名或 `pipeline` 之前，也可以放在后面。

| 模式 | 行为 |
| --- | --- |
| `auto`（默认） | 在交互终端使用 Rich。管道、重定向文件和 `TERM=dumb` 或 `TERM=unknown` 的终端使用纯文本。结果写入 stdout，诊断写入 stderr，两条输出流分别判断。 |
| `rich` | 强制使用表格、Markdown 帮助和错误面板。重定向后写出静态 UTF-8 文本，不含终端样式控制码。 |
| `plain` | 保留原有的逐行输出与 Markdown 帮助源码。 |

设置 `NO_COLOR` 可关闭颜色并保留布局。所有命令都以 UTF-8 写入重定向的 stdout 和 stderr，包括纯文本、Rich 输出和参数错误。在 Windows 上，即使默认代码页不同，也请用 UTF-8 解码这两条输出流。`--json` 优先于 `--format`，使用 [CLI JSON 格式版本 3](./build-report)。`--help` 仍显示文本帮助。

- `init` 列出本次写入的文件。Rich 视图还会按生成内容显示目录树和适用的后续命令。单独指定 `--format` 时保留交互提问。
- `parse` 成功时显示入口路径，导出时也显示 AST 路径。Rich 和 JSON 还会给出生效的 profile。失败时尽量给出诊断码、来源、字段和处理建议。Rich 用路径树显示循环引用。
- `clean` 显示条目数量和输出目录，预览时在 stdout 逐项列出路径。所有显示模式都将警告与错误写到 stderr。

### 扩展诊断 {#extension-diagnostics}

`parse --json` 和 `inspect pipeline --json` 共用截至 `post-parse` 的步骤。只有后者额外预览 Renderer 匹配。扩展回调失败时，可通过 `stage` 和 `extension` 定位阶段和扩展。对整个阶段执行检查时，`extension` 可以为 `null`，例如延迟回调结束后的最终 AST 校验。某个 Hook 把块替换成字符串时，`diagnostics` 中会出现如下诊断。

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

`invalid_parser_result` 表示解析器返回的文档结构有误，或 [Pandoc API 版本不兼容](./python-api#parser-document)。Transform 替换的节点也会经过 AST 校验。用 `inspect pipeline` 的 `--final` 检查 AST 回调，运行 `render` 或 `publish` 验证 DOCX 回调，详见[扩展执行边界](../extending/lifecycle-and-hooks#ast-validation)。

规则或延迟回调失败时，[`origin`](./build-report#rule-origin) 标明对应的规则匹配。`path` 优先指向插件报告的文件，默认取该次匹配的来源路径。

`inspect pipeline` 在匹配规则时还可能报告 Layout 声明回调的错误。运行 `render` 或 `publish` 时，`defer` 表示延迟回调或最终 AST 校验失败，`invalid_docx` 表示 [DOCX 包校验](../extending/word-and-postprocess#docx-integrity)失败。Python 调用方可捕获 `typeast.DiagnosticError`，通过 `as_dict()` 读取诊断字段，通过 `__cause__` 查看原始异常。

使用 `--input git::HEAD~1` 时，结合[输入标识](./build-report#input-diagnostics)和工作区相对路径定位。Plain 与 Rich 诊断会显示版本。在 JSON 中查看 `diagnostics[].input`，管线预览还可查看 `warnings[].input`。发布时，`baseline` 标明错误来自 `git-review` 打开的审阅基线。

## 构建进度

```sh
typeast publish manuscript/main.md
typeast publish manuscript/main.md > result.txt
typeast publish manuscript/main.md --progress plain 2> build.log
typeast render manuscript/main.md -o preview.docx --progress rich
typeast publish manuscript/main.md --quiet
```

`publish` 和 `render` 都将进度写入 **stderr**。默认的 `auto` 模式在 stderr 连接交互终端时启用 Rich 实时视图。如果 **stdout** 也连接交互终端，DOCX 路径只在摘要中显示一次，末尾不再重复打印 `DOCX:` 行。

未指定 `--json` 时，可以重定向 stdout 获取路径。例如 `> result.txt` 在成功时保存一行 `DOCX: <路径>`，终端仍显示实时摘要。 使用 `--progress plain`、`--quiet` 或重定向 stderr 时，即使手动选择了 `--progress rich`，CLI 也会在成功后向 stdout 写出路径。

未指定 `--json` 时，构建失败会在 **stderr** 先显示主错误，再依次显示每条关联诊断。纯文本、Rich 和 `--quiet` 下的顺序一致。加上 `--json` 后，在 stdout 的 `diagnostics` 中按相同顺序读取错误。

- **`plain`** 逐行输出带时间戳的日志。等待期间每五秒重复提示当前操作。重定向 stderr 或将 `TERM` 设为 `dumb`、`unknown` 时，默认使用此模式。
- **`rich`** 在交互终端原地刷新。重定向时会写入静态摘要，不含光标控制序列。设置 `NO_COLOR` 可关闭颜色。

`publish` 依次展示 `INIT`、`LOAD`、`PARSE`、`RENDER` 和 `PUBLISH`。每次执行的 Hook 都按顺序单独列出耗时，包括重复调用。`render` 在 `RENDER` 结束。工作区在 `post-parse` 完成后、`pre-render` 开始前从 `PARSE` 切换到 `RENDER`，两个队列都为空时也遵循这一边界。Rich 显示的各阶段最终耗时与[构建报告](./build-report)中的 `stage_timings_seconds` 一致。

进度显示 Transform 调用和 `svg-rasterize` 处理的本地 SVG 文件，同一图片只计一次。没有已知总数时显示当前操作和耗时。摘要列出产物和大小。失败时请查看阶段、诊断提示和环路引用树。

`publish` 摘要使用[构建报告](./build-report)中的 `elapsed_seconds`，包含发布后动作的耗时。Word 操作连续 15 秒没有进度更新时，纯文本日志和实时界面会提示检查隐藏的对话框以及 `TEMP`、`TMP` 目录的写入权限。Word 会继续运行。需要保留每个操作的日志时，可使用 `--progress plain`。

### 读取本次构建结果 {#build-json}

```sh
typeast render manuscript/main.md -o preview.docx --json
typeast publish manuscript/main.md --keep-intermediate --quiet --json
```

使用 `--json` 时，stdout 只输出一个 [CLI 结果对象](./build-report#build-outputs)，交互终端也一样。进度仍写入 stderr。`--quiet` 可以隐藏进度，JSON 内容保持完整。

先读 `ok` 和 `diagnostics`。构建开始后，`stage` 表示本次到达的最后一个工作区阶段。即使成功，也应检查 `warnings`。`outputs` 按构建过程中确认产物的顺序列出各项的 `name` 和 `path`。构建失败时仍可能有产物。例如，发布后 Hook 返回值有效但 `ctx.report` 无效时，`outputs` 仍列出返回的文件。

若 `warnings` 包含 `output_renamed`，请按 `outputs` 打开带编号的文件。若 `diagnostics` 包含 `output_rollback_failed`，即使 `outputs` 为空，也要核对两条诊断中的路径和 DOCX 的权限。若 `post-publish` 回调失败且报告无法更新，回调错误排在最前，报告可能仍显示 `running`。

## 初始化工作区（`init`） {#init}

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
typeast inspect renderer write::keep-together --lang zh-CN
typeast inspect renderer transform::section --builtins --lang zh-CN
typeast inspect renderer layout::page-layout --json
typeast inspect pipeline manuscript/main.md --explain "Div.keep-together" --json
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
typeast inspect hooks word-update
typeast inspect styles
typeast inspect pipeline manuscript/main.md --set build.output-filename=proof --json
```

用 `inspect parsers composable-markdown` 查阅[语法和 AST 示例](/zh-CN/builtins/composable-markdown)，用 `inspect renderer running-title` 查阅[页眉标题规则](/zh-CN/builtins/running-title)。

### Renderer 标识 {#renderer-identifiers}

完整标识为 `transform::名称`、`write::名称` 或 `layout::名称`。当已注册的 Renderer 中只有一个使用该名称时，可以省略类型前缀。例如，`typeast inspect renderer section --builtins` 和 `typeast inspect renderer transform::section --builtins` 打开同一份帮助。

如果同时注册了 `transform::note` 和 `write::note`，执行 `inspect renderer note` 会返回 `ambiguous_rule`，并列出两个可选标识。指定类型后只在该类型中查找，找不到时返回 `unknown_rule`。

脚本可以把 `detail.identifier` 直接传给下一次查询。即使输入短名，JSON 也始终返回完整标识。目录单独保留 `name`、`stage` 和 `plugin`。其中 `plugin` 说明注册来源，如 `example::Plugin`。

### 查询结果

`--explain` 接受[选择器](../extending/renderer)，列出选中节点的候选规则与优先级。

- 按名查询帮助默认读取扩展声明的 Markdown 文件。指定 `--lang zh-CN` 或 `--lang zh` 时，优先读取同目录下的 `.zh-CN.md` 译文。缺少译文时回退到原文件。
- 传 `--builtins` 可跳过当前工作区插件，仅查询内置扩展（不能与 `--config` 或 `pipeline` 合用）。
- 列表查询仅读取 `summary` 与注册元数据；包内 Markdown（`docs`）只在按名查询具体项时按需读取。

| 分类 | 纯文本列头 | 含义 |
| --- | --- | --- |
| `inputs` | `INPUT`、`SUMMARY` | 内置 `filesystem`、`git` 和自定义 `@input_provider` 扩展 |
| `parsers` | `PARSER`、`SUMMARY` | 内置 `composable-markdown`（支持 `.compose` 链接）及插件解析器 |
| `renderer` | `STAGE`、`RENDERER`、`SELECTOR`、`SUMMARY` | Transform、Write 和 Layout 声明 |
| `hooks` | `STAGE`、`HOOK`、`SUMMARY` | 按阶段列出已注册回调（详情含 `requires_word`、`layout`、`read_only`） |
| `styles` | `STYLE SET`、`STYLES`、`RULES` | 样式数量及关联规则或 `global` |

在 `--json` 模式下：
- `inspect --json` 返回 `inputs`、`parsers`、`renderer`、`hooks` 和 `styles` 的精简概览。单独查询一类可获取完整目录记录，例如 `inspect hooks --json`。
- 按名查询输入提供器、解析器、Renderer 或 Hook 时，结果包含 `detail.kind`、`detail.docs`（解析后的包内引用或 `null`）和 `detail.documentation`（Markdown 正文、文档字符串或空串）。只有声明了命令行选项的扩展才含 `detail.cli`。
- `inspect renderer --json` 的 `renderer` 数组列出三个阶段的声明。按名称查询时，`detail.kind` 为 `renderer`，`detail.stage` 为 `transform`、`write` 或 `layout`。管线预览的 `rules` 记录匹配计划，实际调用见[构建报告](./build-report)。
- `inspect styles NAME --json` 的 `detail.kind` 为 `style_set`，没有帮助文档字段。它在 `detail.styles` 中按样式键给出类型、显示名与 Python 默认属性。`detail.rules` 列出引用该样式集的完整 Renderer 标识。管线中 `rules`、`transforms`、`candidates` 记录的 `identifier`，以及 `layouts[].layout` 和 `sections[].transform` 也使用同一格式。

### 对照解析后与最终 AST {#inspect-final}

`inspect pipeline` 默认在 `post-parse` 后预览规则。若 Transform 给表格加上 `custom-style`，此时还看不到新增的 `table-header` 匹配。运行 `typeast inspect pipeline manuscript/main.md --final --explain "Table" --json` 可以在一次调用中比较前后结果。

`--final` 继续执行 `pre-render`、Transform 和 `defer`，校验最终 AST，再按实际构建的方式选择 Write 与 Layout、检查写入目标和布局参数。插件可能执行文件操作或生成缓存。引擎到此停止，不调用 Write 和 Layout 的执行函数，也不运行 `post-render`、Word 或发布步骤，不生成 DOCX 和构建报告。

选择器在两棵树上独立查询。先看 `explain_post_parse` 的 `final_index`，再看 `explain` 的 `post_parse_index`。索引指向另一棵树里的同一对象，即使其类名已经变化、无法再命中查询。`null` 表示该对象被移除或为新建。不能用相同序号或 ID 推断[局部状态](../extending/renderer#node-lifetime)是否延续。实际的 DOCX 回调见[构建报告](./build-report)。

### 如何判断管线检查结果 {#inspection-diagnostics}

运行 `typeast inspect pipeline manuscript/main.md --json` 检查入口并预览规则匹配。若要在构建实际使用的 AST 上核实警告，保持输入、profile 和覆盖参数不变，运行 `typeast inspect pipeline manuscript/main.md --final --json`。需要变换后的 AST 时，可以直接使用 `--final`。

检查只收集实际执行过的扩展发出的警告。例如，启用 `svg-rasterize` 后，`--final` 会运行它，可能报告 `ignored_raster_settings`。快速预览在该 Hook 之前结束。两种模式都不会运行 DOCX 回调。

| 检查项 | 默认预览 | `--final` |
| --- | --- | --- |
| 同一规则键的最高优先级并列（`rule_conflict`） | 警告。该键没有胜出者，其他键照常匹配 | `pre-render` 后选择 Transform，或 `defer` 后选择 Write 和 Layout 时若有冲突，报错 |
| Layout 写入目标重叠（`layout_conflict`） | 警告。`layouts` 保留双方声明 | 最终 AST 上的写入目标重叠时报错 |
| 队列或来源参数无效、Write 目标不受支持、Layout 校验器报错 | 错误 | 错误 |
| 互斥分节标记重叠、Layout 只覆盖节的一部分 | 尚未执行分节标记 | 检查最终 AST 中保留的分节标记和可见内容范围 |

Transform 可能移除引起冲突的 class，也可能添加 class 引入新冲突。回调主动抛出的诊断始终视为错误，即使用了同名的冲突代码。`--explain` 只筛选匹配解释，检查仍覆盖整个入口。

加上 `--json` 时，结合退出码读取 stdout 中的一个 JSON 对象。Plain 和 Rich 格式把警告和错误写到 stderr。

- **0** 表示 `ok: true`。即使 `diagnostics` 为空，也要查看 `warnings`。
- **1** 表示 `ok: false`。逐项查看 `diagnostics` 和已有的 `warnings`。相互独立的队列项、来源参数和节点匹配问题会一起报告。例如，Write 规则并列时，仍可检查另一节点是否覆盖完整的节。若分节边界本身无效，则跳过依赖该边界的检查。Parser 或 AST 回调失败时，依赖它的步骤停止执行，不会重试。
- **2** 表示 `invalid_arguments`。先修正命令行，此时检查尚未开始。

下面是默认预览成功时的 `coverage` 对象。

```json
{
  "executed": ["init", "load", "pre-parse", "parse", "post-parse"],
  "planned": ["pre-render", "transform", "defer", "docx", "write", "layout",
              "post-render", "pre-publish", "publish", "post-publish"]
}
```

`executed` 按顺序列出已完成的步骤，包括已经过的空队列。其中 `parse` 表示解析器和首次 AST 扫描。已安排的回调见 `queues`，Transform 实际调用次数见 `transforms`。加上 `--final` 后，`pre-render`、`transform`、`defer` 移至 `executed`，仅规划的步骤从 `docx` 开始。退出码为 `1` 时，`executed` 截止到最后一个已完成的步骤，`planned` 为空。即使提供器清理输入失败，结果也会保留已完成的步骤及其 `warnings`。检查成功仍需通过实际构建验证 DOCX 原生操作和 Word 自动化。

### 如何阅读 Rich 视图

`inspect hooks` 按阶段列出已注册的 Hook。Word 列的 **Yes** 表示该 Hook 声明需要桌面 Word。窄终端中，摘要会移到名称下方。按名称查询时，终端会渲染包内 Markdown 帮助并高亮代码示例。

`inspect pipeline` 展示入口和所选 profile 实际安排的 Hook。实线标出引擎默认阶段，虚线标出 Hook。

- **CHECKED** 默认涵盖 `post-parse` 和规则预览。使用 `--final` 时，还包含 `pre-render`、Transform 和延迟回调。
- **PLANNED** 默认从 `pre-render` 开始，使用 `--final` 时从 DOCX 转换开始。输出路径和 Word 标记描述发布计划。
- **DOCUMENT ORDER** 依次列出文稿、ID 和类名。工作区内的路径相对于工作区根目录。

### `inspect pipeline` 的 JSON 字段

| 字段 | 含义 |
| --- | --- |
| `coverage.executed`、`coverage.planned` | 已完成的步骤和发布计划中尚未执行的步骤 |
| `warnings`、`diagnostics` | 已执行步骤产生的警告、预览冲突和阻断错误。优先级并列时查看 `match.key`，Transform 冲突还可查看 `match.when`。 |
| `config`、`source`、`profile`、`plugins`、`pandoc` | 配置文件、入口路径、选中 profile、插件工厂与 Pandoc 版本 |
| `input` | 使用 `git` 等输入提供器时，包含提供器名称 `provider` 和解析后的标识 `identity`。读取工作树时省略。 |
| `style_sets` | 本次计划中启用的样式集名称 |
| `requested_parser`、`parser`、`classes` | 显式选择的解析器、实际解析器及入口类名 |
| `queues` | 入口合并后的六个阶段有效队列 |
| `templates`、`parts`、`layouts` | 已加载的来源、按顺序排列的实例及计划的布局作用域 |
| `ast_stage` | 默认为 `post-parse`。`--final` 时为 `final` |
| `rules` | 入选规则与匹配节点数。默认预览三个阶段，最终树只列 Write 和 Layout |
| `transforms` | 仅 `--final`。逐条汇总实际执行的 Transform 次数 `calls` 和延迟回调数 `deferred` |
| `sections` | 仅 `--final`。按最终树顺序列出保留的[分节标记](/zh-CN/builtins/section)。`transform`、`path`、`index` 定位规则和节点。`section_id` 是逻辑节编号，文档为 0。`exclusive` 和 `page_break` 记录互斥和换页请求。物理节由 Writer 在写出时确定。 |
| `explain` | 指定 `--explain` 时，在 `ast_stage` 对应的树中列出命中节点、从根到父节点的 `ancestors` 及候选规则 `candidates`，含 `selected`、`specificity` 和 `reason` |
| `explain_post_parse` | 同时指定 `--final --explain` 时，列出 `post-parse` 后的命中节点和候选，便于对照 `explain` |
| `ast_schedule` | `post-parse` 和 `pre-render` 队列，每次整篇调用列出来源 `paths`。是否执行以 `coverage` 为准 |
| `output`、`output_read_only`、`requires_word` | 计划输出路径、只读标记及发布队列声明的 Word 依赖 |

## 发布选项（`publish`）

```sh
typeast publish manuscript/main.md --keep-intermediate
```

`render` 只新建 DOCX。默认路径已被占用、`-o` 指定的文件已存在，或其他进程抢先写入时，命令都返回 `output_exists`，保留已有文件。诊断的 `field` 为 `output`，`path` 指向请求的目标文件。如果父目录被普通文件占用，命令返回 `io_error`。这时请先修复目录再重试，使用 `--keep-intermediate` 时也一样。

`publish` 通常会替换目标文件。如果另一次发布持有目标锁，或因权限问题无法替换已有文件，Typeast 会依次尝试 `main-1.docx`、`main-2.docx` 等文件名。请以命令返回的实际路径为准，构建报告使用相同的主文件名。

要对比两个提交，请在 Git 工作区中运行下例，确保两个版本都包含入口和配置。命令通过 `--set` 显式安排审阅步骤。

```sh
typeast publish manuscript/main.md --input git::HEAD --set 'build.pre-publish=[git-review]' --diff-base HEAD~1 --diff-deletions strike
```

| 选项 | 行为 |
| --- | --- |
| `--keep-intermediate` | 在 `pre-publish` 之前额外保留中间稿到 `<output-dir>/intermediate/`，不受 `-o` 或 `build.output-subdir` 影响。已有中间稿会保留，新副本按序号另存，实际路径记入 `intermediate_output` |

`--diff-base COMMIT` 和 `--diff-deletions {comments,strike}` 由 [`git-review`](../builtins/git-review) 声明，分别设置 `params.hook.git-review.base` 与 `params.hook.git-review.deletions`。未指定基准时，Hook 自动查找 HEAD。删除内容默认以批注展示。两个选项均要求有效的 `build.pre-publish` 队列中已安排该 Hook。

`--input git::REV` 单独选择正文版本。`--skip-hook git-review` 从本次构建中移除审阅步骤，可与 `--input` 同时使用。通过 `typeast inspect inputs git` 查看输入提供器的说明。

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

- 清理范围取自[工作区配置](../guide/workspace-and-config)中的 `output-dir`，默认为 TOML 文件旁的 `output/`。通过 `-o` 写到该目录外的文件会保留。
- 清理只看目录范围，不加载插件，也不读取 `.build.json`。插件在任何阶段生成的可丢弃文件都可以放入该目录。
- 清理只移除目录内的链接和目录联接本身，不跟随它们访问目标。输出根目录不能经链接跳转，不能包含工作区或原稿根目录，也不能指向工作区的 Git 或 Typeast 内部目录。
- 工作区正在执行 `parse -o`、`render` 或 `publish` 时，清理会跳过整个工作区并发出提示，命令成功返回，删除数为 0。若其他程序占用某个文件，Typeast 会继续清理其余条目，报告失败并返回非零退出码。关闭占用文件的程序后可以重试。
