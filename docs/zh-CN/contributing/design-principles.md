# 项目愿景与设计原则 {#design-principles}

维护 Typeast 或审查变更时，先找一份能说明需求的原稿。想清楚作者希望怎样写、哪一层应该负责，以及如何验证结果。[贡献指南](https://github.com/chrisis58/typeast/blob/main/CONTRIBUTING.zh-CN.md#设计自查)提供了对应的自查问题。

## 写作与协作

### 让作者和开发者专注于内容 {#content-first}

保留 Markdown 易读、易改的特点。出版方调整标题间距时，作者应当能保留各章原有的 `## 研究方法`。把排版改动放在[共享样式](../guide/styling-and-layout)或可复用的渲染规则中。

### 作者对内容负责 {#author-responsibility}

作者决定发布什么，并对准确性和最终审阅负责。Typeast 保留作者的材料，报告技术问题时提供足够的定位信息。例如，遇到无法解码的内嵌图片时，[保留图片字节并发出警告](../reference/docx-options#picture-warnings)。源文件无法读取或 DOCX 包关系损坏时，中止构建。

### 从设计之初考虑人和 Agent 的协作（Agent Native） {#agent-native}

Agent 应当能从 `AGENTS.md` 找到工作区约定，执行与改动范围相符的检查并解释失败原因。作者应当能在 Git 中检查差异，或[直接在 Word 中审阅](/zh-CN/builtins/git-review)，自行决定是否采纳。修改诊断或工作区模板时，验证这条[协作流程](../guide/working-with-agents)。

## 核心与插件的职责

### 优先复用社区惯例 {#reuse-conventions}

优先使用 Pandoc 已有的节点与属性、[YAML 预设](../guide/workspace-and-config#package-presets)和现有的[插件接入点](/zh-CN/extending/extension-points)。学校或期刊的专用规则留在插件中。在核心引入新抽象前，先举例说明哪些需求反复出现，现有接口在哪些地方难以表达。

### 公开 API 与依赖方向 {#public-api}

1. **按用途统一公开入口**。通过 `typeast` 导出通用契约、`renderer`、`hook` 和 `toolkit`。专用能力从 [`typeast.builtins` 或 `typeast.workspace`](../reference/python-api#public-imports) 导入。
2. **保持核心独立**。`typeast.engine` 负责管线执行、选择器调度、分节规划与 DOCX 写出。它不依赖根包 API、内置扩展或工作区。自定义解析器应能在空的 `RenderPipeline` 上运行，无需加载默认扩展。
3. **由调用方选择默认配置**。`RenderEngine` 装配标准扩展。核心执行收到的管线，尊重调用方选择的解析器和规则。内置扩展和其他扩展通过同一套公开接口注册。
4. **每个公开名称只推荐一条导入路径**。移动内部实现时保持插件的导入方式稳定。示例、离线帮助和工作区模板使用相同的路径。

### 插件自治 {#plugin-autonomy}

参数含义和业务约束由使用它们的插件定义。题注间距取值无效时，排版插件可以采用默认值、发出警告或报错。遇到缺失的文献时，引用插件也可以按项目要求处理。让使用参数的规则决定如何应对异常。

## 构建行为

### 宽容输入 {#open-markup}

同一份原稿可以保留供不同工具使用的类名和属性。即使当前没有规则匹配 `.editor-note`，也要在 Pandoc 节点上保留这个类名，供后续插件使用。构建保留字段和 AST 结构仍须遵守各自的契约。

### 严格执行契约 {#execution-contracts}

引擎负责规则顺序、节点映射和 DOCX 结构完整性。回调抛出异常、Transform 产生非法 AST 或互斥的[分节范围](/zh-CN/builtins/section)重叠时，中止构建。回调失败前可能已经修改了文档，继续执行可能把未完成的修改写入成品。

### 单一构建生命周期 {#single-build-lifecycle}

`parse`、`render` 和 `publish` 共用[同一条管线](../extending/architecture#five-stage-pipeline)。每次调用只执行一次共同经过的阶段，使用同一套校验逻辑，到达指定阶段或遇到错误时停止。让 `inspect pipeline` 独立运行，避免预览中尚未确定的冲突阻断构建。

### 由工作区选择构建输入 {#workspace-inputs}

工作区负责选择并准备输入。渲染引擎使用选定的文档与资源，无需了解它们来自哪种存储或版本管理系统。嵌套渲染共用宿主工作区的[输入提供器](../extending/metadata-and-cli#input-providers)，各次渲染独立管理文档、配置和执行状态。

### 快速反馈 {#fast-feedback}

修改章节后，作者应当能用 [`typeast parse`](../reference/cli#parse) 检查组合链接断裂、参数无效和解析错误，无需生成 DOCX。复用正常构建的检查逻辑，保持 PARSE 阶段的 Hook 轻量。

### 引擎定位执行位置，插件记录数据来源 {#diagnostic-sources}

引擎自动为诊断补充当前规则、命中节点和延迟回调的登记位置。插件跨文件收集数据时，保留每项数据的来源，以便[指出实际需要修改的章节](../extending/lifecycle-and-hooks#rule-origin)。登记回调的文件和产生错误数据的文件可能不同。

## 数据与资源的生命周期

### 显式传递跨阶段数据 {#phase-data}

在相同插件和资源可用的前提下，新进程应能从 PARSE 的结果继续渲染。将 RENDER 需要的数据存入可用 JSON 表示的 AST 节点、元数据或作用域参数中。插件实例字段、全局变量和闭包无法保证跨进程传递。`ctx.local` 和 `ctx.state` 只在同一次 RENDER 中有效。验证时，对比直接渲染与[恢复快照后渲染](../reference/python-api#restore-parse)的结果。

### 插件管理临时资源 {#temporary-resources}

插件负责将自己创建的文件保留到最后一次读取，并在使用完成后清理。图片需要在新进程中重新生成时，在 `post-parse` 中保留相对引用或生成参数。可以在 `pre-render` 中生成图片，并保留到 Writer 完成嵌入。

快照记录[资源引用与指纹](../extending/lifecycle-and-hooks#snapshot-dependencies)。Typeast 不缓存临时文件、不延长其生命周期，也不会自动改写失效的引用。恢复时找不到已有指纹的文件会发出 `resource_missing` 警告。如果必需文件仍然不可用，Writer 可能报告转换失败。

## 版本与兼容性

### 各种 JSON 格式独立计数 {#schema-versioning}

[CLI JSON 响应、构建报告和完整解析快照](../reference/build-report)各自维护 `schema_version`。只递增受影响的格式版本。已用过的版本号不再复用，首次正式发布时也不重新计数。

- 新增必需字段、删除或重命名字段、修改字段类型，或改变字段语义并影响数据解读或渲染结果时，**版本号加一**。
- 仅调整对象的键顺序，或在不改变契约的前提下修复序列化缺陷时，**保留版本号**。新增可选字段后，若旧数据仍能按原意读取，且受支持的读取端能接受新字段，也无需递增。

例如，插件没有声明依赖时，完整快照仍须包含 `typeast.dependencies`。空列表有效，省略这个字段则无法恢复快照。

| 发布阶段 | 兼容策略 |
| --- | --- |
| Alpha | 允许破坏性变更，无需保留旧格式的读取逻辑。遇到不支持的版本时给出明确诊断，并说明如何重新生成受影响的数据。 |
| Beta | 逐步冻结格式，优先采用向后兼容的改动，用已发布版本生成的数据验证兼容性。 |
| Stable | 明确并遵守各格式的兼容性承诺。发生破坏性变更时，说明影响范围和迁移步骤。 |

### 让完整快照可重新生成 {#snapshot-lifecycle}

[完整解析快照](../reference/python-api#restore-parse)是可再生成的构建中间产物，供另一个进程从 RENDER 阶段继续构建。Typeast 可能停止支持旧格式。将 Markdown 原稿、配置、插件和原始资源纳入版本管理，记录输入版本、构建参数、工具版本以及对 AST 所做的修改，以便重新生成快照。
