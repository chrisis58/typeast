# 在 Markdown 中组合文件

[English](compose.md) · **简体中文**

默认的 [Composable Markdown 解析器](composable-markdown.zh-CN.md)会在每个 `.compose` 链接的位置插入子模板。正文、标题和章节可以交替出现。链接文字只方便阅读源文件，实际标题写在子模板里。

```markdown
# 年度报告

[引言](chapters/intro.md){.compose #opening}

下一章介绍主要结果。

[结果](chapters/results.md){.compose}
```

- 每条组合链接独立成段，与前后正文或其他链接用空行隔开。行内、列表项、引用块和表格单元格中不能插入组合链接。
- 使用相对于当前文件的 `.md` 路径，不能带 URL 协议、查询参数或片段。花括号内只能写 `.compose` 和可选的实例标识 `#id`。其他类名和属性可写在外层 Div 上，也可在子文稿中设置 `classes`。
- 普通链接 `[引言](chapters/intro.md)` 仍可点击。普通链接列表保留列表样式。代码示例中的链接不会加载模板。

重复插入同一文件时，请给各次插入指定不同的实例 ID。解析器会同步改写重复的锚点和每份副本中指向这些锚点的局部链接。不同文件中的显式 ID 必须唯一。参见[两个实例的示例](composable-markdown.zh-CN.md#多文件组合与-id-复用)。

子模板可以继续组合文件。构建队列以入口合并默认值与 profile 后的 `build` 为准。单独构建子模板时才执行它自己的队列。

每次插入都会生成一个 Pandoc Div。链接上的 `#opening` 指定本次插入的 ID。子文稿的 `classes: [chapter]` 将 `.chapter` 加到 Div 上，同一组规则就能同时匹配独立构建的章节和全文中的章节。规则用 `ctx.meta.get("title")` 读取本章标题，整篇文档的标题仍取自入口。

在组合文件中声明 `provide: {theme: {ink: blue}}`，后代可以调用 `ctx.meta.inject("theme.ink", default="black")`。距离更近的提供方可覆盖部分字段，显式的空值会清除该路径上的继承值。重复插入的实例各自拥有独立的作用域与局部参数，所选 profile 可以覆盖局部选项。

## 分节

用 `::: page-layout` 包围一组完整的节，可以共享[页面布局](layout.zh-CN.md)。文件边界和布局本身都不会自动分节。每章独立分节时，可在章节 frontmatter 中写 `classes: [chapter, section]`。也可以在组合位置用 [`.section`](section.zh-CN.md) 包裹未标记的章节。参见[页眉标题示例](running-title.zh-CN.md)。

## 依赖图与联合解析

入口先经过 `pre-parse`，再由解析器发现引用。每个 `.compose` 建立一条有向边。引用当前路径上的文件会报告完整环路。已完成分析的文件可以复用，插入实例各自维护状态。

所有 Markdown 实例交由 Pandoc 联合解析，链接和脚注可以使用同一次读取中其他文件的定义。其他 Parser 独立生成子树。各子树插入原来的链接位置后，入口的 `post-parse` 队列针对完整 AST 执行一次。

用 `RenderEngine.parse()` 检查组合后的 Pandoc AST。此时尚未运行入口的 `post-parse` 队列。要检查工作区中这些 Hook 执行后的结果，请运行 `typeast parse 入口.md -o output/assembled.json --json`，使用尚不存在的文件名。

`typeast inspect pipeline 入口.md` 列出加载的模板和按顺序插入的部件。构建报告的 `parsers` 数组记录实际调用，`report.sources` 统计叶模板实例，重复引用分别计数。

## 自定义清单

从 `typeast` 导入解析器契约，从 `typeast.builtins` 导入 Markdown 组合函数。组合函数使用当前解析器上下文，保留子文件的参数和路径。

```python
from typeast import ParserContext, parser
from typeast.builtins import assemble

@parser("chapters", summary="按固定顺序组合两章。")
def chapters(ctx: ParserContext) -> dict[str, object]:
    return assemble(ctx, ["intro.md", "results.md"])
```

在插件的 `install(engine)` 里调用 `engine.register(chapters)`，入口指定 `parser: chapters`。`assemble(ctx, children)` 接受相对路径或动态创建的 `Template`，保留各文稿的局部参数、类名和资源路径。只需一棵子树时，可调用 `child = ctx.load_template("intro.md")` 和 `ctx.parse(child)`。
