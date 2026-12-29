---
title: AI Agent 协作指南
description: 介绍作者如何在 Typeast 中与 AI Coding Agent 高效协作，并为 Agent 提供完整的离线发现、JSON 诊断、构建报告解读与安全编辑操作规范。
---

# AI Agent 协作指南

Typeast 从设计之初就面向人与 Agent 协同写作（**Agent Native**）。正文使用 Markdown，排版由声明式 YAML 管理。`parse` 和 `inspect` 都支持 JSON 输出。作者可以在 Git 中核对文本差异，也能通过 [`git-review`](/zh-CN/builtins/git-review) 直接在 Word 里审阅改动。

## 给作者：如何组织协作

`typeast init .` 会自动生成分目录的 `AGENTS.md`，让 AI Agent 无需反复叮嘱就能遵守工作区约定：

| 文件 | 建议记录的内容 |
| --- | --- |
| 根目录 `AGENTS.md` | 环境管理工具（`uv`、Poetry、Conda/venv）、常用构建命令、清理注意事项与交接要求 |
| `manuscript/AGENTS.md` | 写作风格、术语规范、章节组织方式、引用约定以及禁止改动的事实与数据 |
| `src/AGENTS.md` | 本地插件结构、`params`/`provide` 约定、预设打包要求与隔离测试命令 |

Agent 可以起草、重排章节、修复语法或布局错误，并按需构建至相应阶段。作者通过 Git 差异或 Word 中的 `git-review` 批注与删除线逐项决定是否采纳。

---

## 给 AI Agent 的详细操作规范

以下内容专为在 Typeast 工作区中作业的 AI Coding Agent 编写，请按此流程发现配置、执行校验、排查问题并安全交付。

### 1. 修改前先发现工作区现状

不要猜测目录结构、profile 名称或已启用的扩展。按以下顺序收集事实：

1. **读取协作约定**：先读根目录 `AGENTS.md`，写作任务再读 `manuscript/AGENTS.md`，插件任务再读 `src/AGENTS.md`。
2. **读取配置**：查看根目录 `pyproject.toml` 的 `[tool.typeast]`（`source-root`、`output-dir`、`defaults`、`plugins`）以及共享 YAML（通常为 `manuscript/defaults.yml`）。
3. **优先调用离线 CLI 查询真实注册表**（相比记忆或在线文档，离线 CLI 与当前安装的 Typeast 版本和本地插件完全一致）：

```sh
typeast inspect --json
typeast inspect renderer transform::section --json
typeast inspect hooks git-review --json
typeast inspect pipeline manuscript/main.md --json
typeast inspect pipeline manuscript/main.md --profile <name> --json
```

按工作区环境选择执行前缀：uv 项目用 `uv run`，Poetry 项目用 `poetry run`，已激活的 Conda/venv 环境直接调用 `typeast`。

### 2. 命令选择与非交互参数

所有文档命令（`inspect pipeline`、`parse`、`render`、`publish`）都必须显式传入 Markdown 模板路径（省略会以退出码 `2` 结束）。

