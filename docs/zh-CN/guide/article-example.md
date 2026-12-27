---
title: 从 Markdown 到期刊论文
description: 预览六页可编辑的 Word 论文，跟踪 CSV 数据如何生成表格，再用同一个 Typeast 插件排版一页数学短稿。
---

# 从 Markdown 到期刊论文

[下载 DOCX][paper-docx] · [下载 PDF][paper-pdf] · [查看示例源码][workspace]

先看第 4 页的三个编号公式，再看第 5 页的曲线图和结果表。下载 Word 文档后，可以直接编辑公式和表格单元格。点击任意一页可放大预览，用左右方向键翻页。

<!-- @include: @/.vitepress/article.inc#preview -->

示例将一篇 [JOSS 论文](https://doi.org/10.21105/joss.07110)重新排版，论文和插图沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[来源与许可][notice]列出了作者、改动和第三方资源。预览中的分页来自桌面版 Word 导出的 PDF。

## 用 Markdown 组合章节

[论文入口][sections]指定 `renderer: article` 和 `layout: article-page`。下面的组合链接各自独占一段。内置 `markdown` 解析器在链接处展开子稿，调整链接的先后顺序就能重排章节。

<!-- @include: @/.vitepress/article.inc#sections -->

[实现部分][image]给插图设置了 `#fig_files` 锚点。[应用示例章节][equation]用 `[](#fig_files)` 跨文件引用这幅图，并用下面的写法定义第一个公式。

<!-- @include: @/.vitepress/article.inc#equation -->

文章示例使用自身的 `cross-references` Hook 和 ID 前缀约定。新稿可以选用内置的 [`numbered-references`](/zh-CN/builtins/numbered-references)，由它根据结构识别目标，ID 可以直接取名为 `files` 或 `energy`。

解析完成后，文章插件的 `cross-references` 遍历组合后的 Pandoc AST。即使正文先写 `[](#eq_bos)`，后面才定义公式，也能生成带编号的跳转链接；调整章节顺序时，图、表与公式编号全部自动重算，公式在 Word 中仍可编辑。

参考文献与引用同样具备类 LaTeX 的自动排序与编号能力：入口文件声明了 `bibliography: paper.bib`、`csl: ../apa.csl` 和 `link-citations: true`，引擎内置的 Pandoc `--citeproc` 会自动格式化正文中的 `[@key]` 并按 CSL 规则排序生成文末 11 条文献。更换顺序编码 CSL 即可按首次引用顺序自动编号（`[1], [2]`）；如需超出 CSL 的定制规则（如中英文文献分组排序、严格缺漏校验或自定义引用样式），也可通过 `@post_parse` Hook 与自定义 `@renderer` 接管。

## 从 CSV 生成 Word 表格

[数学短稿][brief]的数据量小，适合动手改一行。正文用 `[Small grid counts](counts.md){.compose}` 引入[表格模板][table]。只有这个块使用模板指定的解析器和渲染器。

<!-- @include: @/.vitepress/article.inc#table -->

[源文件 counts.csv][counts] 的第一行是列名，其余各行是数据。

<!-- @include: @/.vitepress/article.inc#counts -->

1. [`csv-table` 解析器][parser]读取模板旁的 CSV，按 Markdown 解析表题，生成一个 Pandoc `Table` 节点。
2. [`data-table` 渲染器][renderer]为表格分配列宽。短稿默认等宽，[论文的表格模板][costs]给五列分别设置权重，并将第一列作为公式处理。
3. DOCX 写入器生成 Word 原生表格。`print-styles` 钩子统一设置这张表和普通 Markdown 表格的样式。

## 两篇稿件复用同一套版式

| 对比项 | 期刊论文 | 数学短稿 |
| --- | --- | --- |
| 入口 | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| 内容 | 四个章节、两幅图、三个编号公式、11 条参考文献 | 一个公式、一张 CSV 表、一张 Markdown 表 |
| 页面 | [`issue.yml`][issue] 提供期刊侧栏信息 | 继承普通文章的页边距 |
| 成品 | [DOCX][paper-docx] · [六页 PDF][paper-pdf] | [DOCX][brief-docx] · [一页 PDF][brief-pdf] |

两篇稿件都使用 `article` 渲染器和 [`article-page` 布局][layout]。渲染器将作者和单位信息导出到当前 Word 节，布局读取这些信息和注入的页面参数。只有论文入口写了 `include: issue.yml`，因此短稿不会出现期刊侧栏。

## 跟踪实际构建管线

[`Plugin.install`][register] 注册可用扩展。稿件选择解析器、渲染器和布局，[`defaults.yml`][defaults] 安排各阶段要执行的 Hook。

<!-- @include: @/.vitepress/article.inc#register -->

[论文发布清单][pipeline]记录了这次构建实际执行的步骤。嵌套渲染器先处理子块，再处理父块。

| 阶段 | 在论文中完成的工作 |
| --- | --- |
| 解析前 Hook | `author-index` 为四位作者关联两个单位编号。 |
| 解析器 | `markdown` 组合正文，`csv-table` 读入三行五列数据。 |
| 解析后 Hook | `cross-references` 解析七处指向图、公式和表格的引用。 |
| 渲染前 Hook | `local-images` 检查两幅图，为未指定尺寸的一幅设置宽度。 |
| 渲染器 | `section` 加入节标题，`markdown` 渲染实现片段，`data-table` 分配列宽，`article` 导出题录。 |
| 布局 | `article-page` 排列作者信息、期刊侧栏、页眉和页脚。 |
| 渲染后 Hook | `print-styles` 设置正文、公式、表格和参考文献的样式，`embed-fonts` 嵌入六个字体文件。 |
| 发布前 Hook | `check-links` 核验 DOCX 中的 20 处内部链接。 |
| 发布后 Hook | `build-notes` 校验落盘文件并写入构建摘要。 |

## 在本地构建

准备 [uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本。下面的命令按标签检出与预览对应的示例。工作区将 Typeast 锁定在 `0.2.0a2`，构建 DOCX 无需安装 Word。

下列命令用于复现刚检出的固定版本，插件代码与锁文件需要配套使用。基于当前开发版创建工作区时，参见[元数据与命令行参数](../extending/metadata-and-cli)。要临时跳过审阅，可传入 `--skip-hook git-review`。

```sh
<!-- @include: @/.vitepress/article.inc#clone -->
uv sync --locked
uv run --locked typeast inspect pipeline manuscript/paper/index.md
uv run --locked typeast check manuscript/paper/index.md
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

打开 `output/paper/MocoExtendProblem.docx` 和 `output/brief/GridPaths.docx` 查看成品。可以把 `inspect pipeline` 显示的计划与成品旁的 `.pipeline.md` 实际执行记录对照阅读。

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

用 `uv run --locked typeast inspect parsers csv-table --lang zh-CN` 查看插件说明。要支持新的数据格式，可以让解析器继续输出 `Table` 节点，复用已有的 `data-table` 渲染器。接口约定见[从零开发插件](../extending/plugin-tutorial)和 [Python API](../reference/python-api)。[示例集首页][examples]随 `main` 更新，提供各工作区的最新版本。

<!-- @include: @/.vitepress/article.inc#links -->
