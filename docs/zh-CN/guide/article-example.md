---
title: 从 Markdown 到期刊论文
description: 预览六页可编辑的 Word 论文，跟踪 CSV 数据如何生成表格，再用同一个 Typeast 插件排版一页数学短稿。
---

# 从 Markdown 到期刊论文

[下载 DOCX][paper-docx] · [下载 PDF][paper-pdf] · [查看示例源码][workspace]

先看第 4 页的三个编号公式，再看第 5 页的曲线图和结果表。下载 Word 文档后，可以直接编辑公式和表格单元格。点击任意一页可放大预览，用左右方向键翻页。

<!-- @include: @/.vitepress/article.inc#preview -->

示例将一篇 [JOSS 论文](https://doi.org/10.21105/joss.07110)重新排版，论文和插图沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[来源与许可][notice]列出了作者、改动和第三方资源。预览中的分页来自桌面版 Word 导出的 PDF。

::: info 复现已发布的文章
预览来自示例仓库的 `article-v0.1.0` 标签，使用 Typeast `0.2.0a2`。复现原稿请保留该版本的锁文件。下文同时说明如何使用[当前的选择器规则](../extending/renderer)实现同类需求。
:::

## 用 Markdown 组合章节

[论文入口][sections]的每个组合链接独占一段。当前的 `composable-markdown` 解析器会在链接处引入章节，调整链接顺序即可重排章节。

<!-- @include: @/.vitepress/article.inc#sections -->

[实现部分][image]给插图设置了 `#fig_files` 锚点。[应用示例章节][equation]用 `[](#fig_files)` 跨文件引用该图，并在下方定义第一个公式。

<!-- @include: @/.vitepress/article.inc#equation -->

组合完成后，论文插件的 `cross-references` 会遍历整份 AST，解析 `[](#eq_bos)` 等先引用后定义的链接。重排章节会重新计算编号，公式在 Word 中仍可直接编辑。

::: tip 新稿可直接使用内置编号引用
原版 `cross-references` Hook 用 ID 前缀识别目标。新文稿可在 `build.post-parse` 队列中加入 [`numbered-references`](/zh-CN/builtins/numbered-references)。它按结构识别图、表和公式，为指向 `#files` 或 `#energy` 等 ID 的空链接补入文字。题注和公式的排版仍由插件控制。
:::

入口声明 `bibliography: paper.bib`、`csl: ../apa.csl` 与 `link-citations: true`。Pandoc citeproc 处理 `[@key]` 引用和 11 条参考文献。额外规则可以通过 `post-parse` Hook 或匹配 `Cite` 的 Transform 实现。

## 从 CSV 生成 Word 表格

[数学短稿][brief]通过 `[Small grid counts](counts.md){.compose}` 引入[表格模板][table]。固定版本的模板使用 `renderer: data-table`。下例按当前接口改写，用 `classes: [data-table]` 搭配 `.data-table Table` 选择器。两种写法都需要示例插件提供的 `csv-table` 解析器。

```md
---
parser: csv-table
classes: [data-table]
source: counts.csv
anchor: tab_paths
---

Shortest routes from one corner to the opposite corner.
```

[源文件 counts.csv][counts] 的第一行是列名，其余各行是数据。

<!-- @include: @/.vitepress/article.inc#counts -->

1. [`csv-table` 解析器][parser]读取模板旁的 CSV，按 Markdown 解析表题，生成一个 Pandoc `Table` 节点。
2. [表格处理代码][content]为短稿分配等宽列。[论文的表格模板][costs]给五列分别设置权重，并将第一列作为公式处理。在新插件中，可用 Transform 规则设置 `Table` 的列宽。
3. DOCX 写入器生成 Word 原生表格。`print-styles` Hook 统一设置这张表和普通 Markdown 表格的样式。

## 两篇稿件复用同一套版式

| 对比项 | 期刊论文 | 数学短稿 |
| --- | --- | --- |
| 入口 | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| 内容 | 四个章节、两幅图、三个编号公式、11 条参考文献 | 一个公式、一张 CSV 表、一张 Markdown 表 |
| 页面 | [`issue.yml`][issue] 提供期刊侧栏信息 | 继承普通文章的页边距 |
| 成品 | [DOCX][paper-docx] · [六页 PDF][paper-pdf] | [DOCX][brief-docx] · [一页 PDF][brief-pdf] |

两篇稿件共享[页面布局][layout]，长文通过 `include: issue.yml` 补充期刊信息。使用当前接口时，由 Transform 通过 `ctx.section.export(...)` 导出作者和单位，Layout 通过 `ctx.exports` 读取当前节的数据。

## 跟踪实际构建管线

[原版插件][register]注册扩展，[`defaults.yml`][defaults] 安排各阶段的 Hook。当前工作区使用 `[[tool.typeast.plugins]]` 加载插件，由选择器匹配节点。

新插件可以用 `@renderer.transform("Div.chapter", when="leave")` 在子节点就绪后添加标题，用 `@renderer.write(".data-table Table")` 设置 Word 原生表格边框，用 `@renderer.layout("Div.article")` 设置页眉页脚。

如果合集中各篇文章需要不同的页眉，给每篇文章加上 [`.section`](/zh-CN/builtins/section)。同一条 `@renderer.layout("Div.article")` 规则就能逐篇设置完整的 Word 节。

[发布清单][pipeline]记录了原稿构建中实际执行的步骤。

| 阶段 | 在论文中完成的工作 |
| --- | --- |
| 解析前 Hook | `author-index` 为四位作者关联两个单位编号。 |
| 解析器 | `markdown` 读取四份原稿，`csv-table` 读入三行五列数据。 |
| 解析后 Hook | `cross-references` 为两幅图、三个公式和一张表建立索引，解析七处链接。 |
| 渲染前 Hook | `local-images` 检查两幅图，为未指定尺寸的一幅设置宽度。 |
| 内容处理 | 补充节标题、设置表格列宽并导出题录信息。 |
| 布局 | `article-page` 排列作者信息、期刊侧栏、页眉和页脚。 |
| 渲染后 Hook | `print-styles` 设置正文、公式、表格和参考文献的样式，`embed-fonts` 嵌入六个字体文件。 |
| 发布前 Hook | `check-links` 核验 DOCX 中的 20 处内部链接。 |
| 发布后 Hook | `build-notes` 校验落盘文件并写入构建摘要。 |

## 在本地构建

准备 [uv](https://docs.astral.sh/uv/) 和 Python 3.10+。以下命令检出生成上方预览的固定示例标签（`typeast` 锁定在 `0.2.0a2`），构建 DOCX 无需安装 Word。

```sh
<!-- @include: @/.vitepress/article.inc#clone -->
uv sync --locked
uv run --locked typeast inspect pipeline manuscript/paper/index.md
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

打开 `output/paper/MocoExtendProblem.docx` 和 `output/brief/GridPaths.docx` 查看成品。`preview/` 中的原始预览文件保持不变。可把 `inspect pipeline` 的计划与成品旁的 `.pipeline.md` 实际执行记录对照阅读。

::: info 固定示例版本与最新开发版
固定版本使用 `markdown` 和具名渲染器。当前项目使用 `composable-markdown`、类名与[选择器规则](../extending/renderer)。示例中的 `.pipeline.md` 摘要由 `build-notes` Hook 生成。Typeast 常规发布写出的是 [`.build.json` 报告](../reference/build-report)。
:::

### 改一行数据

原稿通过核验后，在 `manuscript/brief/counts.csv` 末尾添加 `5,10,252`，再单独生成一份草稿，方便前后对照。

```sh
uv run --locked typeast render manuscript/brief/index.md --profile draft -o output/brief/changed.docx
```

表 1 从四行数据变为五行，表 2 仍有两行数据，四处内部引用的目标保持不变。再次核验原稿之前，删掉新增的一行即可。

### 导出 PDF

在安装了桌面版 Word 的 Windows 上，用 `word` 可选依赖和 `pdf` 配置启用内置的 [`export-pdf`](../builtins/export-pdf)。

```sh
uv run --locked --extra word typeast publish manuscript/paper/index.md --profile pdf
```

## 继续扩展

用 `uv run --locked typeast inspect parsers csv-table --lang zh-CN` 查看插件说明。要支持新的数据格式，可以让解析器继续输出 `Table` 节点，复用处理 `Table` 的规则。接口约定见[从零开发插件](../extending/plugin-tutorial)和 [Python API](../reference/python-api)。[示例集首页][examples]随 `main` 更新，提供各工作区的最新版本。

<!-- @include: @/.vitepress/article.inc#links -->
