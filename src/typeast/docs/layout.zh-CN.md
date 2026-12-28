# Layout 区域排版

[English](layout.md) · **简体中文**

`page-layout` 规则匹配 `.page-layout`。在前置元数据里添加类名即可应用于整个文件。通过[组合链接](compose.zh-CN.md)插入这个文件时，选择器仍然匹配。

```markdown
---
classes: [page-layout]
header:
  text: Example
page-numbering:
  format: upperRoman
  start: 1
---
```

规则通过 `ctx.meta` 读取普通字段，用 `ctx.meta.param(key, default)` 读取专用参数。例如 `params.layout.page-layout.header` 提供默认值，Div 参数块里的局部 `header` 可以覆盖它。需要后代继承的值使用 `ctx.meta.inject(key, default=...)`。

只想影响部分内容时，把类名写在围栏 Div 上。在该 Div 内可以直接放段落和组合链接。

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
---

[Cover](cover.md){.compose}

::: page-layout

```{.yaml .typeast-params}
header:
  left: Example
  right: {title: true}
page-numbering:
  format: decimal
  start: 1
```

[First](one.md){.compose}

[Next](two.md){.compose}

:::
````

## 内置 page-layout

`header.style` 可以搭配一种内容模式。`text` 指定固定文字，`heading` 使用 1–9 级 Word STYLEREF 域，`left` 和 `right` 用制表位对齐左右内容，需要设置纸张宽度和左右页边距。任一侧可以写 `{title: true}`，规则先读取 `ctx.exports["header-title"]`，再回退到[文档标题](running-title.zh-CN.md)。

`page-numbering` 的 `format` 可取 `decimal`、`upperRoman` 或 `lowerRoman`。可选的正整数 `start` 在首次进入作用域时生效，后续物理节连续编号。`page-defaults` 规则匹配 `:root` 并读取 `docx` 下的文档默认值。被组合文稿可用局部 `docx.header-style` 和 `docx.page-numbering` 覆盖对应设置。

## 写入范围与冲突

从 `typeast` 导入 `LayoutTarget` 声明标准写入范围。只改页眉样式时用 `writes=LayoutTarget.HEADER_STYLE`，同时生成页脚与页码时用 `writes=(LayoutTarget.FOOTER, LayoutTarget.PAGE_NUMBERING)`。

| `LayoutTarget` 成员 | 路径 | 写入范围 |
| --- | --- | --- |
| `HEADER` | `header` | 整个页眉 |
| `HEADER_CONTENT` | `header.content` | 页眉文字、图片和域等内容 |
| `HEADER_STYLE` | `header.style` | 页眉样式 |
| `FOOTER` | `footer` | 整个页脚 |
| `FOOTER_CONTENT` | `footer.content` | 页脚文字、图片和域等内容 |
| `FOOTER_STYLE` | `footer.style` | 页脚样式 |
| `PAGE_NUMBERING` | `page-numbering` | 页码格式和起始值 |
| `PAGE_SIZE` | `page-size` | 纸张尺寸和方向 |
| `PAGE_MARGINS` | `page-margins` | 页边距 |
| `COLUMNS` | `columns` | 分栏 |

扩展可混用枚举和自定义字符串，例如 `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")`。路径区分大小写，用点分隔，每段由字母、数字、下划线或连字符组成。独立功能建议用包名作前缀。如果实际修改的是页眉内容，应声明 `HEADER_CONTENT` 或其子路径，确保能与其他页眉写入者检测冲突。

`writes` 可以是根据局部参数计算目标的纯函数。预检和实际构建可能分别调用它。枚举与同值字符串等价，重复路径只保留一次。

同一作用域链中，写入相同区域或其父子路径会触发 `layout_conflict`。例如 `header` 与 `header.style` 冲突，`header.content` 与 `header.style` 可以组合。兄弟作用域互不影响。`page-layout` 按配置声明 `header.content`、`header.style`、`footer` 和 `page-numbering`。不声明 `writes` 的回调无法参与静态冲突检查。这个约定不限制原生对象的访问权限。

`typeast inspect rules page-layout` 显示声明的写入路径或 `dynamic`。用 `typeast inspect pipeline entry.md --explain .page-layout --json` 检查预检命中情况和布局写入目标。

## 分节与分页

布局选择器可以匹配 `:root` 或文档级 Div。Div 只能嵌套在其他 Div 内。匹配到的 Div 默认形成连续节。`section=True` 在两侧请求新页，也可用 `page_break="before"`、`"after"`、`"all"` 或 `"none"` 明确指定。相邻请求合用一个边界，文档首尾不会因此额外分页。

引擎先执行 Write 规则，再确定 Word 的物理节。每一节内，Layout 规则由外向内执行，每个匹配的作用域执行一次。子节点可建立嵌套的节，随后正文恢复外层作用域。多条布局规则匹配同一 Div 时共用分节边界。

## 读取节数据

```python
from typeast import LayoutTarget, layout, transform

@transform("Div.chapter")
def label(ctx):
    ctx.section.export("label", ctx.meta.get("title", ctx.path.stem))

@layout("Div.chapter", section=True, writes=LayoutTarget.HEADER)
def chapter_header(ctx):
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["label"]
    ctx.report["section"] = ctx.section_index
```

在插件内调用 `engine.register(label, chapter_header)`，章节文件写 `classes: [chapter]`。两条规则可独立替换。

- Transform 通过 `ctx.section.export(key, value)` 或 `ctx.section.export(mapping)` 提交 JSON 值。数据跟随保留下来的节点归入最近的节。同一节内重复导出同名键会报错。延迟回调开始前，导出窗口已关闭。
- Layout 通过 `ctx.exports` 读取只读快照，列表会转成元组。`ctx.is_first` 标识首次进入作用域，`ctx.section_index` 是从零开始的物理节序号。
- 直接修改 python-docx 的 `ctx.section` 和 `ctx.document`，返回 `None` 并保持节的数量与顺序。修改继承的页眉页脚前先断开与前一节的链接。
- `validate(params)` 校验参数，`style_keys(params)` 请求样式依赖，两者在规划时执行。规则还支持声明 `styles`、`summary`、`docs` 和 `cli`。

## 构建报告

`rules` 数组记录每次 Transform 和 Write 调用，`layouts` 数组按匹配的作用域汇总 Layout 调用。记录包含来源文件、物理节序号、回调总耗时和非空的逐节报告。物理节 `i` 对应的逻辑节 ID 用 `record.get("section_ids", {}).get(str(i), i)` 读取。失败记录还包含 `failed_section` 和 `error`。

如果 Transform 调整了容器或类名，用 `typeast inspect pipeline entry.md --final --explain .page-layout --json` 检查最终 AST。查询会执行 AST 回调和布局参数检查，`layouts` 列出规划的作用域及写入目标，实际物理节在生成 DOCX 后确定。Layout 可以读取同一节点上 Transform 和 Write 留下的 `ctx.local`。同一节点上的 Layout 跨物理节调用时共用这个字典。移动节点后，祖先与所属节按新位置确定。
