# 什么是 Typeast

**Typeast** 将 Markdown 文稿构建为可编辑的 Word 文档（`.docx`），发布时同步生成结构化构建报告（`.build.json`）。

## 项目愿景与设计原则 {#design-principles}

### 让作者和开发者专注于内容

我们希望延续 Markdown 的初衷，让纯文本原稿本身就易读、易改。作者写下 `## 研究方法`，就交代了标题的内容和层级。可复用的渲染器和[共享样式](./styling-and-layout)统一决定标题在 Word 中的呈现方式。出版方调整标题段前距时，改一处样式就应当能覆盖所有章节。

### 作者对内容负责

作者决定发布什么，并对内容的准确性、适用性和最终审阅负责。Typeast 负责按照选定的渲染规则构建文档、保留作者提供的材料，并报告技术问题。构建成功只表示请求的步骤已完成。

例如，Word 能保存的图片仍可能显示为空框。Typeast 会保留内嵌图片的原始字节并[提示作者检查](../reference/docx-options#picture-warnings)。如果文档内部的关系损坏，导致 Writer 无法确定应引用哪张图片，Typeast 会中止构建并指出需要检查的引用。

### 优先复用社区惯例，减少新概念

把特定领域的规则留在插件中。设计插件接口时，优先沿用社区熟悉的工具和约定。例如，给标题编号的插件可以直接处理 Pandoc 抽象语法树（AST）中的 `Header` 节点。要把多个 Hook 一起分发，插件可以提供一份 [YAML 预设](./workspace-and-config#package-presets)，按已有构建阶段列出各个 Hook。只有当一类需求反复出现，现有接口又难以清楚表达时，才考虑引入新的抽象。

### 从设计之初就考虑人和 Agent 的协作（Agent Native）

作者和 Agent 应当能从同一份原稿和配置复现构建，追溯每一处改动的来源，并讨论修改结果。最终由作者决定保留哪些改动。

例如，作者可以在工作区的 `AGENTS.md` 中写明行文约定，运行 `typeast check manuscript/main.md` 在终端查看诊断信息。Agent 可以给同一条命令加上 `--json`，根据结构化诊断提出修正。作者可以在 Git 中查看差异，也可以[通过 `git-review` 在 Word 中审阅](/zh-CN/builtins/git-review)。

## 典型适用场景

Typeast 尤其适合**篇幅较长、格式规范严格、需要反复审阅和协作**的 Word 交付物：

- **学位论文与研究报告**：前置摘要与目录使用罗马数字页码、正文使用阿拉伯数字页码、各节动态页眉读取部件标题、严格的引用与交叉引用校验、盲审脱敏变体，以及基于桌面 Word 的自动目录刷新与跨页续表排版。
- **技术规格书与工程文档**：多章节组合、构建时将本地 SVG 图表自动栅格化为高清 PNG、统一三线表与提示块样式，并自动导出配套 PDF。
- **多人协作写作** — 多位作者可以在 Git 中分头修改不同章节，审阅者可以在 Word 中对比合并后的全文与历史版本。

## 典型工作区一览

一个真实的长文档工作区通常将共享排版、章节正文与组合入口分离管理：

```text
my-document/
├── pyproject.toml           # 依赖、打包配置与 [tool.typeast] 工作区设置
├── src/<package>/           # [按需] 本地插件扩展、assets/ 固定素材与 docs/ 离线帮助
├── manuscript/              # [按需] 原稿、共享默认配置与章节图片
│   ├── AGENTS.md            # 原稿写作约定
│   ├── defaults.yml         # 共享 docx 页面设置、样式表与构建 profile
│   ├── main.md              # 推荐主入口，声明章节顺序与分节布局
│   └── chapters/
│       ├── cover.md
│       ├── abstract.md
│       ├── chapter-1.md
│       └── appendix.md
├── tests/                   # [按需] 基于虚构数据的插件回归测试
└── output/                  # 生成的 DOCX、.build.json 及可选 PDF
```

组合入口可以在同一份文档里按区域切换页眉和页码格式：

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
build:
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
  output-filename: "年度技术报告"
---

[封面](chapters/cover.md){.compose}

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: 年度技术报告
  right: {title: true}
page-numbering:
  format: upperRoman
  start: 1
```

[摘要](chapters/abstract.md){.compose}

:::

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: 年度技术报告
  right: {title: true}
page-numbering:
  format: decimal
  start: 1
```

[第一章 引言](chapters/chapter-1.md){.compose}

[附录](chapters/appendix.md){.compose}

:::
````

在工作区根目录指定要处理的 Markdown 模板。若工作区定义了 `draft` 配置，还可以单独生成草稿。

```sh
typeast check manuscript/main.md                      # 预检组合链接、循环引用与队列
typeast publish manuscript/main.md --profile draft    # 快速草稿（不调用 Word 或差异比对）
typeast publish manuscript/main.md                    # 完整发布并输出构建报告
typeast publish manuscript/main.md --skip-hook git-review          # 生成不带 Git 审阅标记的干净终稿
```

## 子包结构

一个 wheel（`typeast`）包含三个职责清晰的子包：

| 子包 | 职责 | 常用入口 |
| --- | --- | --- |
| `typeast.engine` | Markdown 与 Pandoc AST 处理、DOCX 写出、扩展协议与执行记录 | `RenderEngine`、`renderer`、`post_parse`、`layout` |
| `typeast.workspace` | 工作区配置与插件加载、预检、渲染、发布、构建报告、Word 自动化与 CLI | `inspect_pipeline`、`check`、`render`、`publish` |
| `typeast.builtins` | 内置解析器、渲染器、布局、生命周期 Hook 与默认注册清单 | `RENDER_EXTENSIONS`、`WORKSPACE_EXTENSIONS`、`assemble` |

## 下一步

- 按[快速开始](./getting-started)安装 Typeast 并构建第一份文档。
- 打开[期刊论文示例](./article-example)，从可编辑的 Word 成品追溯到 Markdown、CSV 和插件代码。
- 阅读[工作区与配置体系](./workspace-and-config)，掌握 `[tool.typeast]`、YAML `include`、`profiles` 与 `provide`/`inject`。
- 浏览[内置扩展](/zh-CN/builtins/)，或直接动手[从零开发插件](/zh-CN/extending/plugin-tutorial)。
