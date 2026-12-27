# Markdown 正文

[English](markdown.md) · **简体中文**

省略 `renderer` 时默认使用 `markdown`。正文支持标题、段落、列表、表格和行内格式。排版由文档样式配置决定。

在 frontmatter 中加入 `include: typeast::presets/review.yml` 即可引入可选的 `review` 配置。其他已启用的插件也可以随包提供 YAML。`包名::presets/book.yml` 引入完整映射，`包名::presets/book.yml::params.renderer` 只选择一个子树。后面的列表整体替换先前的列表。

```markdown
---
renderer: markdown
---

# Introduction

A paragraph with **emphasis**.
```

内置解析器 `markdown` 用 Pandoc 读取正文，渲染器 `markdown` 传递已解析的块。图片路径相对于所在模板。展开后的 AST 以入口为基准保留相对路径。渲染前，引擎将正文中的本地图片路径统一解析为编码后的绝对路径，包括传给内置 `markdown` 渲染器的图片。

正文开头的 Pandoc 标题块可补充缺失的文档字段。例如，第一行写 `% 一份*简短*的报告`，下一行写 `% 作者`，即可提供标题和作者。工作区、frontmatter、profile 和本次运行中显式配置的字段优先。Typeast 控制字段写在 frontmatter 中。

## 组合多个文件

将 `[引言](chapters/intro.md){.compose}` 独立成段，前后留空行。默认解析器在该处插入子模板，可以穿插正文或放进布局 Div。普通链接和链接列表保持原样。可用 `{.compose #intro}` 指定实例 ID。详见[组合链接](compose.zh-CN.md)。

## 图、表和公式的 ID

在 Markdown 图片后添加 `{#setup}`，在表格后写 `: 实验结果 {#runs}`。独立公式推荐用 `<div id="energy">` 和 `</div>` 包住，公式上下各留一个空行。也可用 Pandoc 的 `::: {#energy}` 围栏。详见[图、表和公式的编号引用](numbered-references.zh-CN.md)，包括两种公式写法以及无需特定 ID 前缀或类名的 `[](#energy)` 引用。

## 部件输出

内置 `markdown` 在有所属节时用 `ctx.section.export("header-title", title)` 提供页眉标题，供 [page-layout](layout.zh-CN.md) 使用。作为无节容器时跳过写入。依次取非空文本或数值型的 `header-title`、`title`、渲染后的首个一级标题、其他首个标题和源文件名。列表或映射形式的标题仍交给 Pandoc 处理。其他 Renderer 各自约定输出。

## 在正文里指定渲染器

例如，已注册 `callout` 时可直接写一个 Pandoc Div。

```markdown
::: {#tip .note renderer="callout" kind="warning"}

这里是提示内容。

:::
```

无需额外的部件声明。引擎先处理内层绑定，再把结果交给外层和所在部件的渲染器。`ctx.blocks` 是 Div 内的块，`ctx.meta.param("kind")` 以字符串读取 `kind` 属性。引擎消费 `renderer`，保留 ID、类名及其他属性。只有 `renderer` 的容器会被渲染结果替换。普通正文里的类名不会触发分派。

### 列表、布尔值和嵌套参数

简单文本直接写在 Div 属性中。复杂参数优先使用 `{.yaml .typeast-params}` 代码块，放在显式绑定了 `renderer` 的 Div 内，作为第一个直接子块。下面的 `callout` 是示例扩展，使用前需注册。

````markdown
::: {renderer="callout" level="warning"}

```{.yaml .typeast-params}
tags: [important, warning]
icon:
  name: alert
  size: 16
collapsible: true
```

这里是提示内容。

:::
````

渲染器通过 `ctx.meta.param("level")` 等调用读取 `level`、`tags`、`icon` 和 `collapsible`。`ctx.blocks` 只收到提示内容。嵌套 Div 各自读取自己的参数，不会修改文档元数据。

渲染器可以用 `ctx.meta.get("title")` 读取文档字段，用 `ctx.meta.param("level")` 读取专用参数。例如 `note` 的默认级别写在 `params.renderer.note.level`。Div 或子模板的局部字段可覆盖本次调用的默认值，局部显式声明的 `params.renderer.note.level` 优先级更高。

> **只有入口的有效 `build` 配置参与构建。** 在 Div 属性或 `typeast-params` 参数块中设置 `build` 下的任何选项，都不会改变 hook 队列、输出路径或文件只读状态。例如，要启用 `svg-rasterize`，请在入口 Markdown 的 YAML frontmatter 中设置 `build: {pre-render: [svg-rasterize]}`。

- `.yaml` 供编辑器识别语言，`.typeast-params` 供引擎识别参数块。简写 `typeast-params` 也可作为代码围栏的语言标记。
- 普通 YAML 代码块、位置靠后的代码块，以及未显式绑定渲染器的 Div 内的代码块都保留为正文。
- YAML 顶层须为映射，各层键名使用字符串。键名不能重复，顶层键也不能与 Div 属性重名。参数块不支持 YAML 别名。
- Div 属性值始终是文本。需要布尔值时写在参数块中，例如 `collapsible: true`。编号等需要保留原始写法的值请加引号。

用 `typeast inspect renderers` 查看已注册的名称。`typeast check 入口.md` 会检查绑定和参数块格式。

### 子树共享参数

````markdown
:::: {renderer="panel"}

```{.yaml .typeast-params}
provide:
  theme: {ink: blue}
```

::: {renderer="note"}
提示文字
:::

::::
````

示例假设已注册 `panel` 和 `note`。两个渲染器调用 `ctx.meta.inject("theme.ink", default="black")` 都会得到 `"blue"`。外部的兄弟节点不受影响。子级可以在自己的参数块中声明 `provide`，只覆盖需要更改的字段。`provide` 不进入 `ctx.meta`。路径缺失才使用必填的 `default`，空值和 `false` 会保留。共享映射只读，列表按元组返回。

### 局部 profile 与来源路径

入口声明 `profiles: {draft: {}}` 后，使用 `--profile draft` 选择草稿。下面的绑定会把 `level` 改为 `info`，保留 `icon.name` 并将 `icon.size` 改为整数 12。列表整体替换。其他绑定可以省略 `draft`。

````markdown
::: {renderer="callout" level="warning"}

```{.yaml .typeast-params}
icon: {name: alert, size: 16}
profiles:
  draft:
    level: info
    icon: {size: 12}
typeast:
  context:
    source: chapters/note.md
```

提示正文

:::
````

子模板 frontmatter 也可提供同名 `profiles.draft`。每个实例只合并自己的参数，局部 `build` 始终忽略。局部 profile 不能选择解析器或渲染器、加载 include 或嵌套 profile。参数文本按字面保留，包括 Markdown 标记。引擎保留 YAML 数字、布尔、列表、映射和空值的类型。

`typeast.context.source` 可省略，用于给 `ctx.path` 和相对图片、链接指定来源。上例资源相对 `chapters/` 解析，不会读取 `note.md`。嵌套绑定默认继承父级来源，另行指定时相对于父级来源所在目录。这个字段由引擎消费，渲染器通过 `ctx.path` 读取结果。
