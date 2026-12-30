---
title: AI Agent 协作指南
description: 为工作区约定协作方式，选择合适的构建阶段，用离线帮助、JSON 诊断与构建报告核实修改。
---

# AI Agent 协作指南

正文用 Markdown 编写，共享样式集中放在 YAML 中，便于作者在 Git 里逐项核对。需要在 Word 中查看改动时，可以启用 [`git-review`](/zh-CN/builtins/git-review)。Agent 可通过 `parse` 和 `inspect` 的 JSON 输出检查修改结果。

## 组织作者与 Agent 的协作

`typeast init .` 会生成根目录的 `AGENTS.md`。`manuscript` 和 `plugin` 模板会为各自的目录生成一份补充说明，`combined` 同时生成两份。可以按项目需要修改这些文件。

| 文件 | 建议记录的内容 |
| --- | --- |
| 根目录 `AGENTS.md` | 环境管理工具（`uv`、Poetry、Conda/venv）、常用构建命令、清理注意事项与交接要求 |
| `manuscript/AGENTS.md` | 写作风格、术语规范、章节组织方式、引用约定以及禁止改动的事实与数据 |
| `src/AGENTS.md` | 本地插件结构、`params`/`provide` 约定、预设打包要求与隔离测试命令 |

Agent 可以起草、重排章节、修复语法或布局错误，并按需构建至相应阶段。作者通过 Git 差异或 Word 中的 `git-review` 批注与删除线逐项决定是否采纳。

---

## 如何核对一次修改

先核实已安装的版本和工作区约定。下文命令在工作区根目录运行，请将 `manuscript/main.md` 换成实际入口。纯插件项目应在使用该插件的工作区里执行文档命令。

### 1. 修改前检查工作区

先确认目录结构、profile 名称和已启用的扩展。

1. 先读根目录的 `AGENTS.md`，再读待编辑目录下的补充说明。
2. 查看 `pyproject.toml` 或 `--config` 指定文件的 `[tool.typeast]`，核对 `source-root`、`output-dir`、`defaults` 和 `plugins`。阅读配置指定的共享默认值和入口 frontmatter。
3. `typeast inspect --builtins --json` 可在不加载本地插件的情况下查看已安装的内置扩展。在可信工作区中用以下命令一并查询本地插件。即使不加 `--final`，管线检查也会运行解析器和截至 `post-parse` 的 Hook。

```sh
typeast inspect --json
typeast inspect renderer transform::section --json
typeast inspect hooks git-review --json
typeast inspect pipeline manuscript/main.md --json
```

uv 项目在命令前加 `uv run`，Poetry 项目加 `poetry run`。已激活 Conda 或虚拟环境时直接调用 `typeast`。如果入口定义了 profile，检查和发布时请使用相同的 `--profile NAME` 与覆盖参数。

### 2. 选择命令并读取输出

所有文档命令（`inspect pipeline`、`parse`、`render`、`publish`）都必须显式传入 Markdown 模板路径（省略会以退出码 `2` 结束）。

