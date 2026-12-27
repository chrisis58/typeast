# 图、表和公式的编号引用

[English](numbered-references.md) · **简体中文**

在入口的 `build.post-parse` 队列启用 `numbered-references`。给图、表或公式指定唯一的 Pandoc ID，用 `[](#energy)` 自动填入引用文字，或用 `[能量关系](#energy)` 保留自己写的文字。ID 只需符合读取器的语法，无需特定前缀。

```markdown
---
lang: zh-CN
build:
  post-parse: [numbered-references]
---

实验装置见[](#setup)，耗时见[](#runs)。能量关系见[](#energy)。

![实验装置](assets/setup.png){#setup width=10cm}

| 组别 | 耗时（秒） |
| ---- | ---------: |
| A    |          8 |

: 实验耗时 {#runs}

<div id="energy">

$$
E = mc^2
$$

</div>
```

这三处链接依次显示为“图 1”“表 1”和“式 1”。图、表、公式按正文出现顺序各自从 1 编号。入口的 `lang` 设为 `zh` 或 `zh-CN` 等中文语言标签时使用中文。默认显示“Figure 1”“Table 1”和“Equation 1”。调整章节顺序后重新构建即可更新引用文字。

## Hook 如何识别目标

| 写法 | Pandoc 结构 |
| --- | --- |
| `![实验装置](setup.png){#setup}` | ID 属于 `Figure`，其中的图片不会再次编号。也支持单独带 ID 的 `Image`，如 `![](setup.png){#setup}`。 |
| 在 Markdown 表格后写 `: 实验耗时 {#runs}` | ID 属于 `Table`。没有表题时可写 `: {#runs}`。HTML 表格可以直接写 `<table id="runs">`。 |
| 用 `<div id="energy">` 包住独立公式 | `Div` 中只有一个段落节点 `Para` 或 `Plain`，其唯一内容为 `Math(DisplayMath)`。多行的 `aligned` 或 `cases` 仍可组成一个公式。 |

公式**推荐使用 HTML Div**。起止标签与公式之间各留一个空行，VS Code 内置 Markdown 预览就能显示公式并隐藏标签。下面的 Pandoc 围栏 Div 生成相同的 AST。对同一个目标任选一种写法即可。

```markdown
::: {#energy}

$$
E = mc^2
$$

:::
```

`.equation` 可省略。带有其他类名、绑定了 `renderer` 或 `layout` 的 Div，以及包含行内公式、附加文字或多条公式的 Div，都不会被识别为公式。没有 ID 的对象不参与编号。Hook 忽略 HTML 注释，图片替代文字、题注、表格内容和公式源码均留给渲染器处理。

## 链接与检查

- Hook 在[组合](compose.zh-CN.md)完成后读取全文，允许先引用后定义和跨章节引用。重复组合同一模板时，沿用解析器为各个实例分配的 ID 和局部链接。
- 只有指向已识别对象的空文本内部链接才会自动补字。自定义链接文字保留原格式。指向标题、其他已有锚点或外部文件的链接保持原意。
- `typeast check manuscript/main.md` 会检查目标 ID 重复、空文本内部链接找不到 ID 等问题。带文字的普通链接也可以指向后续渲染器生成的锚点。
- Hook 报告中的 `targets` 按类型统计目标数量，`links` 记录匹配的链接数，`filled` 记录补入文字的链接数。`RenderEngine.expand()` 在此 Hook 执行前返回。

## 渲染器如何使用编号

Hook 提供正文链接的编号。[默认 Markdown 渲染器](markdown.zh-CN.md)保留原有题注和公式布局。如需在目标旁排印相同编号，自定义渲染器可读取全文索引。

```python
records = ctx.meta.inject("numbered-references", default=())
by_id = {item["id"]: item for item in records}
energy = by_id["energy"]  # kind = "equation", number = 1
```

记录只读，按目标出现顺序排列。请将 `provide.numbered-references` 留给该 Hook。ID 作为记录的值保存，包含点号也能正常使用。生成的引用为普通 Pandoc 链接，文字在构建时确定。Word 域、对齐方式和题注样式均由渲染器决定。
