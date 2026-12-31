# 什么是 Typeast

**Typeast** 将纯文本 Markdown 文稿构建为可直接交付、可继续编辑的 Word 文档（`.docx`），并在发布时同步生成结构化构建报告（`.build.json`）。

## 为什么选择 Typeast？

多人反复修改长文档时，标题样式、编号引用和分节版式都需要保持一致。作者可以用纯文本维护这些设置，审阅者仍能直接在 Word 中修改文档。

| 手工维护 Word 的痛点 | Typeast 的解法 |
| --- | --- |
| 多人协作或跨章节格式走样 | 用纯文本 Markdown 专注写作；字体、行距、三线表、页眉与页码集中在共享 YAML 预设中统一管理。 |
| 调整章节顺序后需要更新引用 | 用 `.compose` 组合章节，启用 [`numbered-references`](/zh-CN/builtins/numbered-references) 更新图、表和公式的引用文字。Pandoc 在生成 DOCX 时处理文献引用。 |
| 二进制 `.docx` 难以配合 Git 与 AI | 在 Git 中追踪清晰的 Markdown 差异，让 AI Agent 通过 `--json` 诊断校验，作者可用 `git-review` 在 Word 内审阅改动。 |
| 机构或期刊模板难以自动化 | 在 Python 中扩展任意阶段——解析 CSV 生成表格、定制 AST 块与分节页眉，或接入桌面 Word 自动刷新目录并导出 PDF。 |

Typeast 尤其适合**学位论文与研究报告**、**技术规格书**、**期刊论文**以及**多人协作长文档**——任何最终必须交付可编辑 `.docx` 的严肃写作场景。

## 项目愿景与设计原则 {#design-principles}

### 让作者和开发者专注于内容

延续 Markdown 易读、易改的初衷。写下 `## 研究方法` 就表达了标题的内容与层级。可复用的规则和[共享样式](./styling-and-layout)统一决定它在 Word 中的外观。出版方调整标题间距时，改一处样式即可覆盖全部章节。

### 作者对内容负责

