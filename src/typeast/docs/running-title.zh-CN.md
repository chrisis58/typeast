# 页眉标题

[English](running-title.md) · **简体中文**

`running-title` 是一条在离开 `:root` 时执行的 Transform 规则。它依次查找 `header-title`、`title`、首个一级标题。没有一级标题时使用首个标题，再回退到去掉扩展名的入口文件名。结构化元数据保持原样，默认标题保存在本次构建的 `ctx.state["typeast.title"]`。

```markdown
---
classes: [page-layout]
header-title: 观测记录
header:
  right: {title: true}
---

# 三个样地的观测记录
```

[页面布局规则](layout.zh-CN.md)优先读取节导出的 `header-title`。要让每章有自己的标题，可以在插件中注册下面两条规则，在章节的前置元数据中写入 `classes: [chapter]` 和 `title`。

```python
from typeast import layout, transform

@transform("Div.chapter")
def chapter_title(ctx):
    ctx.section.export("header-title", ctx.meta["title"])

@layout("Div.chapter", section=True)
def chapter_page(ctx):
    pass
```

在插件的 `install` 中调用 `engine.register(chapter_title, chapter_page)`。同一节重复导出同一个键会报错。原稿语法和多文件组合见 [Composable Markdown 解析器](composable-markdown.zh-CN.md)。
