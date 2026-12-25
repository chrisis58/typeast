# 组合解析器 composable-markdown

[English](compose.md) · **简体中文**

在模板 frontmatter 中选择 `parser: composable-markdown`，按链接顺序组装文档。默认使用 `renderer: markdown` 处理组装后的内容，也可以显式选择其他内容渲染器。

```markdown
---
parser: composable-markdown
---

- [Introduction](intro.md)
- [Results](results.md)
```

每个列表项只放一个指向 Markdown 模板的相对链接。路径从当前模板所在目录解析。链接文字仅帮助阅读清单，标题写在子模板里。子模板保留自己的渲染器与参数。构建队列只读取入口合并默认配置和 profile 后的 `build`。子模板独立构建时才使用自己的队列。可以嵌套组合模板，避免循环引用。

用独立的 `::: {layout="page-layout"}` 容器包围清单，支持嵌套和局部参数。展开后保留绑定，详见 [Layout](layout.zh-CN.md)。

在组合模板的 frontmatter 里声明 `provide: {theme: {ink: blue}}` 后，后代可以调用 `ctx.inject("theme.ink", default="black")`。入口选择的 profile 也可覆盖 `provide`。展开时，中间组合模板的声明按从外到内的顺序保存在对应分支的 `typeast.context.providers` 中。此字段由组合解析器生成，手写模板使用 `provide` 即可。若某层以 `null` 替换整个映射，更深层重新提供映射时不会恢复原有字段，重复引用同一叶模板不会串用配置。回放展开稿或把它嵌入另一份组合模板时保留这些作用域。普通局部参数只属于声明它的模板。

展开后，每个叶模板成为绑定 `renderer` 的 Div。第一个 `{.yaml .typeast-params}` 代码块携带局部参数和 `typeast.context.source`。入口选中某个 profile 时，子模板可以覆盖同名的局部参数。具体示例见[局部 profile 与来源路径](markdown.zh-CN.md#局部-profile-与来源路径)。

## 分节

嵌套的 `composable-markdown` 只展开清单。引擎在展开后的 Renderer 树中逐分支确定所属节。`section=True` 的 Renderer 与其后代共享一节，未被覆盖的叶子各自建立连续节。模板引用多次时各实例的数据互相独立。详见[分节与分页](layout.zh-CN.md#renderer-分节与分页)。

## 解析范围与回放

`pre-parse` 队列先处理入口清单，每个队列项接收并返回一个 `Template`。随后组合解析器递归加载子模板并检查循环引用。使用默认 Renderer 的嵌套组合清单与普通 Markdown 叶模板一起交给 Pandoc 联合读取，脚注和链接定义可跨文件使用。其他 Parser 生成的子树独立解析，跨文件定义需留在同一次联合读取中。所有子树合并后，`post-parse` 处理完整 AST。

展开稿保存解析后的绑定。回放使用 `markdown` 解析器，跳过已经执行过的源码和 AST 队列。用 `typeast inspect pipeline 入口.md` 查看解析器和各模板的来源。构建报告的 `parsers` 数组记录实际调用，组合解析的 `report.sources` 为此次组装的输入数，重复引用分别计数。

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
