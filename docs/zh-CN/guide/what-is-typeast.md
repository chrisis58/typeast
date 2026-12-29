# 什么是 Typeast

**Typeast** 将纯文本 Markdown 文稿构建为可直接交付、可继续编辑的 Word 文档（`.docx`），并在发布时同步生成结构化构建报告（`.build.json`）。

## 为什么选择 Typeast？

当一份 Word 文档超过几十页，或需要多人反复修改时，手工排版很快就会失控。Typeast 把软件工程的可维护性带入 Word 排版，同时不强迫审阅者离开 Word：

| 手工维护 Word 的痛点 | Typeast 的解法 |
| --- | --- |
| 多人协作或跨章节格式走样 | 用纯文本 Markdown 专注写作；字体、行距、三线表、页眉与页码集中在共享 YAML 预设中统一管理。 |
| 调整章节顺序后编号全乱 | 用 `.compose` 链接组合章节；图、表、公式编号及 BibTeX/CSL 文献引用随构建自动重算。 |
| 二进制 `.docx` 难以配合 Git 与 AI | 在 Git 中追踪清晰的 Markdown 差异，让 AI Agent 通过 `--json` 诊断校验，作者可用 `git-review` 在 Word 内审阅改动。 |
| 机构或期刊模板难以自动化 | 在 Python 中扩展任意阶段——解析 CSV 生成表格、定制 AST 块与分节页眉，或接入桌面 Word 自动刷新目录并导出 PDF。 |

Typeast 尤其适合**学位论文与研究报告**、**技术规格书**、**期刊论文**以及**多人协作长文档**——任何最终必须交付可编辑 `.docx` 的严肃写作场景。

## 项目愿景与设计原则 {#design-principles}

### 让作者和开发者专注于内容

延续 Markdown 易读、易改的初衷。写下 `## 研究方法` 就表达了标题的内容与层级。可复用的规则和[共享样式](./styling-and-layout)统一决定它在 Word 中的外观。出版方调整标题间距时，改一处样式即可覆盖全部章节。

### 作者对内容负责

作者决定发布什么，并对内容的准确性、适用性和最终审阅负责。Typeast 按选定规则构建文档、保留作者提供的材料，并清晰报告技术问题——构建成功仅表示所请求的步骤已完成。

例如，Word 能保存的图片仍可能显示为空框；Typeast 会保留原始图片字节并[提示作者检查](../reference/docx-options#picture-warnings)。只有当损坏的包关系导致无法确定目标图片时，才中止构建并指明具体引用。

### 优先复用社区惯例，减少新概念

特定领域的规则留在插件中，优先基于社区熟悉的工具构建。插件可直接处理 Pandoc 抽象语法树（AST），并通过标准 [YAML 预设](./workspace-and-config#package-presets)分发 Hook 组合。只有当反复出现的需求难以用现有接口清晰表达时，才引入新抽象。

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

构建沿 `INIT → LOAD → PARSE → RENDER → PUBLISH` 依次执行。命令决定在哪个阶段结束。在输入、profile 和覆盖参数相同时，`parse`、`render` 和 `publish` 在共同经过的阶段执行相同的步骤。每次调用都从 `INIT` 开始。同一次构建直接把内存中的结果交给下一阶段，前面的阶段只执行一次。

在具备所需信息时校验当前阶段的结果。任一阶段失败，构建立即停止。`inspect pipeline` 等预览按需执行，避免对后续阶段的推测阻断当前构建。

### 显式传递跨阶段数据 {#phase-data}

在输入和依赖相同的条件下，后续阶段应当能在新的进程中启动。把它需要的内容和已经做出的决定写入阶段结果。例如，`post-parse` Hook 可以把补全的引用文字写入 AST，Renderer 直接读取这些文字，无需和 Hook 共用插件实例。

跨阶段传递的值应能用 JSON 无损表示。文档结构使用 Pandoc 节点和属性，文档字段使用元数据，局部选项使用作用域参数。接收方重新建立索引，按名称绑定回调。插件实例字段、模块全局变量、闭包和 Python 对象身份都不应成为跨阶段依赖。Renderer 使用 `ctx.local` 和 `ctx.state` 在同一次 RENDER 内共享状态。

在插件、资源和工具链一致的条件下，测试[恢复解析结果](../reference/python-api#restore-parse)后生成的内容、格式、分节和链接。文件创建时间可以不同。

### 快速反馈（Fast Feedback） {#fast-feedback}

作者和 Agent 修改章节后，可以用 [`typeast parse`](../reference/cli#parse) 发现组合链接断裂、参数无效和解析错误。命令完成 `post-parse` 和参数校验后就结束，不生成 DOCX。保持这些步骤轻量。规则匹配、Word 原生对象和分页需要在后续阶段检查。解析成功只说明当前阶段及之前的步骤已通过。

### 引擎维护执行上下文，插件管理数据的生命周期与来源 {#diagnostic-sources}

引擎知道正在执行哪条规则、命中了哪个节点、延迟回调在哪里登记，会自动把这些信息补入诊断。插件决定数据如何收集、合并和保留。例如，插件汇总多章引用时，可以把引用键和来源路径一起保存，报错时[指出具体章节](../extending/lifecycle-and-hooks#rule-origin)。引擎无法从共享列表推断每一项的来源。

### 从设计之初就考虑人和 Agent 的协作（Agent Native）

作者与 AI Agent 应当能从同一份原稿和配置复现构建、追溯每处改动并讨论结果——最终由作者决定保留哪些修改。

作者在 `AGENTS.md` 中约定写作规则。Agent 可以运行 `typeast parse manuscript/main.md --json` 获取结构化诊断。作者在 Git 中查看差异，或[通过 `git-review` 直接在 Word 中审阅](/zh-CN/builtins/git-review)。详见 [AI Agent 协作指南](./working-with-agents)。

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

在工作区根目录，根据需要选择一条命令即可。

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
