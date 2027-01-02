---
title: 期刊论文中的可编辑公式与三线表
description: 论文中的公式居中、编号靠右，CSV 和 Markdown 表格共用三线表样式，交稿后仍可在 Word 中编辑。
---

# 期刊论文中的可编辑公式与三线表

[六页论文 PDF][paper-pdf] · [可编辑 DOCX][paper-docx] · [单页短稿 PDF][brief-pdf] · [示例源码][article-workspace]

论文第 4 页的三个公式和第 5 页的结果表都能直接在 Word 里修改。原稿只需写出公式和数据，位置与边框由工作区规则统一控制。

- **公式居中，编号靠右。** Pandoc 写入 Word 原生公式。[论文插件][write]在正文中点设置居中制表位，在右边界设置右对齐制表位。公式长短不同，编号仍排在同一列。
- **数据更新后沿用原来的表格样式。** Typeast 让同一条规则处理 CSV 和 Markdown 生成的 Word 表格。新增数据行后重新构建，三线表的底线会移到新的末行，表格跨页时自动重复表头。

<!-- @include: @/.vitepress/article.inc#preview -->

示例将一篇 [JOSS 论文](https://doi.org/10.21105/joss.07110)重新排版，论文和插图沿用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[来源与许可][notice]列出了作者、改动和第三方资源。预览中的分页来自桌面版 Word 导出的 PDF。

## 两篇稿件共用一个插件

期刊论文在左侧留出一栏刊载出版信息，数学短稿则把版心的全部宽度留给正文。两篇稿件共用公式和表格规则，只有论文加载期刊的版面配置。

| 对比项 | 期刊论文 | 数学短稿 |
| --- | --- | --- |
| 入口 | [`paper/index.md`][sections] | [`brief/index.md`][brief] |
| 内容 | 四个章节、两幅图、三个公式、一张结果表和 11 条参考文献 | 一个公式、一张 CSV 表和一张 Markdown 表 |
| 页面 | [`issue.yml`][issue] 提供期刊侧栏信息，并加宽左页边距 | 使用默认页边距，无侧栏 |
| 成品 | [DOCX][paper-docx] · [六页 PDF][paper-pdf] | [DOCX][brief-docx] · [单页 PDF][brief-pdf] |
| 构建摘要 | [MocoExtendProblem][pipeline] | [GridPaths][brief-pipeline] |

## 用 Markdown 组合章节

[论文入口][sections]中的每个 `.compose` 链接独占一段。`composable-markdown` 解析器在链接处插入对应内容，移动链接就能调整整章的位置。

<!-- @include: @/.vitepress/article.inc#sections -->

以 [`summary.md`][summary] 为例，文件头声明了 `classes: [article-heading]` 和 `heading: Summary`。`transform::article-heading` 在 `Div.article-heading` 内插入标题，`#summary` 书签保留在原容器上。四个章节在 Word 中共用一个节。

[实现部分][image]给插图设置了 `#fig_files` 锚点。[应用示例章节][equation]用 `[](#fig_files)` 跨文件引用该图，还在定义下方公式之前用 `[](#eq_bos)` 引用了它。

<!-- @include: @/.vitepress/article.inc#equation -->

组合完成后，[`cross-references`][content] 先在整份 AST 中为目标编号，再为文字为空的链接填入引用。重排章节时，编号随之更新。示例插件用 `fig_`、`tab_` 和 `eq_` 前缀区分图、表和公式，并检查目标结构。如果新项目希望自由命名 ID，可改用内置的 [`numbered-references`](/zh-CN/builtins/numbered-references) Hook，按节点结构识别对象并编号。

入口声明了 `bibliography: paper.bib`、`csl: ../apa.csl` 和 `link-citations: true`。Pandoc citeproc 处理 `[@key]` 引用，把 11 条参考文献放入 References 标题下的 `#refs` 容器。

## 从 CSV 生成 Word 表格

[数学短稿][brief]通过 `[Small grid counts](counts.md){.compose}` 引入[这份表格模板][table]。

<!-- @include: @/.vitepress/article.inc#table -->

[`counts.csv`][counts] 的第一行是列名，后面四行是数据。

<!-- @include: @/.vitepress/article.inc#counts -->

1. **解析数据。** [`csv-table`][parser] 读取模板旁的 CSV，按 Markdown 解析表题，生成 Pandoc `Table`。解析器用 `ctx.resources.add(source, field="source")` 登记 CSV，[完整解析快照](../reference/python-api#restore-parse)会记录它的 SHA-256。文件变化后，恢复快照时会发出警告，表格仍保留原先解析的行。要使用新数据，重新解析即可。
2. **分配列宽。** [`transform::data-table`][content] 匹配 `Div.data-table`，设置其中 `Table` 的列宽比例。短稿各列等宽。[论文的表格模板][costs]给五列分别设置权重，并通过 `math-columns: [1]` 让解析器把第一列作为公式处理。
3. **设置 Word 表格样式。** Pandoc 生成原生表格后，[`write::article-table`][write] 用 `ctx.native` 取得表格，设置三线表边框和跨页重复表头。

<!-- @include: @/.vitepress/article.inc#write -->

CSV 表同时命中这条规则的两个选择器，Typeast 对这张表只执行一次规则。普通 Markdown 表只命中 `Div.article Table`，也能得到相同的样式。[短稿的构建摘要][brief-pipeline]中有两次调用，每张表各一次。记录的行数包含表头。

## 让插图适应正文栏宽

[第一幅图][image]指定了 `width="200pt"`，第二幅图没有指定尺寸，自动铺满期刊侧栏旁 385.9 磅宽的正文栏。两幅图都保留原来的纵横比。

在 Pandoc 计算图片尺寸前，[`local-images`][content] 根据 [`provide.page`][issue] 设置页边距，只在宽度和高度都省略时补入栏宽。Pandoc 可能把可用宽度向下取整到整磅。对于铺满一栏的单图，[`write::figure-alt`][write] 同步校正 Word 绘图框和图片的尺寸，补回不足一磅的差值，并保留替代文字。

## 跟踪论文的构建过程

[工作区配置][article-project]通过 `[[tool.typeast.plugins]]` 加载 `articlekit::Plugin`。[`Plugin.install`][register] 注册解析器、Hook 和[渲染规则](../extending/renderer)，两篇稿件都按 [`defaults.yml`][defaults] 中的顺序执行 Hook。

两篇稿件的入口都声明了 `classes: [article]`。[`transform::article`][content] 匹配 `Div.article`，通过 `ctx.section.export("article", data)` 将标题、作者和单位信息交给当前节。[`layout::article-page`][layout] 匹配 `:root`，从 `ctx.exports` 读取这些信息，并通过 `ctx.meta.inject("publication")` 取得出版信息。只有期刊论文引入了 `issue.yml`。

[论文的构建摘要][pipeline]记录了各阶段实际执行的操作。

| 阶段 | 执行内容 |
| --- | --- |
| PARSE | `author-index` 为四位作者匹配两家单位。`composable-markdown` 和 `csv-table` 组合原稿，`cross-references` 解析七处交叉引用。[`article-resources`][register] 登记本次排版需要的图片和字体。 |
| Pre-render 与 Transform | `local-images` 检查两幅图，为其中一幅补充尺寸。Transform 规则导出文章信息、插入四个标题并设置列宽。`transform::running-title` 记录本次构建的默认标题。 |
| Write 与 Layout | `write::figure-alt` 为两幅图保留替代文字，`write::article-table` 设置一张表的样式，`layout::article-page` 排版作者署名和侧栏，在页眉放置期刊标志，在页脚显示 `short-title`。 |
| Post-render | `print-styles` 排版正文、代码、公式和参考文献。`embed-fonts` 嵌入六个字体文件。 |
| PUBLISH | [`check-links`][release] 检查 20 个内部链接。发布后，`build-notes` 校验已保存的 DOCX，将其 SHA-256 写入 `.pipeline.md` 摘要。 |

插件生成的 Markdown 摘要省去了本地路径。Typeast 的标准 [`.build.json` 报告](../reference/build-report)则在 `renderer.transform`、`renderer.write` 和 `renderer.layout` 下分别记录渲染规则的执行结果。

### 恢复快照时需要哪些文件

`article-resources` 在 `post-parse` 阶段用 `ctx.view.select("Div.article")` 查找文章，按需登记期刊标志、链接图标和 ORCID 图标。只有 `post-render` 队列包含 `embed-fonts` 时，才会登记六个字体文件。使用 `draft` 配置或传入 `--skip-hook embed-fonts` 时，快照会省去这些字体。

在其他目录恢复[完整快照](../reference/python-api#restore-parse)时，安装插件，复制 `pyproject.toml` 和快照列出的资源，保留相对路径。正文和表格数据已保存在快照中，无需复制 Markdown 源稿。如果标志或字体发生变化，Typeast 会发出警告，并用当前文件渲染。

## 在本地构建

<!-- @include: @/.vitepress/article.inc#versions -->

使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本。以下命令用固定提交和锁文件复现示例环境。生成 DOCX 无需安装 Word。

```sh
<!-- @include: @/.vitepress/article.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/paper/index.md
uv run --locked typeast publish manuscript/brief/index.md
uv run --locked python tools/verify.py
```

打开 `output/paper/MocoExtendProblem.docx` 和 `output/brief/GridPaths.docx` 查看结果。`preview/` 中的成品保持原样。

### 快速检查改动

```sh
uv run --locked typeast parse manuscript/paper/index.md
uv run --locked typeast inspect pipeline manuscript/paper/index.md --final
```

`parse` 在解析、执行 post-parse Hook 和校验参数后结束。`inspect pipeline --final` 还会运行 pre-render Hook、Transform 和延迟回调，预览 Write 和 Layout 的匹配结果，不生成 DOCX。需要成品时可以直接运行 `publish`。

### 改一行数据

验收原稿后，在 `manuscript/brief/counts.csv` 末尾追加 `5,10,252`，单独渲染一份草稿。

```sh
uv run --locked typeast render manuscript/brief/index.md --profile draft -o output/brief/changed.docx
```

表 1 现在有五行数据，表 2 仍有两行，四个内部链接的目标保持不变。再次验收原稿前，删掉刚添加的那一行。

### 导出 PDF

在装有桌面版 Word 的 Windows 上，用 `word` 可选依赖和 `pdf` 配置运行 [`export-pdf`](../builtins/export-pdf)。

```sh
uv run --locked --extra word typeast publish manuscript/paper/index.md --profile pdf
```

## 扩展示例

在工作区中查看插件随包提供的中文帮助。

```sh
uv run --locked typeast inspect parsers csv-table --lang zh-CN
uv run --locked typeast inspect hooks article-resources --lang zh-CN
uv run --locked typeast inspect renderer transform::data-table --lang zh-CN
uv run --locked typeast inspect renderer write::article-table --lang zh-CN
uv run --locked typeast inspect renderer layout::article-page --lang zh-CN
```

接入新的数据格式时，让解析器输出 Pandoc `Table` 并保留 `data-table` 类，就能复用列宽和边框规则。继续阅读[编写插件](../extending/plugin-tutorial)、[Python API](../reference/python-api)和[示例仓库][examples]。

<!-- @include: @/.vitepress/article.inc#links -->
