# 正文写作与多文件组合

日常写作只需标准 Pandoc Markdown——自然支持公式、脚注、表格与相对路径图片；需要多文件装配、自动编号、参考文献或自定义块时，再按需启用轻量约定即可。

## 单文件写作

开箱即用，无需多余样板：

```markdown
---
title: 系统架构说明
---

# 系统架构说明

正文支持 **加粗**、行内公式 $E = mc^2$ 以及相对路径图片 `![架构图](assets/diagram.png)`。
```

- **相对路径省心解析**：图片与本地附件均相对于所在 Markdown 文件解析；图片（包括脚注中的图片）自动嵌入 DOCX，本地附件链接按实际输出位置自动重算。
- **矢量 SVG 无损插图**：在 `build.pre-render` 启用 [`svg-rasterize`](/zh-CN/builtins/svg-rasterize)，构建时自动将本地 `.svg` 转为高清 PNG 嵌入，源文件保持不变。

## 用 `.compose` 组合章节

将 `[标题](路径.md){.compose}` 独立成段（前后留空行），即可拼装多章节文稿：

```markdown
[引言](chapters/intro.md){.compose #opening}

下一章介绍系统设计。

[系统设计](chapters/design.md){.compose}

[实验结果](chapters/results.md){.compose}
```

- **调整章节顺序**只需移动一行。支持多层嵌套组合，解析时会检测循环引用。
- **跨文件脚注与链接定义**：Pandoc 联合读取组合后的 Markdown，跨文件引用脚注或参考链接定义无缝生效。
- **重复引用去重与单章预览**：同一模板多次引用时自动为冲突锚点去重；每个子章节本身仍是合法入口，可随时 `typeast publish manuscript/chapters/design.md --profile draft` 快速预览。

将每个 `.compose` 链接单独成段，放在文档顶层或文档级 Div 内。列表项和行内不支持引入。完整规则见[组合链接](/zh-CN/builtins/compose)。

## 图、表与公式自动编号引用 {#numbered-references}

给对象写上简洁的 Pandoc ID，并在 `build.post-parse` 启用 [`numbered-references`](/zh-CN/builtins/numbered-references)。空链接文本 `[](#energy)` 自动填入“图 1”“表 1”“式 1”，需要自定义文字时写 `[能量关系](#energy)`：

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

- 无需特定 ID 前缀，调换章节顺序后重新构建即自动重排全部编号。
- 在 VS Code 中编写独立公式推荐用 `<div id="energy">` 并在起止标签与 `$$ ... $$` 之间留空行（Pandoc 围栏 Div `::: {#energy}` 生成相同 AST）；每个容器内仅放一个独立公式。

## 文献引用与自动排序

Typeast 内置运行 Pandoc `--citeproc`。在 `manuscript/defaults.yml` 或入口 frontmatter 声明文献库与样式，正文用 `[@key]` 引用：

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- **在 Word 中获得类 LaTeX 的参考文献体验**：更换 `csl` 即可在著者-年制与顺序编码制（`[1], [2]`，如 IEEE、GB/T 7714）之间切换，也支持按 `--profile` 切换。
- **自定义引用规则**。可在 `post-parse` 中分析全文引用，或用 `@renderer.transform("Cite")` 处理各个引用节点。

## 复杂 HTML 表格（`<table>`）

遇到合并单元格或精确列宽百分比时，直接在 Markdown 中书写 HTML `<table>`：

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
      <td>完整支持 <code>rowspan</code>、<code>colspan</code> 与百分比列宽。</td>
    </tr>
  </tbody>
</table>
```

Typeast 会在渲染前将 HTML `<table>` 转为原生 Pandoc `Table` 块，保留单元格内的 Markdown、公式、脚注、引用与相对路径图片。

## 分页控制与中英文混排

- **短内容块同页（`::: keep-together`）**：包裹短提示块、列表或“图 + 说明”，请求 Word 尽量留在同一页，且不破坏原有字体与样式：

```markdown
::: keep-together
**局部说明**

这段标题与说明文字会尽量保持在同一页中。
:::
```

- **中英文空格整理（`blank-compact`）**：启用 `post-parse: [blank-compact]` 自动移除紧邻汉字与中文标点的多余空格，保留英文词间空格、公式、代码与源文件原貌。详见 [`blank-compact`](/zh-CN/builtins/blank-compact)。

## 用类名选择内容

在 Pandoc 围栏 Div 上标注类名。工作区插件可以用 `Div.callout` 选择以下内容，或用 `.callout Para` 选择其中的段落。

````markdown
::: {#tip .note .callout level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

发布前请核对交叉引用与附件链接。

:::
````

简单字符串可以直接写在 Div 上。布尔值、数字、列表和映射可以写入开头的 `{.yaml .typeast-params}` 代码块。类名没有匹配的规则时，仍按普通 Markdown 转换。语法见 [Composable Markdown](/zh-CN/builtins/composable-markdown)，优先级和调用顺序见[渲染器](../extending/renderer)。
