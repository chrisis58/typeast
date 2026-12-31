# 正文写作与多文件组合

用普通 Pandoc Markdown 编写正文、公式、脚注、表格与相对路径图片，再按需加入 `.compose` 组合链接、自动编号、文献引用或语义类名。

## 单文件写作

可以直接从标题和正文写起，frontmatter 可省略：

```markdown
# 系统架构说明

正文支持**加粗**和行内公式 $E = mc^2$。

![架构图](assets/diagram.png)
```

- **相对路径**：图片与本地附件均相对于所在 Markdown 文件解析；图片（含脚注图片）自动嵌入 DOCX，本地附件链接按实际输出目录自动重算。
- **SVG 插图**：在 `build.pre-render` 启用 [`svg-rasterize`](/zh-CN/builtins/svg-rasterize)，构建时将本地 `.svg` 转为高清 PNG 嵌入，源文件保持不变。

## 用 `.compose` 组合章节

将 `[标题](路径.md){.compose}` 独立成段（前后留空行）：

```markdown
[引言](chapters/intro.md){.compose #opening}

下一章介绍系统设计。

[系统设计](chapters/design.md){.compose}

[实验结果](chapters/results.md){.compose}
```

- **重排与嵌套**：移动一行即可调整章节顺序；支持多层嵌套组合，自动检测循环引用。
- **跨文件定义**：Pandoc 联合读取组合后的 Markdown，跨文件脚注与参考链接定义无缝生效。
- **重复引入与单章预览**：重复引入同一文件时自动去重锚点并改写局部链接（不同文件间的显式 ID 需保持唯一）。独立章节可用 `typeast render manuscript/chapters/design.md -o output/design-preview.docx` 快速预览。

链接上只写 `.compose` 和可选 `#id`，放在文档顶层或 Div 内；实际标题写在子文件中。详见[组合链接](/zh-CN/builtins/compose)。

## 图、表与公式自动编号引用 {#numbered-references}

为目标加上 Pandoc ID，并在 `build.post-parse` 启用 [`numbered-references`](/zh-CN/builtins/numbered-references)。空文本链接 `[](#energy)` 自动补全为“图 1”“表 1”“式 1”，需要自定义文字时写 `[能量关系](#energy)`：

```markdown
---
lang: zh-CN
build:
  post-parse: [numbered-references]
---

实验装置见[](#setup)，耗时见[](#runs)。能量关系见[](#energy)。

![实验装置](assets/setup.png){#setup}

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

- 按阅读顺序分别为图、表、公式编号并补全空链接（题注、公式和自定义链接文字保持原样），无需特定 ID 前缀。
- 在 VS Code 中推荐用 `<div id="energy">` 并在起止标签与 `$$ ... $$` 之间留空行（与 `::: {#energy}` 等价）；每个容器只放一个独立公式。

## 文献引用与自动排序

DOCX 转换阶段自动运行 Pandoc `--citeproc`。在 `manuscript/defaults.yml` 或入口 frontmatter 声明文献库与可选 CSL 样式，正文用 `[@key]` 引用：

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- 路径以入口目录为基准（即使配置来自共享 YAML）；省略 `csl` 时使用 Pandoc 默认样式。
- **自定义引用规则**：可在 `post-parse` Hook 或 `@renderer.transform("Cite")` 中实现额外校验或改写。

## 复杂 HTML 表格（`<table>`）

需要 `rowspan`、`colspan` 或百分比列宽时，直接编写 HTML `<table>` 块：

```html
<table>
  <colgroup>
    <col style="width: 25%" />
    <col style="width: 75%" />
  </colgroup>
  <thead>
    <tr><th>字段</th><th>说明</th></tr>
  </thead>
  <tbody>
    <tr>
      <td rowspan="2">表头</td>
      <td>单元格内继续支持 <strong>Markdown</strong>、公式 $x + y$ 与文献引用。</td>
    </tr>
    <tr>
      <td>支持 <code>rowspan</code>、<code>colspan</code> 与百分比列宽。</td>
    </tr>
  </tbody>
</table>
```

渲染前会自动将 HTML `<table>` 转为原生 Pandoc `Table`，同时保留单元格内的 Markdown、公式、脚注、引用与相对路径图片。

## 分页控制与中英文混排

- **短内容块同页（`::: keep-together`）**：请求 Word 将短提示块、列表或“图 + 说明”尽量保持在同一页（超过整页高度仍可能分页）：

```markdown
::: keep-together
**局部说明**

这段标题与说明文字会尽量保持在同一页中。
:::
```

- **中英文空格整理（`blank-compact`）**：在 `build.post-parse` 加入 `blank-compact`，移除紧邻汉字与中文标点的多余空格，保留英文词间空格、公式、代码与源文件原貌。详见 [`blank-compact`](/zh-CN/builtins/blank-compact)。

## 用类名选择内容

如果项目为 `.callout` 定义了提示框样式，就可以用下面的围栏 Div 标记一段提醒。`#tip` 是这段内容的标识，`.note` 和 `.callout` 是类名。

````markdown
::: {#tip .note .callout level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

发布前请核对交叉引用与附件链接。

:::
````

把简单字符串写在 Div 属性上，例如 `level="warning"`。布尔值、数字、列表和映射写入开头的 `{.yaml .typeast-params}` 代码块。未匹配的类名会保留在文档结构中。详见 [Composable Markdown](/zh-CN/builtins/composable-markdown)。要为类名定义排版规则，参见[渲染器](../extending/renderer)。
