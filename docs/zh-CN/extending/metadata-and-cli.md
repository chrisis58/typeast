# 元数据与命令行参数

每个解析器、渲染器、布局和生命周期 Hook 都会在 `ctx.meta` 收到只读的 `Metadata` 视图。按数据的归属选择写入和读取位置：

| 扩展需要的数据 | 作者填写的位置 | 扩展读取方式 |
| --- | --- | --- |
| 多个扩展共享的文档内容 | `title` | `ctx.meta.get("title")` |
| 单个扩展专用的配置 | `params.renderer.reading-note.label` | `ctx.meta.param("label", "Note")` |
| 从外层作用域继承的共享值 | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## 声明有类型的命令行选项（`CliOption`）

在 `@parser`、`@renderer`、`@layout` 或任意 Hook 装饰器上传入 `cli={...}`，即可声明长选项并直接映射到该扩展的 `params` 命名空间：

```python
from typeast import CliOption, renderer


@renderer(
    "reading-note",
    cli={"--note-label": CliOption("label", metavar="TEXT", help="Default note label")},
)
def render_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    return [heading, *ctx.blocks]
```

在 `Plugin.install(engine)` 中通过 `engine.register(render_note)` 注册。每个 `CliOption` 只需填写相对 `params.<类别>.<名称>` 的键路径：

```markdown
---
title: 阅读记录
params:
  renderer:
    reading-note:
      label: 回顾
provide:
  reading:
    label: 笔记
---

::: {renderer="reading-note"}
概括文章的主要论点。
:::

::: {renderer="reading-note" label="提问"}
哪些假设发生了变化？
:::
```

第一条笔记默认显示**回顾**，使用下面任一命令则显示**讨论**；第二条始终显示**提问**。去掉专用 `params` 后，第一条自动回退到继承的**笔记**：

```sh
typeast publish manuscript/main.md --note-label 讨论
typeast publish manuscript/main.md --set params.renderer.reading-note.label=讨论
typeast inspect renderers reading-note --json
```

在 Python API 中通过 `overrides` 传入相同结构：

```python
from typeast.workspace import publish

publish(
    "manuscript/main.md",
    overrides={"params": {"renderer": {"reading-note": {"label": "讨论"}}}},
)
```

## 取值与合并规则

### 命名空间与优先级

- **四类命名空间**：`params.parser.NAME`、`params.renderer.NAME`、`params.layout.NAME` 与 `params.hook.NAME`。同名解析器与渲染器（如 `markdown`）彼此独立；六个 Hook 阶段共享同一注册表；模板别名沿用解析后的目标名称。
- **合并顺序**：入口遵循[工作区合并优先级](../guide/workspace-and-config#配置合并优先级)。命令行中的 `--set` 与扩展选项按书写顺序合并（同一叶子字段后者覆盖前者；未传选项不写入默认值）。
- **局部覆盖**：子模板或 Div 上直接写的局部属性覆盖当前实例的入口默认值；局部显式 `params.<类别>.<名称>` 优先于局部简写。非字符串类型写在开头的 [`.typeast-params` 块](../builtins/markdown)中。

### 读取 `ctx.meta`

- `ctx.meta` 是当前节点普通字段的只读快照（支持 `ctx.meta["author"]["name"]`），不含控制字段（`build`、`docx`、`profiles`、`params`、`provide`）。整篇文档 Hook 看到的是入口；在 `@pre_parse` 修改 `ctx.template` 或在 AST Hook 修改 `ctx.ast` 可传递至后续阶段。
- `param(key, default=None)` 与 `inject(key, *, default)` 均支持点号路径，仅在键缺失时使用默认值，保留显式 `null`、`false`、`0` 和 `""`。注入的映射为只读，列表转为元组。

### 校验与 Hook 调度

- **严格校验显式覆盖**：通过 `--set` 或 Python `overrides` 指定的扩展必须已注册（例如拼错为 `params.renderer.markdwon` 会在解析前报 `unknown_renderer`）。若 `pre-render` 后被覆盖的渲染器或布局仍未绑定，构建会记录警告并继续。共享 YAML 预设可安全保留当前工作区未安装扩展的默认值。
- **传参不自动调度 Hook**：为未调度的 Hook 传参会在解析前报错；单次跳过某 Hook 使用 `--skip-hook NAME`。

### 类型转换与选项冲突

`CliOption` 支持 `str`（默认，保留 `"0123456"` 等前导零）、`int`、`float` 和 `bool`（需显式 `true`/`false`），并支持 `choices=(...)` 与嵌套键（如 `CliOption("style.weight", type=int, choices=(400, 700))`）。

- 扩展内部仍须校验业务约束，因为 YAML 和 Python 传参不经过 CLI 转换。
- 长选项名在全局注册表中必须唯一，不能与核心选项冲突。可通过 `typeast publish --help --config pyproject.toml` 或 `typeast inspect <分类> <名称> --json` 查看。

## 文档输入提供器（`@input_provider`）

内容选择（`--input PROVIDER:SELECTOR`）与发布 Hook 解耦。例如内置 `git` 提供器让你无需启用 [`git-review`](../builtins/git-review) 也能直接检查、渲染或对比任意提交：

```sh
typeast inspect inputs
typeast check manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

用 `@input_provider` 注册上下文管理器即可接入自定义内容源（如归档版本目录）：

```python
from contextlib import contextmanager
from typeast import BuildInput, input_provider, pre_publish


@input_provider("edition")
@contextmanager
def edition(original: BuildInput, selector: str):
    if selector != "approved":
        raise ValueError("Unknown edition")
    root = original.root / "editions" / selector
    yield original.relocate(root, provider="edition", identity=selector)


@pre_publish("measure-edition", read_only=True)
def measure_edition(ctx):
    previous = ctx.render_bytes(input="edition:approved", profile=ctx.profile)
    ctx.report["previous_bytes"] = len(previous)
    return ctx.data

# 在 Plugin.install(engine) 中：
# engine.register(edition, measure_edition)
```

核心保证：

- 选定目录提供正文、配置和插件选项，但插件代码加载与发布目标路径始终以受信任的宿主工作区（`ctx.input.original`）为准。
- 在 `pre-publish` 中，`ctx.render_bytes(...)` 执行一次仅到 `post-render` 的隔离渲染（继承本次覆盖值与跳过列表，不写文件与报告，也不重入发布）。如果对比版本的 profile 名称可能不同，可传入 [profile 选择函数](../reference/python-api#workspace-expansion)。