| 任务 | 推荐命令 | 说明 |
| --- | --- | --- |
| 发现扩展和 CLI 参数 | `typeast inspect --json` | 列出 `inputs`、`parsers`、`renderer`、`styles`、`hooks` |
| 查询单个扩展详情与参数 | `typeast inspect <kind> <name> --json` | 返回 `detail.documentation`、`detail.cli`、`detail.styles` |
| 查询队列和规则 | `typeast inspect pipeline <entry.md> --explain "Table" --json` | 查看 `post-parse` 后的 `queues`、`parts`、`rules`、`explain` 和 `requires_word` |
| 核对最终匹配 | `typeast inspect pipeline <entry.md> --final --explain "Table" --json` | 执行 AST 回调，可能有副作用。比较 `explain_post_parse` 和 `explain` |
| 快速解析改动 | `typeast parse <entry.md> --json` | 执行到 `post-parse`，检查 AST 结构和来源参数 |
| 核对组合后的 ID 和引用文字 | `typeast parse <entry.md> -o output/review.json --json` | 选择尚不存在的路径，检查 `ok` 后从 `output` 指定的文件读取 [Pandoc AST](../reference/cli#parse-output) |
| 快速生成中间 DOCX | `typeast render <entry.md> -o <new.docx> --progress plain` | 执行到 `post-render`；目标路径必须尚不存在 |
| 草稿发布（跳过 Word/比对） | `typeast publish <entry.md> --profile draft --progress plain` | 适用于工作区已定义 `draft` profile 的情况 |
| 完整发布 | `typeast publish <entry.md> --progress plain` | 写出 DOCX 与 `.build.json`；需要干净终稿时加 `--skip-hook git-review` |
| 预览清理范围 | `typeast clean --dry-run` | 执行 `typeast clean` 前务必先预览 |

只修改一章且该章能独立构建时，可以单独[解析](../reference/cli#parse)这一章。改动共享配置、组合关系或跨章引用时，解析全文入口。使用与目标构建相同的 profile 和覆盖参数。用 `inspect pipeline` 查看规则匹配，改动 Transform 或 `defer` 时加上 `--final`。需要 DOCX 时可直接执行 `render` 或 `publish`，两者都包含 PARSE。

**输出流与退出码约定：**

- `init`、`inspect`、`parse` 加 `--json` 后，退出码为 `0`、`1` 或 `2` 时都从 stdout 读取单个 UTF-8 JSON 对象，`schema_version` 为 `2`。插件打印和警告写入 stderr。
- 退出码 `0` 表示成功。退出码 `1` 时根据 `diagnostics` 排查命令失败或查询未命中的原因。退出码 `2` 时先按 `invalid_arguments` 的 `hint` 核对命令用法，避免误改原稿或配置。
- 按完整的 `identifier` 匹配 Renderer，如 `write::table-header`。[构建报告](../reference/build-report)独立维护格式版本，`schema_version` 为 `1`，另用 `typeast_version` 记录引擎版本。
- `render` 与 `publish`：进度与警告写入 stderr；重定向 stdout 或使用 `--progress plain` / `--quiet` 时，成功后 stdout 打印一行 `DOCX: <path>`。

### 3. 诊断失败、警告与解读 `.build.json`

#### 结构化错误（`--json` 与 `DiagnosticError`）

交接[管线检查](../reference/cli#inspection-diagnostics)结果前，先核对 `coverage.executed` 和 `coverage.planned`。预览成功时也可能有 `warnings`。调整选择器前，先使用相同的 profile 和覆盖参数加 `--final` 核实。若冲突消失，说明 AST 回调已经解决了它。若冲突仍在，优先级并列时核对 `match.key`，Layout 冲突时对照写入目标。原生回调仍需用实际构建验证。

当 `parse --json` 或 `inspect pipeline --json` 返回 `"ok": false` 时，逐项查看 `diagnostics[]`，一起修正相互独立的错误。回调失败可能使后续检查无法执行，修复后应复跑同一条命令。

- 用 `code` 查询[诊断码速查](../reference/build-report#diagnostic-codes)。
- 通过 `stage` 和 `extension` 找到失败的解析器、规则、Hook、输入提供器、参数检查或延迟回调。
- 通过 `path` 和 `field` 定位文件和字段，例如 `blocks[0]`、`build.post-parse`、`params.transform.missing`。
- 规则失败时，用 [`origin.selector` 和 `origin.index`](../reference/build-report#rule-origin) 定位匹配节点。对于 `defer`，这些字段标明登记回调的节点。要修改的文件看 `path`，插件可能报告来自另一章的数据。
- 根据 `hint` 选择下一步检查或修改。

需要区分两类常见失败边界：

- **配置与队列错误**（`invalid_workspace`、`invalid_toml`、`invalid_template`、`unknown_profile`、`wrong_hook_stage`、`inactive_hook`、`frozen_entry_config`）：核对 `pyproject.toml`、YAML `include`、入口 frontmatter，并确认扩展未在加载后修改保留的入口控制字段（`build`、`profiles`、`include`）。
- 遇到 `rule_conflict` 时，查看 `match.ast_stage`、`match.ancestors` 和 `match.candidates`，按键核对候选规则。遇到 `layout_conflict` 时，核对布局声明的写入目标。运行 `render` 或 `publish` 验证 Write、Layout 和 DOCX 完整性。

#### 非阻断式警告与构建报告核查

Typeast 坚持**作者对内容负责**的设计原则。每次 `publish` 完成后，务必读取配套的 `<output>.build.json`：

| `.build.json` 字段 | Agent 应核查的内容 |
| --- | --- |
| `status` | 应为 `"completed"`。若为 `"failed"`，说明成品写出后某个 `post_publish` 动作失败，请查看 `post_publish` 中的 `error` 与 `diagnostic`。 |
| `warnings` | 核心 Writer 发出的非阻断诊断（例如 `invalid_image` 表示内嵌图片为空、无法解码或 SVG 有误）。**切勿私自删除图片或伪造替代图**——将 `field`（DOCX 媒体部件）和 `message`（源文件线索）明确汇报给作者核查。 |
| `word_toc_update` | `"pending"` 表示目录仍需桌面 Word 刷新（`word-update`）；`"not-applicable"` 表示文档不含目录。 |
| `word_navigation` | 默认 `"not-run"`；由 `@hook.post_publish` 声明的导航检查可记录 `"passed"`、`"failed"` 或 `"not-applicable"`。 |
| `hooks` 与 `post_publish` | 确认预期 Hook 已按顺序执行，检查各自 `report` 统计与派生产物 `outputs`。 |
| `stage_timings_seconds` | 五个连续阶段耗时（`INIT`、`LOAD`、`PARSE`、`RENDER`、`PUBLISH`），其和与 `elapsed_seconds` 一致。 |

### 4. 原稿编辑安全红线

- **尊重作者内容**：严禁编造事实、数据、参考文献或结论；保留工作树中与当前任务无关的未提交修改。
- **保持纯文本优雅**：常规排版优先使用标准 Markdown 与共享 `docx.styles`，将样式调整集中在 `manuscript/defaults.yml`，避免滥用原始 OpenXML。
- **遵守 `.compose` 语法**：`[标题](chapters/foo.md){.compose}` 必须独立成段且前后留空行，位于文档顶层或布局 Div 内（禁止放在行内或列表项中）；图片和附件路径相对于声明它的章节文件。
- **正确区分参数命名空间**：
  - 共享文档内容（`title`、`author`、`lang`）→ 顶层 frontmatter。
  - 扩展专用配置 → `params.<类别>.<名称>.<键>`（不要发明顶层控制键）。
  - 子树继承配置 → `provide.<命名空间>.<键>`。
  - 构建队列与输出控制 → 仅在入口的 `build` 中生效（子章节组合时忽略自身 `build`）。
- **视 `output-dir` 为可丢弃目录**：`typeast clean` 会清空 `output-dir` 下的**全部内容**。切勿将不可再生文件放进该目录，清理前务必先跑 `typeast clean --dry-run`。除非用户要求，不提交生成的 `.docx`、`.pdf` 或 `.build.json`。
- **尊重跨平台边界**：核心 DOCX 渲染无需桌面 Word。如果在 Linux/macOS 或未安装 Word 的环境中检测到 `inspect pipeline --json` 包含 `requires_word` 步骤，应改用无 Word 的 `--profile`（如 `draft`）或传入 `--skip-hook <name>`，并在交接说明中明确列出跳过的步骤。

### 5. 插件与预设开发自查清单

修改或新建 `src/` 下的插件时，逐项核对：

- 从 `typeast` 导入 `renderer`、`hook` 和 [`toolkit`](../reference/python-api#toolkit)。对照[装饰器参考](../reference/python-api#decorators)，按需选择匹配节点的规则或进入队列的 Hook。

- **加载本地插件**。在 `[[tool.typeast.plugins]]` 中声明插件，包内使用相对导入，例如 `from .renderer import add_label`，通过 `Plugin.install(engine)` 注册回调。
- **统一元数据接口**：普通字段用 `ctx.meta.get(...)`，扩展专用参数用 `ctx.meta.param(...)`，共享继承值用 `ctx.meta.inject(..., default=...)`。命令行选项通过装饰器 `cli={"--flag": CliOption(...)}` 声明，同时对来自 YAML/Python 的参数执行同样的业务校验。
- 在 `post-parse` 与 `pre-render` 中使用 `ctx.select(...)` 查询节点，原地修改 `ctx.ast` 并返回 `None`。通过 `toolkit.resource_path(__file__, ...)` 或 `toolkit.resource_path(ctx.path, ...)` 定位资源，用 `toolkit.image_target(path)` 编码生成的 `Image` 目标。只读 Hook 应原样保留 `ctx.data`。
- **打包与双语帮助**：在 `[tool.setuptools.package-data]` 中包含 `presets/**/*.yml`、`docs/*.md` 与 `assets/*`；使用 `docs="pkg::docs/topic.md"` 并同目录提供 `topic.zh-CN.md`。
- **隔离测试与 wheel 验收**：在 `tests/` 中使用 `TemporaryDirectory()` 与虚构语料编写 `unittest`（禁止引用真实作者原稿）。分发前执行 `uv build --wheel`，在独立环境中安装 wheel 并验证 `typeast inspect <kind> <name> --json` 与 `include: <pkg>::presets/...`。

### 6. 工作区之外查阅在线文档

当需要帮助用户初始化新工作区、或在无本地 Typeast 环境时查阅文档，可直接获取：

- **精简 Markdown 索引**：`https://chrisis58.github.io/typeast/zh-CN/llms.txt`（英文：`https://chrisis58.github.io/typeast/llms.txt`）
- **单文件完整文档**：`https://chrisis58.github.io/typeast/zh-CN/llms-full.txt`（英文：`https://chrisis58.github.io/typeast/llms-full.txt`）

`llms.txt` 中的每条链接均直接指向清洗后的纯 Markdown（`.md`）文档。