作者决定发布什么，并对准确性与最终审阅负责。Typeast 保留作者材料并清晰提示技术问题——例如对无法解码的内嵌图片保留原始字节并[发出警告](../reference/docx-options#picture-warnings)，对缺失源文件或损坏的包关系则中止构建。

### 优先复用社区惯例，减少新概念

领域规则放在基于 Pandoc AST 与标准 [YAML 预设](./workspace-and-config#package-presets)的插件中；只有现有接口难以清晰表达的高频需求，才在核心引入新抽象。

### 公开 API 与依赖方向 {#public-api}

1. **统一公开入口**。从 `typeast` 导入 `renderer` 和 `hook`，分别声明选择器规则和生命周期回调。上下文类型和通用辅助对象 [`toolkit`](../reference/python-api#toolkit) 也从根包导入。内置扩展和工作区分别有[专用入口](../reference/python-api#public-imports)。
2. **保持核心独立**。自定义解析器可以在空的 `RenderPipeline` 上运行，无需加载内置扩展或工作区。
3. **由调用方选择默认配置**。`RenderEngine` 负责装配默认扩展。核心管线只执行收到的配置，尊重调用方显式选择的解析器和规则。
4. **每个接口只推荐一条导入路径**。内部实现移动时，插件仍可沿用公开路径。示例、离线帮助和工作区模板使用同一种写法。

### 宽容输入

同一份原稿可以保留供多种工具使用的类名和属性。即使当前没有规则匹配 `.editor-note`，Typeast 也会在 Pandoc 节点上保留这个类名，方便后续插件使用。构建保留字段和 AST 结构仍须遵守各自的契约。

### 严格契约

引擎负责规则执行顺序、节点映射和 DOCX 结构完整性。回调抛出异常、Transform 产生非法 AST 或互斥的[分节范围](/zh-CN/builtins/section)重叠时，引擎会中止构建。回调失败前可能已经修改了文档，中止构建可以避免把未完成的修改写入成品。

### 插件自治

插件自行定义参数含义和业务约束。题注间距取值无效时，排版插件可以采用默认值、发出警告或报错。遇到缺失的文献时，引用插件也可以按项目要求处理。让使用参数的规则决定如何应对异常。

### 单一构建生命周期 {#single-build-lifecycle}

所有构建共用一条路径——`INIT → LOAD → PARSE → RENDER → PUBLISH`，由命令决定终止阶段（`parse`、`render` 或 `publish`）。共同阶段只执行一次、校验一致且出错即停；`inspect pipeline` 等预览保持独立，不阻断正常构建。

插件开发参见[如何选择插件接入点](/zh-CN/builtins/extension-points)。

### 由工作区选择构建输入 {#workspace-inputs}

工作区负责准备构建环境、选择输入来源。渲染引擎处理已经选定的文档与资源，无需了解文件来自哪种存储或版本管理系统。一次构建及其嵌套渲染共用宿主工作区的[输入提供器](../extending/metadata-and-cli#input-providers)，各次渲染独立管理文档、配置和执行状态。

### 显式传递跨阶段数据 {#phase-data}

在相同插件和引用资源可用的前提下，新进程应能从已保存的阶段结果继续构建。跨阶段数据通过 JSON 兼容的 AST 节点、元数据或作用域参数传递，不依赖插件实例字段、全局变量或闭包（`ctx.local` 与 `ctx.state` 仅限同一次 `RENDER` 使用）。可通过[恢复解析结果](../reference/python-api#restore-parse)验证。

### 格式版本与兼容策略 {#schema-versioning}

[CLI JSON 响应、构建报告和完整解析快照](../reference/build-report)各自维护 `schema_version`。只递增受影响的格式版本，已用过的版本号不再复用，首次正式发布时也不重新计数。

- 新增必需字段、删除或重命名字段、修改字段类型，或改变字段语义并影响数据解读或渲染结果时，**版本号加一**。
- 仅调整 JSON 对象的键顺序，或在不改变契约的前提下修复序列化缺陷时，**保留版本号**。新增可选字段后，若旧数据仍能按原意读取，且受支持的读取端能接受新字段，也无需递增。

例如，即使插件没有声明资源，完整快照仍须包含 `typeast.dependencies`。空列表有效，省略这个字段则无法恢复快照。

| 发布阶段 | 兼容策略 |
| --- | --- |
| Alpha | 允许破坏性变更，无需保留旧格式的读取逻辑。遇到不支持的版本时给出明确诊断，并说明如何重新生成受影响的数据。 |
| Beta | 逐步冻结格式，优先采用向后兼容的改动，用已发布版本生成的数据验证兼容性。 |
| Stable | 明确并遵守各格式的兼容性承诺。发生破坏性变更时，说明影响范围和迁移步骤。 |

### 从源文件重新生成完整快照 {#snapshot-lifecycle}

[完整解析快照](../reference/python-api#restore-parse)是可再生成的构建中间产物，供另一个进程从 RENDER 阶段继续构建。Typeast 不承诺永久支持所有历史快照格式。为便于日后重新生成快照，请将 Markdown 原稿、配置、插件和原始资源纳入版本管理，并记录输入版本、构建参数、工具版本以及对 AST 所做的修改。

### 插件管理临时资源的生命周期 {#temporary-resources}

插件负责创建临时资源、让文件保留到最后一次读取，并在使用结束后清理。解析结果需要跨进程使用时，在 `post-parse` 保留相对引用或生成资源所需的参数。可在 `pre-render` 重新生成图片，并让它保留到 Writer 完成嵌入。

[解析快照](../reference/python-api#restore-parse)记录资源引用和指纹。Typeast 不缓存临时文件、不延长其生命周期，也不会自动改写失效的引用。恢复时发现已有指纹的文件缺失，会发出 `resource_missing` 警告。若插件未能补齐必需文件，Writer 仍可能报告转换失败。

### 快速反馈（Fast Feedback） {#fast-feedback}

修改章节后运行 [`typeast parse`](../reference/cli#parse)，在生成 DOCX 前快速捕获 `.compose` 断裂、参数无效与解析错误。`PARSE` 阶段的 Hook 应保持轻量。

### 引擎维护执行上下文，插件管理数据的生命周期与来源 {#diagnostic-sources}

引擎自动为诊断补充规则、命中节点及延迟回调登记位置；插件决定跨文件数据的收集方式，可保留每项数据的来源路径以[定位具体章节](../extending/lifecycle-and-hooks#rule-origin)。

### 从设计之初就考虑人和 Agent 的协作（Agent Native）

作者在 `AGENTS.md` 约定规则，Agent 用 `typeast parse manuscript/main.md --json` 检查修改，作者通过 Git 或 [`git-review` 在 Word 中审阅](/zh-CN/builtins/git-review)。详见 [AI Agent 协作指南](./working-with-agents)。

## 工作区一览

典型项目将共享排版配置、章节正文与入口文件清晰分离：

```text
my-document/
├── pyproject.toml           # 依赖与 [tool.typeast] 工作区配置
├── manuscript/
│   ├── defaults.yml         # 共享页面设置、样式与构建 profile
│   ├── main.md              # 入口文件，编排章节顺序与布局
│   └── chapters/
│       ├── overview.md
│       └── methods.md
└── output/                  # 生成的 DOCX、.build.json 与可选 PDF
```

入口文件保持简洁直观：

```markdown
---
docx:
  page-size: A4
  margin-cm: 3
build:
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
---

[项目概览](chapters/overview.md){.compose}

[研究方法](chapters/methods.md){.compose}
```

在工作区根目录，根据需要选择一条命令。上例在发布时安排了 `word-update`，需要 Windows 桌面 Word 和 `typeast[word]`。如需跳过这一步，可在发布命令后加 `--skip-hook word-update`。

```sh
typeast parse manuscript/main.md      # 组装 AST 并校验参数
typeast render manuscript/main.md     # 将中间 DOCX 写入未占用的路径
typeast publish manuscript/main.md    # 发布 DOCX 和 .build.json 报告
```

## 下一步

- 跟着[快速开始](./getting-started)，两分钟生成第一份 Word 文档。
- 浏览[期刊论文示例](./article-example)，体验可编辑公式、自动文献引用与 CSV 数据表。
- 按需深入[工作区与配置体系](./workspace-and-config)、[正文写作与多文件组合](./writing-and-composition)与[样式定义与页面布局](./styling-and-layout)。
- 希望配合 AI 工具写作或开发插件？查看 [AI Agent 协作指南](./working-with-agents)。
- 准备开发自定义插件？从[渲染管线与核心架构](/zh-CN/extending/architecture)或[从零开发插件](/zh-CN/extending/plugin-tutorial)开始。
