# 构建报告与诊断码

读取 JSON 前，先确认数据格式，再检查对应的 `schema_version`。各格式按[格式版本与兼容策略](../contributing/design-principles#schema-versioning)独立计数。若有 `typeast_version` 字段，它记录生成数据的 Typeast 版本。

1. **构建报告使用格式版本 3**。`typeast publish` 在成品 DOCX 旁写出 `.build.json`。
2. **CLI JSON 使用格式版本 3**，描述一次命令的结果。`init`、`parse`、`render`、`publish` 和 `inspect` 均支持 `--json`。
3. **[解析快照](./python-api#restore-parse)使用格式版本 5**。版本号位于 `typeast.schema_version`。恢复渲染时需要同时保留 `pandoc` 和 `typeast`。

[`parse -o`](./cli#parse-output) 写出标准 Pandoc JSON。文件中的 `pandoc-api-version` 描述 Pandoc AST 格式，不含 Typeast 格式版本。

## 构建报告（`.build.json`）

只有 `publish` 会写出配套 `.build.json`（目标被占用而改用编号文件名时，报告也会使用对应编号名）。

::: warning 分享前请检查
构建报告可能包含本地文件系统路径，请勿直接对外分发或提交到公开仓库。也请勿向 `ctx.report` 或 `ctx.section.export` 写入敏感数据。
:::

### 记录单次调用的统计数据 {#report-values}

`ctx.report` 各层对象的键都使用字符串。值可以是 UTF-8 文本、有限数值、布尔值、`None`、数组或嵌套对象，元组会写成数组。路径需显式转换，例如 `ctx.report["source"] = ctx.path.name`。记录计数时也要使用字符串键，避免数字键 `1` 和字符串键 `"1"` 在 JSON 中重名。

`publish` 在替换 DOCX 和报告前检查汇总的数据。出现 `validation_error` 时，可从诊断中读取所属阶段、扩展、来源和具体字段，例如 `report.rows[0].size`。Renderer 还会通过 `origin` 提供匹配节点。渲染中间稿和检查 AST 时无需生成可发布的报告。

`post-publish` Hook 在 DOCX 和初始报告落盘后执行。Typeast 分别校验[返回值](../extending/word-and-postprocess#post-publish-result)和本次调用的 `ctx.report`。统计无效时，该次调用失败，`report` 置为 `{}`。有效的 `message` 和 `outputs` 仍保留在最终报告中，`publish --json` 也会列出这些产物。如果 Hook 抛出异常或返回值无效，CLI 会先列出相应诊断，再列出统计错误。

### 主要顶层字段

报告先列构建摘要，再列产物信息、发布结果和诊断，最后列执行明细。初始快照和最终快照采用相同的排列顺序。脚本应按字段名读取。

#### 构建摘要

- `status` 在发布后队列执行期间为 `running`，结束时为 `completed` 或 `failed`。队列为空时，首次写出的就是最终报告。
- `schema_version` 表示报告格式版本。`typeast_version` 记录已安装的 Typeast 版本，包含本地构建后缀。无法读取安装包元数据时为 `"unknown"`。
- `source` 是入口相对于原稿根目录的路径，`output` 是实际写出的 DOCX 路径。
- `build_profile` 记录实际生效的 profile，未选择时为 `null`。
- `elapsed_seconds` 从选择输入计时，直到最后一个实际执行的动作结束，包含 PDF 导出。CLI 发布摘要使用同一数值。`generated_utc` 记录当前报告的生成时间。
- `bytes` 和 `output_read_only` 分别记录文件大小和只读设置。
- `stage_timings_seconds` 记录工作区连续执行的五个阶段。Rich 展示的已结束阶段耗时与这里一致。除舍入误差外，各阶段耗时之和等于 `elapsed_seconds`。

#### 产物与发布结果

- 报告始终记录 `input.provider` 和 `input.identity`。默认的 [`filesystem`](../builtins/filesystem) 直接读取宿主文件，`identity` 为 `null`。使用 `--input git::HEAD` 时，`identity` 为完整提交哈希。
- 使用 `--keep-intermediate` 时，`intermediate_output` 给出保留的中间稿路径。
- `output_sha256` 是成品 DOCX 的 SHA-256 摘要，`pandoc` 记录本次使用的 Pandoc 版本。
- `warnings` 按发生顺序收集 [`ctx.warn()`](../extending/lifecycle-and-hooks#callback-warnings) 和 Writer 等发出的结构化警告。`completed` 报告也可能包含 [`invalid_image`](./docx-options#picture-warnings)，其 `field` 标明 DOCX 媒体部件，`message` 在来源可识别时给出来源。`ignored_raster_settings` 的 `path` 指向 SVG。最终报告也记录发布后动作发出的警告，包括发生失败的动作。没有警告时省略此字段。

#### 执行明细

- `timings_seconds` 按操作名称汇总耗时。例如多次调用 `export-pdf` 的耗时累加到 `Post-publish: export-pdf`，每次调用的明细见 `hooks`。嵌套操作的计时有重叠，直接求和会重复计算。
- `style_sets` 列出实际激活的样式集。`pre-render` 或 Transform 可能改变规则的匹配结果。
- `parsers` — 按启动顺序记录解析器调用（`source`、`status`、`elapsed_seconds`、`report`）；联合读取记为一次 `composable-markdown`，叶模板出现次数记在 `report.sources`。
- `hooks` 按阶段列出实际运行的 Hook，保留重复调用和执行顺序。见[读取 Hook 记录](#hook-records)。
- `renderer.definitions` 按完整标识存放本次执行用到的 Renderer 定义，每个定义只出现一次。
- `renderer.transform` 和 `renderer.write` 分别按实际执行顺序记录每次调用。
- `renderer.layout` 按匹配的作用域汇总 Layout 在各物理 Word 节上的调用。

在 `hooks.pre-publish` 数组中，[Git 审阅](../builtins/git-review)的 `git-review.report` 用 `target_profile` 和 `base_profile` 记录两边实际采用的 profile。`null` 表示使用基础配置。基准缺少目标所选的 profile 时，报告会额外记录 `profile_fallback: missing-in-base`。

### 如何阅读阶段耗时

| 阶段 | 计时范围 |
| --- | --- |
| `INIT` | 选择输入、初始化工作区并检查 Pandoc |
| `LOAD` | 加载入口，解析生效的 profile、覆盖参数和队列 |
| `PARSE` | 执行 `pre-parse`、解析文档、扫描 AST、执行 `post-parse` 并校验来源参数 |
| `RENDER` | 执行 `pre-render`、Transform 和延迟回调，经 Pandoc 转换后执行 Write、Layout 和 `post-render` |
| `PUBLISH` | 按需保留中间文件、执行 `pre-publish`、写入成品并执行 `post-publish` |

例如，`pre-render` 中的 SVG 栅格化耗时计入 `Render document`，也包含在所属的 `RENDER` 阶段内。各项 `Post-render: <名称>` 同样属于 `RENDER`。只看解析器回调的耗时，查阅 `parsers`。要把解析前后的 Hook 和来源参数校验一并计入，查阅 `Parse document`。

状态为 `running` 时，`PUBLISH` 只统计到首次报告快照。最终快照包含已完成或失败的发布后操作，计时截止到序列化该快照之前。Git 差异对比等嵌套渲染的耗时归入调用它的 Hook 所在阶段，外层阶段连续计时。

### 如何判断发布结果

打开报告前，先核对[本次返回的 `outputs`](#build-outputs)。目录中可能仍有上次发布的文件。

- 目标 DOCX 被占用时，Typeast 会同时检查每个编号对应的 DOCX 和 `.build.json`。任一路径已有文件、目录或失效的符号链接，就跳过该编号。若其他进程抢先创建了报告，Typeast 会先移除自己写入的 DOCX，再尝试下一编号。CLI 和初始报告只为成功保存的那一对文件各记录一次 `output_renamed`。
- 在 Windows 上，若替换先前发布的只读 DOCX 失败，且无法恢复原文件的只读属性，发布会停止。替换错误和 `output_rollback_failed` 都指向该 DOCX。请检查文件权限后再试。
- 首次写报告失败时，Typeast 会尝试恢复原 DOCX 或删除刚写入的新文件。若回滚也失败，发布立即停止。`diagnostics` 先列出报告错误，随后是指向受影响 DOCX 的 `output_rollback_failed`。若输入清理也出错，其诊断排在后面。即使旧报告仍标为 `completed`，文档也可能已经改变，重试前请核对两份文件。
- 每个 `post-publish` Hook 通过 `ctx.build_report` 读取同一份初始快照。若某次调用失败，队列停止，DOCX 保留。最终快照在 `hooks.post-publish` 的该次记录中保存诊断、用时和已收集的有效统计。
- 如果最终报告写入失败，进程退出后初始报告仍可能显示 `running`。请在 `diagnostics` 中查找 `stage` 为 `publish` 且 `path` 指向报告的诊断。写入失败时诊断码为 `io_error`，报告数据无法编码为 UTF-8 JSON 时为 `validation_error`。若 Hook 也失败，Hook 原始诊断和关联错误排在报告错误之前。重试发布动作前先核对已生成的文件。

### 读取 Hook 记录 {#hook-records}

`hooks` 只列出已开始执行的阶段。每个阶段是按执行顺序排列的数组，数组元素只有一个键，即 Hook 名称。按顺序遍历数组即可保留同名的多次调用。若阶段缺失，可用 `data["hooks"].get("post-publish", [])` 读取。

- 每次调用分别记录 `status`、`elapsed_seconds` 和插件填写的 `report`。先看调用状态，再解释插件提供的统计。
- `post-publish` 返回有效的 `PostPublishResult` 时，`message` 和 `outputs` 与 `report` 同级。返回 `None` 或返回值无效时省略这两项。调用失败时查看同一条记录的 `error` 和 `diagnostic`。初始快照尚未包含该队列。
- 在 `hooks.pre-publish` 中查找 `word-update` 或自定义分页 Hook。`report.status` 表示刷新结果，`indices` 为目录域数量。`pages`、`pass_history` 和 `timings_seconds` 分别记录页数、分页轮次和各操作用时。没有运行相应 Hook 时，无法从报告确认目录已刷新。
- 连续的直接 Word 操作共享会话时，首条调用的 `word_session` 记录一次会话统计，`word_actions` 是本组的调用数。各次调用的 `report` 和耗时独立保留。
- [导航检查](../extending/word-and-postprocess#navigation-checks)由项目的发布后 Hook 自行报告。检查链接时，读取对应调用的 `report`。目录刷新结果不代表链接已通过验收。

使用 [SVG 栅格化](../builtins/svg-rasterize)时，在 `hooks.pre-render` 中查看 `svg-rasterize.report.images`。每条记录包含图片来源、实际 PNG 像素尺寸、尺寸依据以及被忽略的设置。

### 报告片段示例

```json
{
  "status": "completed",
  "schema_version": 3,
  "typeast_version": "0.2.0a14.dev0",
  "source": "intro.md",
  "output": "/project/output/intro.docx",
  "build_profile": null,
  "elapsed_seconds": 13.4,
  "generated_utc": "2026-01-15T09:30:00+00:00",
  "bytes": 18432,
  "output_read_only": false,
  "stage_timings_seconds": {
    "INIT": 0.1,
    "LOAD": 0.05,
    "PARSE": 0.5,
    "RENDER": 1.5,
    "PUBLISH": 11.25
  },
  "input": {"provider": "filesystem", "identity": null},
  "timings_seconds": {
    "Parse document": 0.5,
    "Render document": 1.5,
    "Pre-publish: word-update": 6.0,
    "Post-publish: export-pdf": 5.0
  },
  "style_sets": [],
  "parsers": [
    {"composable-markdown": {"source": "intro.md", "elapsed_seconds": 0.02, "status": "completed", "report": {}}}
  ],
  "hooks": {
    "pre-publish": [
      {"word-update": {
        "status": "completed",
        "elapsed_seconds": 6.0,
        "report": {"status": "passed", "indices": 1, "pages": 12, "passes": 2}
      }}
    ],
    "post-publish": [
      {"export-pdf": {
        "status": "completed",
        "elapsed_seconds": 5.0,
        "message": "Exported PDF with Word",
        "outputs": ["/project/output/intro.pdf"],
        "report": {"timings_seconds": {"export_pdf": 0.8}}
      }}
    ]
  },
  "renderer": {
    "definitions": {
      "transform::running-title": {
        "stage": "transform", "name": "running-title", "plugin": "typeast.builtins",
        "selector": ":root", "key": "page.title", "when": "leave"
      },
      "write::note-body": {
        "stage": "write", "name": "note-body", "plugin": "notes::Plugin",
        "selector": "Div.reading-note > Para", "key": "notes::Plugin:note-body"
      },
      "layout::reading-header": {
        "stage": "layout", "name": "reading-header", "plugin": "notes::Plugin",
        "selector": "Div.reading-page", "key": "notes::Plugin:reading-header"
      }
    },
    "transform": [
      {"identifier": "transform::running-title", "node": "Document", "index": 0,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000221}
    ],
    "write": [
      {"identifier": "write::note-body", "node": "Para", "index": 4,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000012},
      {"identifier": "write::note-body", "node": "Para", "index": 7,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000008}
    ],
    "layout": [
      {"layout::reading-header": {"source": "intro.md", "sections": [0], "elapsed_seconds": 0.000523, "section_ids": {"0": 1}}}
    ]
  }
}
```

### 查看 Renderer 执行记录

在 `renderer.definitions` 中按完整标识查找 `stage`、短名 `name`、来源 `plugin`、选择器 `selector` 和操作键 `key`。Transform 定义还包含 `when`。同名的 `transform::note` 和 `write::note` 是两个独立定义。要查所有可用的规则，查看 [Renderer 目录](./cli#renderer-identifiers)。

Transform 和 Write 按阶段保留每次调用，用 `identifier` 引用定义。节点没有 ID 时省略 `id`，统计为空时省略 `report`。读取可选值时可用 `call.get("id", "")` 和 `call.get("report", {})`。非空统计中的 `0`、`false` 和 `null` 会原样保留。Layout 使用作用域记录的键引用定义。

Transform 请求分节时，对应的 `renderer.transform[]` 记录中会包含 `section_mark`，其中有 `exclusive` 和 `page_break`。要确认节点替换和延迟操作后还保留了哪些标记，查看 [`inspect pipeline --final --json`](./cli#inspect-final) 的 `sections`。构建报告中 `renderer.layout` 记录每条 Layout 实际处理的物理节。

报告始终包含这三个数组，没有执行的阶段对应空数组。Transform 的 `when` 为 `enter` 或 `leave`。Transform 的 `index` 来自 `pre-render` 后的树，Write 的序号来自最终 AST。两个序号相同也可能是不同对象。用 [`--final --explain`](./cli#inspect-final) 在一次查询中追踪对象。引擎不会自动记录 `ctx.local` 的内容。`elapsed_seconds` 记录回调本身的耗时。登记[延迟操作](../extending/lifecycle-and-hooks#deferred-rendering)时，`deferred` 单独记录数量、状态和耗时。

```python
renderer = data["renderer"]
definitions = renderer["definitions"]
for stage in ("transform", "write"):
    for call in renderer[stage]:
        identifier = call["identifier"]
        print(stage, identifier, definitions[identifier]["selector"], call["source"], call["index"])
for scope in renderer["layout"]:
    for identifier, call in scope.items():
        print("layout", identifier, definitions[identifier]["selector"], call["source"], call["sections"])
```

### 读取 `renderer.layout` 记录

- `sections` 按调用顺序列出从 0 开始的物理 Word 节序号（首项对应 `ctx.is_first`）。
- `section_ids` 将十进制物理节序号字符串映射到不同的逻辑 `section_id`（无归属时为 `null`）。可用 `record.get("section_ids", {}).get(str(index), index)` 换算。
- `report` 按物理节序号字符串存放非空的逐节 `ctx.report`。没有逐节统计时省略该字段。
- 未执行的布局不会写入报告。失败时，`engine.trace.layouts` 保留 `status: "failed"`、`failed_section`、`error` 和已收集的报告。

### 读取发布后产物和失败诊断

即使 `status` 为 `failed`，也要读取 `outputs`。例如，Hook 已保存 PDF 并返回了路径，但 `ctx.report` 中的计数无效，这时同一条记录会同时包含 PDF 路径和诊断。

```python
for step in data["hooks"].get("post-publish", []):
    for name, call in step.items():
        if call["status"] == "failed":
            print(name, call["diagnostic"]["message"])
        for output in call.get("outputs", []):
            print(name, output)
```

---

## 结构化诊断（`--json`）

CLI 在写出前检查完整响应。扩展选项的候选值和样式中的数值必须有限。数据无效时，命令返回带有字段位置的失败响应，退出码为 `1`。JSON 中不会出现 `NaN` 或 `Infinity` 数值。

加上 `--json` 后，在退出码为 `0`、`1` 或 `2` 时，CLI 都会向 stdout 写出一个 UTF-8 JSON 对象。插件的普通 `print()` 和构建进度写入 stderr。`diagnostics` 先列出主错误，再列出关联错误。`warnings` 记录可以继续执行的问题，即使 `ok` 为 `true` 也值得检查。

`parse --json` 成功时包含 `source` 和 `profile`。[`parse -o`](./cli#parse-output) 写出 AST 后，`output` 会记录新文件的绝对路径，随后清理输入失败也会保留。若路径上只有先前的文件，本次结果不含 `output`。该文件使用 Pandoc 自身的 JSON 格式。CLI 的 schema 版本只适用于标准输出。解析不会生成 `.build.json` 构建报告。如果回调发出警告，`parse` 会在结果中附上 `warnings`，后续检查失败时也会保留。

[退出码](./cli)为 `1` 或 `2` 时，`ok` 都是 `false`。参数解析失败时，`command` 标明已识别的命令，如 `inspect pipeline`。脚本应遍历 `diagnostics`，根据每一项的 `code` 处理。`message` 的措辞可能随 Python 版本变化。下例中，`parse` 发现 Hook 登记在错误的阶段。

```json
{
  "schema_version": 3,
  "command": "parse",
  "ok": false,
  "diagnostics": [
    {
      "code": "wrong_hook_stage",
      "message": "...",
      "path": "manuscript/main.md",
      "input": {"provider": "filesystem", "identity": null},
      "field": "build.post-parse",
      "hint": "..."
    }
  ]
}
```

`path` 指向文件或包资源，`field` 单独标识配置项。例如，入口中某个 profile 写错了构建选项时，`path` 为 `manuscript/main.md`，`field` 为 `profiles.preview.build.typo`。YAML 语法错误指向实际读取的 `defaults.yml`、嵌套文件或 `包名::路径`。引用无效时，查看声明引用的文件及其 `include` 或 `include[1]` 等字段。合并后才能判断的值使用当前源文件作为诊断位置。

插件故障的 `stage` 为 `"plugin"`，`extension` 标明工厂。导入模块或查找工厂失败时，`plugin_load_error` 指向 `plugins[i].factory`。调用工厂或 `install()` 失败时，`plugin_init_error` 指向 `plugins[i]`。Python 语法错误的 `path` 指向出错的源码文件，解释器提供位置时还会返回 `line` 与 `column`。动态加载 `--help` 时也会显示原因。Python 调用者可从 `error.__cause__` 获取原始异常。插件主动抛出的 `DiagnosticError` 保留自身的错误码和位置。

[管线检查](./cli#inspection-diagnostics)将预览冲突和实际执行的回调发出的警告放在 `warnings[]` 中，阻断错误放在 `diagnostics[]` 中。通过 `coverage.executed` 和 `coverage.planned` 区分已完成和仅计划的步骤。快速预览在 `pre-render` 前结束。需要检查该队列、Transform 和延迟回调发出的警告时加上 `--final`。Write 和 Layout 回调只在实际构建时执行。关闭输入提供器失败时，`coverage.executed` 和 `warnings` 保留已完成的工作及其警告，`coverage.planned` 为空。

节点问题可查看 `warnings[].match` 或 `diagnostics[].match`。其中 `ast_stage` 标明预览（`post-parse`）、Transform 匹配（`pre-render`）或最终 Write 和 Layout 匹配（`final`）。用 `index`、`node`、`id`、`classes` 和 `ancestors` 定位节点。遇到 `rule_conflict` 时，按 `match.key` 在 `candidates` 中查找相应分组，Transform 还要核对 `match.when`。最高优先级并列的候选标为 `reason: "equal_priority"`，该组没有胜出者。Python 的 `DiagnosticError.match` 提供相同信息。

### 本次构建写出了哪些文件 {#build-outputs}

`typeast render manuscript/main.md --json` 和 `typeast publish manuscript/main.md --json` 在构建开始后提供以下三个字段。参数错误发生在构建前，退出码为 `2`。

| 字段 | 读取方法 |
| --- | --- |
| `stage` | 本次进入的最后一个工作区阶段，取值为 `INIT`、`LOAD`、`PARSE`、`RENDER` 或 `PUBLISH`。单条诊断中的 `stage` 可以更具体，例如 `post-publish`。 |
| `outputs` | 按顺序记录本次产物，每项包含 `name` 和 `path`。`Intermediate`、`DOCX`、`Report` 分别标识保留的中间稿、实际写入的 DOCX 和配套报告。报告之后是 Hook 通过 `PostPublishResult.outputs` 声明的文件，以扩展名或 Hook 名标识。 |
| `warnings` | 截至停止时收集到的结构化警告。无警告时为空列表，`--quiet` 保留此项。 |

一次成功的 `render` 可能返回以下结果。

```json
{
  "schema_version": 3,
  "command": "render",
  "ok": true,
  "diagnostics": [],
  "stage": "RENDER",
  "outputs": [{"name": "DOCX", "path": "/work/output/preview.docx"}],
  "warnings": []
}
```

退出码为 `1` 时，先看 `outputs` 再打开文件。写入前失败时列表为空，即使目录中留有上次标记为 `completed` 的报告。若已保留中间稿，后续失败时列表仍会包含它。首次写报告失败时，`outputs` 不会列出这对文件，也不会发出改名警告。请查看 `diagnostics` 确认回滚是否出错。若 `post-publish` 失败，列表保留已发布的 DOCX、配套报告、此前的产物，以及本次调用在统计校验失败前登记的产物。请核对报告的 `status` 和 `hooks.post-publish` 记录。遇到文件占用时，以本次返回的带编号路径为准。

请读完 `diagnostics` 数组。若输出写入或报告编码失败，同时输入提供器清理失败，原始错误及其关联诊断排在前面。清理诊断的 `stage` 为 `input`，`extension` 标明提供器。可根据各条诊断的 `input` 区分不同版本。结果顶层的 `stage` 仍是构建实际到达的最后阶段。

### 定位规则或延迟回调 {#rule-origin}

Transform、Write 或 Layout 回调发出警告或失败时，引擎自动在诊断中补充 `origin`。[延迟回调](../extending/lifecycle-and-hooks#rule-origin)中的诊断把 `stage` 标为 `"defer"`，`extension` 是登记回调的 Transform 完整标识，例如 `transform::collect`，`origin.stage` 为 `"transform"`。顶层 `path` 默认取匹配节点的来源路径。插件在 `ctx.warn()` 或 `DiagnosticError` 中显式传入的路径优先，并沿用输入版本的路径映射，因此可以指向另一份文件中的数据。

`origin` 记录进入规则时的 `identifier`、`stage`、`name`、`plugin`、`selector`、`node`、`index` 和 `id`。Transform 的序号来自 `pre-render` 之后的遍历，Write 与 Layout 的序号来自最终 AST。序号可以区分同一轮遍历中多次插入的节点。该对象不含正文、自定义属性或插件状态。Python 中的 `DiagnosticError.origin` 是字典或 `None`。

若多次匹配都登记了回调，直到队列执行完才发现最终 AST 有误，引擎仅报告 `stage="defer"`，不指定 `extension` 或 `origin`。若只有一次匹配登记了回调，则可以定位到该次匹配。规划阶段的错误使用上文的 `match`。

### DOCX Writer 诊断 {#writer-events}

Pandoc 转换失败时，`DiagnosticError` 提供 `code: pandoc_conversion_failed` 和 `stage: writer`。有结构化事件时，`pandoc_event` 保留 Pandoc 的事件名，例如 `CouldNotConvertTeXMath`、`CouldNotFetchResource` 或 `CiteprocWarning`。能根据最终 AST 确定唯一来源时，`path` 指向对应章节，`field` 标识 `Math`、`Image` 或 `Cite`。同一公式出现在多个文件时回退到入口。若进程在写日志前退出，诊断保留标准错误。Writer 在写出成品前失败时不会生成新的构建报告。

一次 Pandoc 转换可能发现多处问题。CLI 先输出主错误，再依次输出 `error.related` 中的诊断，`--quiet` 下也会全部显示。在 Python 中遍历 `(error, *error.related)`，逐条读取各自的 `path`、`field` 和 `pandoc_event`。

嵌套渲染的结构化警告也会进入外层报告的 `warnings` 和进度事件。`input.identity` 是产生警告的输入版本，`input.role` 由调用方指定。例如，审阅基线的警告标为 `baseline`，即使目标也来自另一个 Git 提交。

### 定位出错的输入版本 {#input-diagnostics}

工作区确定输入后，结合结构化诊断的 `input` 和 `path` 定位文件。原地读取时保留宿主路径。只有内容目录发生重定位时，目录内的文件才改用以 `/` 分隔的相对路径。位于目录外的文件保留原路径。参数解析等早于输入选择的错误可能没有 `input`。

| 字段 | 含义 |
| --- | --- |
| `input.provider` | 已注册的提供器名称，例如 `filesystem` 或 `git` |
| `input.identity` | 提供器确认的版本标识，例如完整的 Git 提交哈希。实时输入为 `null` |
| `input.selector` | 打开失败时记录请求值。实时输入带选择值时，也记录该值 |
| `input.role` | 调用嵌套渲染的 Hook 可选填的输入用途 |

假设[审阅基线](../builtins/git-review)中的某一章写了 `classes: chapter`。解析器要求该字段使用列表形式，例如 `classes: [chapter]`。这条 `publish` 诊断中的 `input.identity` 指向包含该错误的提交。

```json
{
  "code": "invalid_classes",
  "field": "classes",
  "path": "manuscript/body.md",
  "stage": "parser",
  "extension": "composable-markdown",
  "input": {
    "provider": "git",
    "identity": "0123456789abcdef0123456789abcdef01234567",
    "role": "baseline"
  }
}
```

上述映射适用于 `parse`、`inspect pipeline`、`render` 和 `publish` 的 `diagnostics[]` 和 `warnings[]`、构建报告中的 `warnings[]`，以及 `hooks.post-publish` 中每次失败调用的 `diagnostic`。报告顶层的 `input` 描述构建目标。Python 中读取 [`DiagnosticError.input`](./python-api#input-errors)。

### 常见诊断码速查 {#diagnostic-codes}

#### 错误与预览冲突

规划器在 `post-parse` 预览时可将 `rule_conflict` 和 `layout_conflict` 作为警告报告。实际选择规则时遇到这两类冲突都会中止执行。请按诊断所在的数组判断严重程度。

| 错误码 | 排查方向 |
| --- | --- |
| `invalid_arguments` | 退出码 `2`。根据 `message` 和 `hint` 核对必填参数、选项拼写、候选值与互斥选项 |
| `output_rollback_failed` | 核对 `path` 指向的 DOCX 及其权限。若前一条诊断指向报告，两份文件可能已不匹配。解除文件占用后再发布。 |
| `output_exists`、`scaffold_error` | `parse -o` 需改用未占用的 JSON 路径，`render` 需改用未占用的 DOCX 路径。`init` 需检查已有的工作区配置、模板文件和写入权限。 |
| `invalid_output` | `inspect pipeline`、`render` 和 `publish` 的 `-o` 目标须使用 `.docx` 后缀。 |
| `pandoc_unavailable` | 检查 `pypandoc-binary` 安装和 `PYPANDOC_PANDOC` 设置 |
| `pandoc_conversion_failed` | 查看 [Writer 事件](#writer-events)、来源和错误信息。|
| `resource_changed` | 资源内容与解析或保存时首次记录的指纹不同。需要复现原稿时恢复旧文件。|
| `resource_missing`、`resource_unreadable` | 无法计算资源指纹。检查文件是否存在及其读取权限。|
| `workspace_not_found`、`invalid_workspace`、`invalid_toml` | `pyproject.toml` 路径、TOML 语法、`[tool.typeast]` 结构与字段类型 |
| `template_io`、`invalid_template` | 检查文件访问权限、frontmatter、YAML 语法和 `include` 路径。YAML 循环引用会报 `invalid_template`。 |
| `invalid_source`、`invalid_source_result` | 核对 `typeast.context.source`，避免再次覆盖已加载的来源。`pre-parse` 必须返回 `Template`。 |
| `invalid_parser` | 解析器名称须为非空字符串 |
| `invalid_params`、`invalid_classes` | 检查 `params.<类别>.<名称>` 映射、参数代码块、Div 属性和 `classes` 列表 |
| `invalid_build_option`、`invalid_docx_option` | 根据 `field` 核对工作区输出设置、未识别的 DOCX 字段或取值 |
| `unknown_option`、`invalid_option` | `init` 选项或扩展声明的 CLI 选项、类型与可选值 |
| `unknown_input`、`invalid_input`、`missing_source` | 输入提供器名称、选择值与入口文件路径 |
| `unknown_parser`、`unknown_transform`、`unknown_write`、`unknown_layout`、`unknown_hook` | 核对当前工作区的扩展清单和参数命名空间 |
| `wrong_hook_stage`、`inactive_hook` | 核对 Hook 队列、profile 和 `--skip-hook` |
| `missing_parser` | 选择解析器或在管线中设置 `default_parser` |
| `duplicate_rule` | 同一阶段有两条规则占用相同的参数路径。为其中一条改名，互斥操作用相同的 `key`。 |
| `ambiguous_rule`、`unknown_rule` | 从 `typeast inspect renderer --json` 中选择完整的 `类型::名称` |
| `invalid_selector`、`rule_conflict` | 检查选择器语法、操作键与优先级 |
| `unknown_profile`、`invalid_profile`、`unknown_build_option`、`invalid_queue`、`invalid_override` | Profile 名称（禁止嵌套 `build.profile`）、`build` 键名与列表类型、`--set` 路径/YAML 值或 API `overrides` |
| `frozen_entry_config` | 回调或调用方在 LOAD 后改写了入口保留设置。查看 `field`，在解析前设置该选项。 |
| `template_cycle` | 排查 `.compose` 环路或解析器递归调用 |
| `invalid_parsed_document`、`invalid_parsed_options`、`input_mismatch` | 使用完整的[解析快照](./python-api#restore-parse)，在解析时设置选项，恢复时确保输入标识一致。 |
| `duplicate_reference`、`unknown_reference`、`reference_conflict` | 检查组合后的 ID 和空文本链接，将 `provide.numbered-references` 留给[编号引用 Hook](../builtins/numbered-references)。 |
| `plugin_load_error`、`plugin_init_error` | 本地插件 `path` 与相对导入、外部包安装状态、`module::callable` 工厂写法与 `options` |
| `documentation_error` | 包名、`docs` 资源路径及 UTF-8 编码 |
| `unknown_style_set` | 用 `typeast inspect styles` 核对已注册的样式集名称 |
| `validation_error`、`extension_failed`、`io_error` | 按 `stage`、`extension` 与 `path` 定位失败回调或文件 I/O 错误 |
| `invalid_post_publish_result` | 按 `field` 检查 Hook 的 `result`、`result.message`、`result.outputs` 或具体的 `result.outputs[1]`。整组返回值无效时不登记其中的路径，有效统计仍保留在 `report` 中。 |
| `invalid_ast`、`invalid_transform_result` | 根据 `field` 和 `stage` 定位格式错误的节点。 |
| `invalid_parser_result` | 按 `extension` 和 `path` 定位解析器与源文件。若 `field` 为 `pandoc-api-version`，检查版本数组和[解析器之间的版本兼容性](./python-api#parser-document)。 |
| `ambiguous_node` | 同一个内容节点出现在两个位置。检查诊断中的来源，保存或渲染前用 `copy.deepcopy` 为重复插入的内容创建独立副本。 |
| `unsupported_write_target`、`docx_mapping_invalid`、`invalid_write_result` | 核对目标类型、Word 对象范围和 Write 回调返回值 |
| `invalid_docx`、`read_only_violation` | [DOCX 包校验](../extending/word-and-postprocess#docx-integrity)（含脚注图片关系）或 `read_only=True` Hook 返回了改动后的字节 |
| `invalid_section_mark` | 检查 Transform 中的布尔值 `exclusive` 和 [`page_break` 取值](/zh-CN/builtins/section) |
| `section_overlap` | 每个节点只能标记一次。任一范围互斥时，移除嵌套的分节标记 |
| `partial_section` | 将 Layout 或局部 `docx` 配置移到完整节上，或在 Transform 中标记对应 Div |
| `duplicate_section_export` | 同一逻辑节内每个键只导出一次。各章标题不同时，分别标记每章 |
| `layout_conflict`、`invalid_layout_params`、`invalid_section_boundary`、`invalid_section_export` | 核对写入目标冲突、选项、文档级 Div 和节导出值 |
| `layout_failed`、`invalid_pagination` | 核对 Layout 回调及 Word 布局 Hook 返回的分页函数。 |
| `word_unavailable`、`word_automation_failed` | 检查 Windows 桌面 Word、`typeast[word]` 和 `field` 指向的自动化操作。 |
| `word_layout_unstable`、`word_verification_failed` | 检查分页是否稳定，以及保存后重新打开文档时域结果是否保留。 |

#### 非阻断警告

下表列出常见的内置警告码。扩展可以通过 [`ctx.warn()`](../extending/lifecycle-and-hooks#callback-warnings) 提供自己的警告码。脚本按 `code` 判断，读者可查看 `message` 中的说明和 `hint` 中的处理建议。

| 警告码 | 排查方向 |
| --- | --- |
| `output_renamed` | `path` 是原计划写入的 DOCX，`actual_path` 是实际写出的带编号副本。请按 `outputs` 查找配套报告。 |
| `unused_override` | 显式指定的 Renderer 参数未命中。检查 `field` 对应的参数和最终 AST 上的规则匹配情况。 |
| `ignored_raster_settings` | 检查 `path` 指向的 [SVG 元数据](../builtins/svg-rasterize)。通过 `svg-rasterize.report.images` 核对实际像素尺寸。 |
| `invalid_image` | 原始图片字节已保留。根据 `field` 中的 DOCX 媒体部件和 `message` 中的来源定位，在 Word 或 PDF 中复核。详见[图片显示警告](./docx-options#picture-warnings)。 |
