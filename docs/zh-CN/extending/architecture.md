# 渲染管线与核心架构

Typeast 先将 **Markdown** 解析为 **Pandoc 抽象语法树（AST）**，再把这棵树渲染为 **DOCX**。沿图中上方的主线从左向右看，蓝色标题、绿色段落和紫色列表分别对应树中的节点和文档中的排版结果。

## 五阶段构建管线

![解析器将 Markdown 解析为 Pandoc AST，渲染器、样式和布局将其转为 DOCX。Hook 可处理源稿、语法树、文档或发布后的文件。](/images/pipeline.zh-CN.svg)

无框图元表示数据，**实线框**表示构建阶段，绿色文字标出扩展接口。四个**虚线框**按处理对象归纳了[六个 Hook 队列](./lifecycle-and-hooks#六阶段生命周期-hook)。每个队列只运行入口有效 `build` 配置中选定的步骤。

- **语法树处理**中的两个队列都能修改完整的 AST。`check` 和 `inspect pipeline` 在 `post-parse` 和绑定校验完成后结束，不进入 `pre-render`。
- **文档处理**中的两个队列都能修改渲染出的 DOCX。`render` 在 `post-render` 后写出中间稿，只有 `publish` 会继续执行 `pre-publish`。

| 阶段 | 处理内容 | 命令停止边界 |
| --- | --- | --- |
| **INIT** | 读取 `[tool.typeast]`、定位入口并检查 Pandoc。先注册内置扩展，再调用各插件的 `install(engine)` 注册解析器、渲染器、别名、布局、样式集与 Hook。 | 注册后统一校验引用 |
| **LOAD** | 合并工作区 `defaults`、YAML `include`、入口 frontmatter 和选中的 profile，最后应用命令行或 API 覆盖值。解析模板别名、输出路径与有效队列。 | 单文件与多文件组合均默认使用 `markdown` 解析器与渲染器 |
| **PARSE** | 入口 `Template` 经过 `pre-parse`，由选中的 `@parser` 解析。解析器可调用 `ctx.parse(child)` 递归解析子模板。完整的 Pandoc AST 再经过 `post-parse`。 | `typeast check` 与 `typeast inspect pipeline` 在 `post-parse` 和绑定校验后结束 |
| **RENDER** | 执行 `pre-render`（如 `svg-rasterize`）。解析激活的样式集。自底向上调用 `@renderer`（先子后父），再执行 `ctx.defer()`。记录分节边界、交由 Pandoc 处理 Citeproc/嵌入资源并打包 DOCX、应用样式与物理节、执行 `@layout`，最后进入 `post-render`。 | `typeast render` 写出中间稿 DOCX |
| **PUBLISH** | 中间稿 DOCX 字节流经过 `pre-publish`（如 `git-review`、`word-update`、Word 分页回调）。在工作区输出锁保护下写出 DOCX 与 `.build.json`，随后将实际路径传给 `post-publish`。 | `typeast publish` 完成全流程；未指定 `--keep-intermediate` 时中间字节留在内存 |

## 选择合适的扩展点

| 目标 | 接口 | 启用位置 |
| --- | --- | --- |
| 解析自定义输入或动态选择子文件 | `@parser` | 模板 `parser`（或 `template_alias`） |
| 将正文或 Div 转换为 Pandoc 块列表 | `@renderer` | 模板或 Div 的 `renderer` |
| 定义可复用 Word 段落、字符或表格样式 | `StyleSpec` 与 `StyleSet` | 渲染器/布局的 `styles` 或全局 `engine.register(...)` |
| 定制 Word 页眉、页脚或分节属性 | `@layout` | 模板或外层 Div 的 `layout` |
| 在各阶段检查或变换源码、AST、DOCX 字节或 Word 会话 | 六阶段 Hook 装饰器（`@pre_parse` … `@post_publish`） | 入口的 `build` 队列 |
| 按项目规则检查已发布的 DOCX | [`@post_publish`](./word-and-postprocess#document-checks) | 入口 `build.post-publish` |

## 搭配使用自定义渲染器与内置布局 {#reading-card}

![Markdown 经 Pandoc AST 转为 DOCX。渲染器添加提示语，布局设置页眉。解析前后和渲染前后都可以接入 Hook。](/images/markdown-to-docx.zh-CN.svg)

图中的四个橙色圆点分别对应解析前、解析后、渲染前和渲染后。本例未启用 [Hook](./lifecycle-and-hooks#六阶段生命周期-hook)。如果要检查书名是否加粗，可以在解析后接入一个检查步骤。

用一份 Markdown 文件制作读书卡片。`combined` 工作区模板自带一个本地插件，用于在书名前添加提示语。插件提供的渲染器和内置的解析器、布局都通过 `engine.register(...)` 注册。

在名为 `book-club` 的新目录中初始化，目录名决定下文使用的插件包名。

```sh
mkdir book-club
cd book-club
uvx typeast init . --starter combined --lang zh-CN
```

使用 Conda、venv 或 Poetry 时，按[快速开始](../guide/getting-started)选择环境，给 `init .` 加上 `--starter combined`。模板通过 `path = "src"` 直接加载本地插件。后续命令中的 `uv run` 在 Poetry 中换成 `poetry run`，在已激活的 Conda 或 venv 环境中省略。

新建 `manuscript/chapters/card.md`。图左侧只展示 Markdown 正文。解析器默认使用 `markdown`，文件开头的 YAML 配置选用插件提供的渲染器 `reading-note` 和内置布局 `page-layout`。

```md
---
renderer: reading-note
params:
  renderer:
    reading-note:
      label: 本周共读
layout: page-layout
header:
  text: 读书会
---

**沙丘**
```

查看构建管线，然后发布读书卡片。

```sh
uv run typeast inspect pipeline manuscript/chapters/card.md
uv run typeast publish manuscript/chapters/card.md
```

打开 `output/chapters/card.docx`。页眉是“读书会”，加粗的书名“**沙丘**”上方是“本周共读”。

### 读书卡片的生成过程

内置解析器通过 `@parser("markdown", ...)` 声明。它调用 Pandoc 解析正文，得到一个 `Para` 段落，其中的 `Strong` 节点表示加粗的书名。展开后的 AST 在 `meta` 中保留了选用的 `renderer` 和 `layout`，以及 `params.renderer.reading-note.label` 和 `header` 参数。

图中的渲染框按从上到下的顺序展示两个扩展点。

1. 工作区插件用 `@renderer("reading-note", ...)` 声明 `render_note` 函数。它读取 `ctx.meta.param("label")`，在 `ctx.blocks` 的原始段落前插入使用 `Reading Note Label` 样式的提示语。
2. 内置布局通过 `@layout("page-layout", ...)` 声明。Pandoc 生成 DOCX 后，布局函数将 `header.text` 写入 Word 文档中对应节的页眉。

只把 `renderer: reading-note` 改成 `renderer: markdown`，再次发布。“本周共读”会消失，书名仍然加粗，页眉保留。恢复 `reading-note`，再移除 `layout` 和 `header` 两项配置，重新发布后就能保留提示语、去掉页眉。

要临时修改提示语，可在发布命令末尾添加 `--note-label 今日共读`。要修改排版，可编辑 `src/typeast_book_club_plugin/renderers.py` 中的 `render_note` 函数。插件在同目录的 `__init__.py` 中通过 `engine.register(render_note)` 注册它。

## Parser 输出与 Markdown 导出 {#parser-output}

[Markdown 解析器参考](/zh-CN/builtins/markdown-parser)用原稿和 AST 对照展示标题属性、图表、公式容器及重复组合后的链接。

展开由 Parser 负责。`pre-parse` 执行后，Markdown 解析器从 Pandoc 块中识别独立成段的 `.compose` 链接，建立有向图。沿当前路径检测环路，按原文顺序保留每次引用。同一章节可以插入多次，各自拥有独立的锚点和配置作用域。

Pandoc 联合读取这些 Markdown 实例，支持跨文件使用脚注和链接定义。其他解析器独立生成子树。Markdown 解析器把子树插入各自的链接位置，返回一棵完整 AST。入口的 `post-parse` Hook 可以处理整篇文档。

`RenderEngine.expand()` 返回 Parser 输出的 Pandoc JSON，`expanded_markdown()` 把同一阶段的内容转换为 Markdown 字节。两者都停在 **`post-parse` 和 `pre-render` 之前**。正常的 DOCX 构建在内存中继续。

假设 `entry.md` 定义了 `draft`，可以用 [Python API](../reference/python-api#standalone-engine) 将组装后的原稿写入新文件。

```python
from pathlib import Path
from typeast import expanded_markdown

target = Path("combined.md")
data = expanded_markdown("entry.md", target.parent, profile="draft")
with target.open("xb") as stream:
    stream.write(data)
```

导出文件包含已解析的入口参数、渲染器和布局绑定、来源路径、继承的配置及待执行队列。导出时省去源解析器和已执行的 `pre-parse` 队列，不记录 profile 选择或构建阶段。再次构建仍需提供外部资源和所需扩展。

将导出文件当作入口时，工作区默认配置和其中的 `pre-parse` Hook 会照常生效。可以选择新工作区中定义的 profile。导出时需要本地插件和默认配置，请参阅[工作区导出示例](../reference/python-api#workspace-expansion)。

## 子包分层

- **`typeast.engine`**：独立核心层（`RenderPipeline`、`RenderEngine`、`render_docx`、AST/DOCX 写出器、元数据工具），不依赖工作区模块。
- **`typeast.workspace`**：工作区配置、插件工厂加载、输出锁、构建报告、Git 差异审阅、Windows Word COM 会话管理与 CLI。
- **`typeast.builtins`**：内置解析器、渲染器、布局与 Hook，与第三方插件一样完全通过公开的 `engine.register(...)` 注册。
