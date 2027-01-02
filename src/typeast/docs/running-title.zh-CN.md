# 页眉标题

[English](running-title.md) · **简体中文**

`transform::running-title` 是一条在离开 `:root` 时执行的 Transform 规则。它依次查找 `header-title`、`title`、首个一级标题。没有一级标题时使用首个标题，再回退到去掉扩展名的入口文件名。选出的标题保存在本次构建的 `ctx.state["typeast.title"]` 中。

查找每个字段时，规则先读取 `params.transform.running-title` 下的同名参数，缺省时再读文档字段。它接受非空白字符串和数字，跳过布尔值和结构化数据，并将连续的空格、制表符和换行归并为一个空格。如果文档的 `header-title` 是字符串，规则还会原地整理该字段的空白。

内置规则使用 `when="leave"`，可读取遍历标题时所做的修改。`defer` 登记的修改执行得更晚。自定义规则默认使用 `when="enter"`，在访问子节点前运行。类型检查器可从装饰器的 `Literal` 标注读取这两个选项。

执行 `typeast inspect renderer transform::running-title --json` 查看已注册的选择器与插件来源。名称唯一时可省略类型前缀。CLI JSON 的 `schema_version` 为 `3`，`detail.identifier` 始终包含类型前缀。在构建报告中，用同一标识读取 `renderer.definitions["transform::running-title"]`，查看 `renderer.transform` 中对应的调用。

```markdown
---
docx:
  page-size: A4
  margin-cm: 2.5
classes: [page-layout]
header-title: 观测记录
header:
  right: {title: true}
---

# 三个样地的观测记录
```

[页面布局规则](layout.zh-CN.md)优先读取节导出的 `header-title`。要让每章有自己的标题，在每章的前置元数据中写入 `classes: [chapter, section]` 和 `title`。[内置 Transform](section.zh-CN.md) 标记逻辑节，下面的规则导出标题。

```python
from typeast import TransformContext, renderer, toolkit

@renderer.transform(".chapter")
def chapter_title(ctx: TransformContext) -> None:
    title = toolkit.text(ctx.meta["title"], "title", nonempty=True)
    ctx.section.export("header-title", title.strip())
```

这里用 `toolkit.text` 校验章节的 `title`，允许文本和数字，拒绝空白字符串和布尔值。若要从 Pandoc 标题中提取文字，可像内置规则那样对标题的行内节点调用 `toolkit.plain`。

在插件的 `install` 中调用 `engine.register(chapter_title)`。同一节重复导出同一个键会报错。原稿语法和多文件组合见 [Composable Markdown 解析器](composable-markdown.zh-CN.md)。

## 选择状态的存放位置

- 整篇共用的回退标题放在 `ctx.state`。每次构建都会重置。
- 同一章的 Transform、延迟回调、Write 和 Layout 可共用该 Div 的 `ctx.local`。移动原节点会保留状态。新包装节点、替换对象和 `deepcopy` 副本都从空字典开始，即使 ID 相同。
- 供节内其他布局使用的标题通过 `ctx.section.export` 导出。引擎根据最终树中保留的节点收集导出值。已经登记的回调仍会执行，但移除节点的导出值不会自动交给替换对象。

用 `typeast inspect pipeline manuscript/main.md --final --explain "Div.chapter" --json` 检查章节及其分节标记。该命令执行 AST 回调，查询结果不包含局部状态或节导出值。
