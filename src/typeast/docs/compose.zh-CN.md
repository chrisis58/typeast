# 在 Markdown 中组合文件

[English](compose.md) · **简体中文**

默认的 [Markdown 解析器](markdown-parser.zh-CN.md)会在每个 `.compose` 链接的位置插入子模板。正文、标题和章节可以交替出现。链接文字只方便阅读源文件，实际标题写在子模板里。

```markdown
# 年度报告

[引言](chapters/intro.md){.compose #opening}

下一章介绍主要结果。

[结果](chapters/results.md){.compose}
```

- 每条组合链接独立成段，与前后正文或其他链接用空行隔开。行内、列表项、引用块和表格单元格中不能插入组合链接。
- 使用相对于当前文件的 `.md` 路径，不能带 URL 协议、查询参数或片段。花括号内可用 `#id` 为实例指定唯一标识。
- 普通链接 `[引言](chapters/intro.md)` 仍可点击。普通链接列表保留列表样式。代码示例中的链接不会加载模板。
- 迁移旧章节清单时，删除解析器声明和列表标记，在每条链接后加 `{.compose}`，再用空行隔开。

子模板可以继续组合文件。出现循环引用时，错误信息会给出路径链。子模板保留自己的渲染器与参数。构建队列只读取入口合并默认配置和 profile 后的 `build`。子模板独立构建时才使用自己的队列。

子模板的 Pandoc 标题块和文档元数据仅在当前实例中生效。章节的渲染器可通过 `ctx.meta.get("title")` 读取本章标题，整篇文档的标题仍取自入口。子模板在同一布局中组合多个文件时，组合链接的 `#part` 仍可作为跳转目标。

用 `::: {layout="page-layout"}` 容器包围正文与组合链接，展开后保留嵌套[布局绑定](layout.zh-CN.md)。

在组合模板的 frontmatter 里声明 `provide: {theme: {ink: blue}}` 后，后代可以调用 `ctx.meta.inject("theme.ink", default="black")`。入口选择的 profile 也可覆盖 `provide`。展开时，中间组合模板的声明按从外到内的顺序保存在对应分支的 `typeast.context.providers` 中。此字段由 Markdown 解析器生成，手写模板使用 `provide` 即可。若某层以 `null` 替换整个映射，更深层重新提供映射时不会恢复原有字段，重复引用同一叶模板不会串用配置。导出 Markdown 或嵌入其他组合模板时保留这些作用域。普通局部参数只属于声明它的模板。

展开后，每个叶模板成为绑定 `renderer` 的 Div。第一个 `{.yaml .typeast-params}` 代码块携带局部参数和 `typeast.context.source`。入口选中某个 profile 时，子模板可以覆盖同名的局部参数。具体示例见[局部 profile 与来源路径](markdown.zh-CN.md#局部-profile-与来源路径)。

## 分节

嵌套组合链接在原位置展开。引擎在展开后的 Renderer 树中逐分支确定所属节。`section=True` 的 Renderer 与其后代共享一节，未被覆盖的叶子各自建立连续节。模板引用多次时各实例的数据互相独立。详见[分节与分页](layout.zh-CN.md#renderer-分节与分页)。

## 依赖图与 Markdown 导出

入口先经过 `pre-parse`，再由 Parser 发现引用。每条 `.compose` 链接按正文顺序建立一条有向边。引用当前路径上的文件会报告完整环路。再次引用已完成分析的文件时，复用源文件和它的依赖关系，为每次插入创建独立绑定。

所有 Markdown 实例交由 Pandoc 联合解析，链接和脚注可以使用同一次读取中其他文件的定义。其他 Parser 独立生成子树。各子树插入原来的链接位置后，入口的 `post-parse` 队列针对完整 AST 执行一次。

`expanded_markdown()` 在 AST Hook 执行前导出组装后的 Markdown，保留待执行队列和局部绑定。导出文件是普通原稿，构建时采用当前默认配置、profile 和显式覆盖值。

`typeast inspect pipeline 入口.md` 列出加载的模板和按顺序插入的部件。构建报告的 `parsers` 数组记录实际调用，`report.sources` 统计叶模板实例，重复引用分别计数。

## 自定义清单

```python
from typeast import parser, template_alias
from typeast.builtins import assemble

@parser("chapters", summary="按固定顺序组合两章。")
def chapters(ctx):
    return assemble(ctx, ["intro.md", "results.md"])

book = template_alias("book", parser="chapters")
```

在插件的 `install(engine)` 中调用 `engine.register(chapters, book)` 后，可选用 `parser: chapters` 或 `renderer: book`。`assemble(ctx, children)` 接受相对当前模板的路径或动态生成的 `Template`，返回 Pandoc JSON 文档。自定义解析器也可以直接使用 `ctx.load_template("intro.md")` 加载子模板，再调用 `ctx.parse(child)` 得到其 AST。需要保留子模板的 Renderer、参数、来源路径和布局时，使用 `assemble`。
