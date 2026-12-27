# 正文写作与多文件组合

Typeast 基于 Pandoc Markdown，让作者在日常写作时使用标准 Markdown，同时通过简洁的约定支持多文件装配、自定义块绑定、复杂 HTML 表格以及 Word 分页控制。

## 单文件写作

每份文稿默认由 [Markdown 解析器](/zh-CN/builtins/markdown-parser)读取，再由 [Markdown 渲染器](/zh-CN/builtins/markdown)传递正文。解析器参考页提供原稿与 AST 的对照示例。下面的单文件可以直接构建。

```markdown
---
title: 系统架构说明
---

# 系统架构说明

正文支持 **加粗**、行内公式 $E = mc^2$ 以及相对路径图片 `![架构图](assets/diagram.png)`。
```

- 图片和附件路径相对于声明它的 Markdown 文件解析。
- 导出时，本地附件链接会自动重算为相对于目标 DOCX 的路径（包括 `-o` 和 `--keep-intermediate`），附件源文件原地不动。
- 图片直接嵌入 DOCX。在 `build.pre-render` 启用 [`svg-rasterize`](/zh-CN/builtins/svg-rasterize) 后，本地 `.svg` 插图会在构建时自动转为高清 PNG 嵌入。

## 在 Markdown 中组合章节

默认解析器 `markdown` 会在 `[标题](路径.md){.compose}` 所在位置插入子模板。每条组合链接独立成段，段落之间留空行。入口文件可以省略 frontmatter。

```markdown
[引言](chapters/intro.md){.compose #opening}

下一章介绍系统设计。

[系统设计](chapters/design.md){.compose}

[实验结果](chapters/results.md){.compose}
```

- 使用相对于当前文件的 `.md` 路径，可用 `#id` 为本次引用命名。子模板可以继续组合章节，引擎会检测循环引用。
- 普通链接和列表保留原意。组合链接可放在文档顶层或布局 Div 内，放在行内或列表项中会报错。
- **跨文件脚注与引用定义**：入口与各层 Markdown 模板会交给 Pandoc 联合读取，在一个文件中定义的引用链接或脚注（如 `[fig]: plot.png`）可在另一文件中直接引用。
- **重复引用与锚点去重**：同一子模板被多次引用时，首次出现保留显式锚点（如 `#intro`），后续实例自动为冲突锚点加部件前缀（如 `#part-chapter-2--intro`）并更新内部链接；不同模板间若存在重复全局 ID 则报错并指出两处来源。
- **子章节可独立预览**：每个章节本身仍是合法模板，可直接运行 `uv run typeast publish manuscript/chapters/design.md --profile draft` 快速预览单章。

完整规则见内置文档 [组合链接](/zh-CN/builtins/compose)。

## 引用图、表和公式 {#numbered-references}

给每个对象取一个稳定的 ID，例如 `energy`。按需启用 [`numbered-references` Hook](/zh-CN/builtins/numbered-references)，由它根据组合后的 Pandoc AST 判断类型。把公式移到另一章后重新构建，`[](#energy)` 会随之更新。需要保留自己的链接文字时可写 `[能量关系](#energy)`。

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

使用 VS Code 写作时，公式推荐用 HTML Div。起止标签与公式之间各留一个空行。Pandoc 围栏 Div（`::: {#energy}` … `:::`）生成相同结果。容器内只放一个独立公式即可，`.equation` 可省略。

三处链接依次显示为“图 1”“表 1”和“式 1”。渲染器可以使用同一套编号排版题注和公式。默认 Markdown 渲染器保留原稿中的题注和公式。

## 在正文中绑定自定义渲染器

通过 Pandoc 围栏 Div 的 `renderer="..."` 属性在正文任意位置调用已注册渲染器：

````markdown
::: {#tip .note renderer="callout" level="warning"}

```{.yaml .typeast-params}
tags: [important, review]
collapsible: true
```

发布前请核对交叉引用与附件链接。

:::
````

- 简单文本参数可直接写成 Div 属性；布尔值、数字、列表和嵌套映射写在首个 `{.yaml .typeast-params}` 代码块中。
- 嵌套绑定遵循由内向外的执行顺序。
- 只有 `renderer` 属性触发分派；普通类名与靠后的 YAML 代码块保持为普通正文。

局部 profile、子树 `provide` 与 `typeast.context.source` 的写法见 [Markdown 渲染器](/zh-CN/builtins/markdown)。

## 短内容块尽量同页（`keep-together`）

用 `::: keep-together` 围栏包围短段落、列表、图片、公式或小表格，请求 Word 尽量将整块留在同一页：

```markdown
::: keep-together
**局部说明**

这段标题与说明文字会尽量保持在同一页中。
:::
```

- 所有模板默认支持，无需额外 frontmatter 或插件配置。
- 嵌套围栏时，外层使用更多冒号（如 `::::`）。
- 完整保留原有字体、缩进、编号与标题样式，仅施加 Word 的段内不分页与与下段同页约束，并在块尾断开与后文的绑定。
- 适用于短提示块或“图 + 说明”组合；内容超过一整页，或遇到显式分页符、分节和章标题另起一页规则时仍可能分页。普通 Markdown 预览不会模拟 Word 分页效果。

## HTML 表格输入（`<table>`）

遇到合并单元格或需要精确列宽百分比的复杂表格时，可直接在 Markdown 中书写 HTML `<table>`：

```html
<table>
  <colgroup>
    <col style="width: 25%" />
    <col style="width: 75%" />
  </colgroup>
  <thead>
    <tr>
      <th>字段</th>
      <th>说明</th>
    </tr>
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

Typeast 会在渲染器分派前将 HTML `<table>` 转为原生 Pandoc `Table` 块，保留单元格内的 Markdown、引用、公式、脚注、链接与相对图片；代码块中的 HTML 示例保持原样。

## 文献引用与自动排序

Typeast 在生成 DOCX 时内置执行 Pandoc `--citeproc`。在入口 frontmatter（或 `manuscript/defaults.yml`）中声明文献库与样式文件，即可在正文用 `[@key]` 引用：

```yaml
bibliography: references.bib
csl: style.csl
link-citations: true
```

- **类 LaTeX 自动排序与编号**：选用著者-年制 CSL 自动按作者排序，或换用顺序编码制 CSL（如 IEEE、GB/T 7714）按首次引用顺序自动编号（`[1], [2]`）；调整章节顺序时正文引用与文末参考文献自动重排，也可通过 `--profile` 切换期刊样式。
- **超越 CSL 的插件扩展**：遇到机构定制需求（如中英文文献分组排序、缺失/未引用条目严格校验或自定义引用样式）时，可在 `@post_parse` Hook 中处理 AST 里的 `Cite` 节点，并配合自定义 `@renderer` 控制参考文献输出。

## 中英文混排空格整理（`blank-compact`）

中英文混排文稿可在 `build.post-parse` 中启用 [`blank-compact`](/zh-CN/builtins/blank-compact)：

```yaml
build:
  post-parse: [blank-compact]
```

它会在统一解析后的 Pandoc AST 中删除紧邻汉字与中文专用标点的普通空格（覆盖正文与标准 `keywords` 元数据），同时保留英文词间空格、行内公式、代码、链接目标以及原始 Markdown 源文件。