| 任务 | 推荐命令 | 说明 |
| --- | --- | --- |
| 发现扩展和 CLI 参数 | `typeast inspect --json` | 列出 `inputs`、`parsers`、`renderer`、`styles`、`hooks` |
| 查询扩展帮助 | `typeast inspect hooks git-review --json` | 读取 `detail.documentation` 和可选的 `detail.cli`。样式集查询 `inspect styles NAME --json` 返回 `detail.styles` 和 `detail.rules`。 |
| 查询队列和规则 | `typeast inspect pipeline manuscript/main.md --explain "Table" --json` | 查看 `post-parse` 后的 `queues`、`parts`、`rules`、`explain` 和 `requires_word` |
| 核对最终匹配 | `typeast inspect pipeline manuscript/main.md --final --explain "Table" --json` | 执行 AST 回调，可能有副作用。比较 `explain_post_parse` 和 `explain` |
| 快速解析改动 | `typeast parse manuscript/main.md --json` | 执行到 `post-parse`，检查 AST 结构和来源参数 |
| 核对组合后的 ID 和引用文字 | `typeast parse manuscript/main.md -o output/review.json --json` | 选择尚不存在的路径，检查 `ok` 后从 `output` 指定的文件读取 [Pandoc AST](../reference/cli#parse-output) |
| 快速生成中间 DOCX | `typeast render manuscript/main.md -o output/proof.docx --progress plain` | 执行到 `post-render`。目标路径必须尚不存在 |
| 按 profile 发布 | `typeast publish manuscript/main.md --profile draft --progress plain` | 仅在已定义 `draft` 时使用。先检查 `queues` 和 `requires_word`，名为 `draft` 的配置也可能启用 Word 或 Git 审阅。 |
| 完整发布 | `typeast publish manuscript/main.md --progress plain` | 写出 DOCX 与 `.build.json`。需要干净终稿时加 `--skip-hook git-review` |
| 预览清理范围 | `typeast clean --dry-run` | 执行 `typeast clean` 前务必先预览 |

只修改一章且该章能独立构建时，可以单独[解析](../reference/cli#parse)这一章。改动共享配置、组合关系或跨章引用时，解析全文入口。使用与目标构建相同的 profile 和覆盖参数。用 `inspect pipeline` 查看规则匹配，改动 Transform 或 `defer` 时加上 `--final`。需要 DOCX 时可直接执行 `render` 或 `publish`，两者都包含 PARSE。

#### 输出流与退出码

- `init`、`inspect`、`parse` 加 `--json` 后，退出码为 `0`、`1` 或 `2` 时都从 stdout 读取单个 UTF-8 JSON 对象，`schema_version` 为 `3`。插件的打印内容转到 stderr。即使检查成功，也要读取 JSON 的 `warnings` 数组，查看预览冲突。
- 退出码 `0` 表示成功。退出码 `1` 时根据 `diagnostics` 排查命令失败或查询未命中的原因。退出码 `2` 时先按 `invalid_arguments` 的 `hint` 核对命令用法，避免误改原稿或配置。
- 按完整的 `identifier` 匹配 Renderer，如 `write::table-header`。[构建报告](../reference/build-report)独立维护格式版本，`schema_version` 为 `2`，另用 `typeast_version` 记录引擎版本。
- `render` 和 `publish` 将进度和警告写入 stderr。重定向 stdout 或使用 `--progress plain`、`--quiet` 时，成功后从 stdout 读取 `DOCX: <path>`。

### 3. 排查失败和警告，核对构建报告

#### 结构化错误（`--json` 与 `DiagnosticError`）

交接[管线检查](../reference/cli#inspection-diagnostics)结果前，先核对 `coverage.executed` 和 `coverage.planned`。预览成功时也可能有 `warnings`。调整选择器前，先使用相同的 profile 和覆盖参数加 `--final` 核实。若冲突消失，说明 AST 回调已经解决了它。若冲突仍在，优先级并列时核对 `match.key`，Layout 冲突时对照写入目标。原生回调仍需用实际构建验证。

当 `parse --json` 或 `inspect pipeline --json` 返回 `"ok": false` 时，逐项查看 `diagnostics[]`，一起修正相互独立的错误。回调失败可能使后续检查无法执行，修复后应复跑同一条命令。

- 用 `code` 查询[诊断码速查](../reference/build-report#diagnostic-codes)。
- 通过 `stage` 和 `extension` 找到失败的解析器、规则、Hook、输入提供器、参数检查或延迟回调。
- 通过 `path` 和 `field` 定位文件和字段，例如 `blocks[0]`、`build.post-parse`、`params.transform.missing`。
- 规则失败时，用 [`origin.selector` 和 `origin.index`](../reference/build-report#rule-origin) 定位匹配节点。对于 `defer`，这些字段标明登记回调的节点。要修改的文件看 `path`，插件可能报告来自另一章的数据。
- 根据 `hint` 选择下一步检查或修改。

#### 配置错误与规则冲突

- 遇到 `invalid_workspace`、`invalid_toml`、`invalid_template`、`unknown_profile`、`wrong_hook_stage` 或 `inactive_hook` 时，核对 TOML、YAML 引用、入口 frontmatter 和生效的队列。遇到 `frozen_entry_config` 时，将对 `build`、`profiles` 或 `include` 的修改移到源文件中，或在 LOAD 前传入覆盖参数。
- 遇到 `rule_conflict` 时，查看 `match.ast_stage`、`match.ancestors` 和 `match.candidates`，按键核对候选规则。遇到 `layout_conflict` 时，核对布局声明的写入目标。运行 `render` 或 `publish` 验证 Write、Layout 和 DOCX 完整性。

#### 发布状态与警告

按实际发布路径查找报告。例如 `main-1.docx` 对应 `main-1.build.json`。如果渲染失败，已有报告可能来自上一次构建。

| `.build.json` 字段 | Agent 应核查的内容 |
| --- | --- |
| `status` | `running` 表示发布尚未结束，最终应为 `completed`。若为 `failed`，说明成品已写出，但后续动作失败。请查看 `post_publish` 中的 `error` 和 `diagnostic`。 |
| `warnings` | 遇到 `invalid_image` 时，向作者说明受影响的 DOCX 媒体部件（`field`）和源文件线索（`message`）。保留原图供作者核查。 |
| `word_toc_update` | `pending` 表示目录或图表目录仍需 Word 刷新。`not-applicable` 表示文档没有 `TOC` 域。要确认 Word 是否运行过，请查看 `word_export`。 |
| `word_navigation` | 初始值为 `not-run`。通过 `@hook.post_publish` 注册的导航检查可记录 `passed`、`failed` 或 `not-applicable`。 |
| `hooks` 与 `post_publish` | 确认预期 Hook 已按顺序执行，检查各自 `report` 统计与派生产物 `outputs`。 |
| `stage_timings_seconds` | `INIT`、`LOAD`、`PARSE`、`RENDER` 和 `PUBLISH` 五个阶段的耗时之和应与 `elapsed_seconds` 一致，允许有舍入误差。 |

### 4. 编辑原稿时的注意事项

- 保留作者陈述的事实、数据、参考文献、引文和结论，标出无法核实的内容。保留工作树中与当前任务无关的修改。
- 正文优先使用标准 Markdown，共享样式集中写在 `manuscript/defaults.yml` 的 `docx.styles` 中。
- 将 `[标题](chapters/foo.md){.compose}` 单独写成一段，前后留空行。放在文档顶层或文档级 Div 中，避开列表项。图片和附件的相对路径以声明它们的章节文件为准。
- 按参数的用途选择存放位置。
  - `title`、`author`、`lang` 等共享字段写在文件头顶层。
  - 扩展专用配置写在 `params.<类别>.<名称>.<键>`。
  - 需要子作用域继承的值写在 `provide.<命名空间>.<键>`。
  - 构建队列与输出选项写在入口或其默认配置的 `build` 中。组合时会忽略子章节的 `build` 设置。
- 将不可再生的文件放在 `output-dir` 之外。`typeast clean` 会清空该目录下的**全部内容**。清理前用 `typeast clean --dry-run` 预览。只有用户要求时，才提交生成的 `.docx`、`.pdf` 或 `.build.json` 文件。
- 若 `requires_word` 为 `true` 且当前环境无法使用桌面 Word，可用 `render` 生成中间 DOCX。需要发布时，选择不依赖 Word 的 profile，或为每个无法运行的步骤分别传入 `--skip-hook NAME`。去掉相应 Hook 的命令行选项，重新检查队列，并向作者说明跳过了哪些步骤。

### 5. 测试插件与预设

修改 `src/` 下的插件后，分别验证本地加载与安装后的行为。

- 从 `typeast` 导入 `renderer`、`hook` 和 [`toolkit`](../reference/python-api#toolkit)。对照[装饰器参考](../reference/python-api#decorators)，按需选择匹配节点的规则或进入队列的 Hook。
- 在 `[[tool.typeast.plugins]]` 中声明插件。包内使用 `from .renderer import add_label` 等相对导入，通过 `Plugin.install(engine)` 注册回调。
- 普通字段用 `ctx.meta.get(...)` 读取，扩展专用参数用 `ctx.meta.param(...)`，继承值用 `ctx.meta.inject(..., default=...)`。用 `CliOption` 声明有类型的命令行选项。来自 YAML 和 Python 的值也要校验。
- 在 `post-parse` 和 `pre-render` 中使用 `ctx.select(...)`，原地修改 `ctx.ast` 并返回 `None`。用 `ctx.resource_base / "plot.png"` 访问入口目录中的文件。解析时保留相对引用，插件按需在渲染时重新生成[临时资源](./what-is-typeast#temporary-resources)，并在使用结束后清理。
- 在 Parser 中用 `ctx.template.path` 定位模板，在 Renderer 规则中用 `ctx.path` 定位当前节点的源文件。插件自带资源用 `toolkit.resource_path(__file__, ...)` 定位，用 `toolkit.image_target(path)` 编码本地绝对图片路径。只读 DOCX Hook 应原样保留 `ctx.data`。
- 用 AST、元数据或作用域参数传递 JSON 兼容的跨阶段数据，避免依赖插件实例字段或全局变量。重复插入块时使用 `copy.deepcopy` 以避免 `ambiguous_node`。
- 在 PARSE 阶段用 [`ctx.resources.add(...)`](../extending/lifecycle-and-hooks#snapshot-dependencies) 声明插件依赖的本地文件。用 `ParsedDocument.from_json(parse(source).to_json(), config=...)`（`typeast.schema_version: 5`）和 `render_bytes(...)` 验证跨进程恢复。
- 在 `[tool.setuptools.package-data]` 中列出插件使用的资源，例如 `presets/*.yml`、`docs/*.md` 和 `assets/*`。提供双语帮助时，声明 `docs="pkg::docs/topic.md"` 并打包同目录的 `topic.md` 和 `topic.zh-CN.md`。
- 在 `TemporaryDirectory()` 中用虚构原稿运行 `unittest`。分发前执行 `uv build --wheel`，在独立环境中安装 wheel。用 `typeast inspect renderer transform::reading-note --json` 检查规则（替换为实际标识），再用 `include: <包名>::presets/...` 加载预设。

### 6. 工作区之外查阅在线文档

用 Markdown 索引查找单个主题，或下载完整文档离线阅读。

- Markdown 索引有[简体中文版](https://chrisis58.github.io/typeast/zh-CN/llms.txt)和[英文版](https://chrisis58.github.io/typeast/llms.txt)。
- 完整文档有[简体中文版](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)和[英文版](https://chrisis58.github.io/typeast/llms-full.txt)。

`llms.txt` 中的每个主题都直接链接到对应的 Markdown 文件（`.md`）。
