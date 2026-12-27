# 什么是 Typeast

**Typeast** 是一个可扩展的 Markdown 文档渲染与可配置构建引擎，用于将纯文本 Markdown 文稿构建为可编辑的 Microsoft Word（`.docx`）文档，并同步生成结构化构建报告（`.build.json`）。

与一次性格式转换工具不同，Typeast 用软件工程的构建思维来管理严肃长文档：

- **正文保持纯文本**：按章管理 Markdown 文稿、表格、公式、图片与文献引用，天然适配 Git 版本控制。
- **排版声明式集中维护**：纸张尺寸、页边距、中英文字体、网格、段落/字符/表格样式、页眉页脚与页码规则统一收敛到共享 YAML 配置和 Python `StyleSet`。
- **构建过程透明可控**：支持多文件装配、发布前静态预检、按 `--profile` 切换工作流（如 `draft`、`preview`、`interactive`、`pdf`），并用 JSON 构建报告记录每个步骤的执行与耗时。
- **业务规则插件化**：通用引擎保持纯净，机构专属的封面模板、编号规则、盲审脱敏校验或 Word 续表分页逻辑以独立 Python 插件形式扩展。

## 典型适用场景

Typeast 尤其适合**篇幅较长、格式规范严格、需要反复审阅和协作**的 Word 交付物：

- **学位论文与研究报告**：前置摘要与目录使用罗马数字页码、正文使用阿拉伯数字页码、各节动态页眉读取部件标题、严格的引用与交叉引用校验、盲审脱敏变体，以及基于桌面 Word 的自动目录刷新与跨页续表排版。
- **技术规格书与工程文档**：多章节组合、构建时将本地 SVG 图表自动栅格化为高清 PNG、统一三线表与提示块样式，并自动导出配套 PDF。
- **多人协作与 AI 辅助写作**：章节和样式全是纯文本，人类作者与 AI Coding Agent 可以分工编辑正文，运行 `typeast check manuscript/main.md --json` 快速定位配置和绑定错误，并通过 `git-review` 在 Word 里直观审阅相对历史提交的增删改。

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
