# 元数据与命令行参数

这套接口随 `0.2.0a4` 开发版引入。运行示例前请确认项目环境安装了包含这些接口的 Typeast 构建。

Parser、Renderer、Layout 和六个阶段的 Hook 都通过 `ctx.meta` 读取 `Metadata` 视图。选择参数位置时，先看它表达的是文档内容、扩展自己的设置，还是需要向下传递的共享值。

| 需要的值 | 作者填写的位置 | 扩展的读取方式 |
| --- | --- | --- |
| 多个扩展都会使用的标题 | `title` | `ctx.meta.get("title")` |
| 某个渲染器专用的标签 | `params.renderer.reading-note.label` | `ctx.meta.param("label", "Note")` |
| 从外层模板继承的主题色 | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## 声明命令行选项

在 `combined` 工作区模板的 `src/` 下找到 `renderers.py`。下面的简化示例在正文前添加普通段落，模板里的实现还会套用 Word 样式。

```python
from typeast import CliOption, renderer

@renderer("reading-note", cli={
    "--note-label": CliOption("label", metavar="TEXT", help="Default note label"),
})
def render_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    return [heading, *ctx.blocks]
```

在 `Plugin.install(engine)` 中调用 `engine.register(render_note)`。引擎根据装饰器类别和扩展名确定写入位置。`CliOption` 只填写相对键名，每个长选项接收一个值。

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

第一条笔记默认显示**回顾**，用下面任一发布命令都会显示**讨论**。第二条始终显示**提问**。去掉专用参数后，第一条会采用从上层继承的**笔记**。

```sh
typeast publish manuscript/main.md --note-label 讨论
typeast publish manuscript/main.md --set params.renderer.reading-note.label=讨论
typeast inspect renderers reading-note --json
```

在 Python 中，通过普通映射表达相同的构建选项。

```python
from typeast.workspace import publish

publish("manuscript/main.md", overrides={
    "params": {"renderer": {"reading-note": {"label": "讨论"}}},
})
```

## 取值规则

- 四类命名空间为 `params.parser.NAME`、`params.renderer.NAME`、`params.layout.NAME` 和 `params.hook.NAME`。名为 `markdown` 的解析器与渲染器可以分别配置。所有 Hook 阶段共享一个注册表。模板别名使用解析后的解析器和渲染器名称。
- 入口遵循[工作区合并顺序](../guide/workspace-and-config)。先叠加选中的 profile，再应用本次运行的覆盖值。`--set` 与扩展声明的选项按命令行顺序合并，同一个叶子字段最后一次赋值生效。未传入的选项不会写入默认值。
- 子模板或 Div 中直接写出的局部字段可以覆盖入口默认值，且只影响本次调用。局部显式声明的 `params.<类别>.<名称>` 优先于局部简写。有类型的值可以放在开头的 [`.typeast-params` 块](../builtins/markdown)中。需要向后代传递值时使用 `provide`。
- `ctx.meta` 是当前节点普通字段的只读快照。嵌套字段可用 `ctx.meta["author"]["name"]` 读取。`build`、`docx`、`profiles`、`params` 和 `provide` 等控制字段不在普通字段中。整篇文档的 Hook 看到的是入口。源码 Hook 可修改 `ctx.template`，AST Hook 可修改 `ctx.ast`，修改结果对后续阶段可见。
- `param(key, default=None)` 与 `inject(key, *, default)` 均接受点路径。仅在键缺失时使用默认值。显式的 `null`、`false`、零和空值均保留。普通字段和专用参数返回独立的值。注入的映射只读，列表会转成元组。同一文件沿不同组合路径引用时，可以继承不同的共享值。
- 通过 `--set` 或 Python `overrides` 显式指定扩展时，名称必须已在对应类别中注册。Typeast 在第一个源码 Hook 运行前检查名称。例如，`--set params.renderer.markdwon.label=Note` 会在 `params.renderer.markdwon` 报告 `unknown_renderer`。已注册的渲染器或布局可在绑定前接收默认值。若 `pre-render` 结束后显式覆盖的目标仍未绑定，构建日志会提示警告并继续执行。共享 YAML 预设和 frontmatter 可为当前工作区未安装的扩展保留默认值。所有来源都要符合命名空间的结构要求。

- 给 Hook 传参不会自动调度它。显式为未调度的 Hook 传入覆盖值会在解析前报错。共享 YAML 可以为未启用的 Hook 预设值。`--skip-hook NAME` 从本次构建的队列中移除指定 Hook，也会处理追加的发布步骤。

### 类型与冲突

`@parser`、`@renderer`、`@layout` 和六种 Hook 装饰器均支持 `cli=`。例如 `CliOption("style.weight", type=int, choices=(400, 700))` 对应一个嵌套的整数参数。支持 `str`（默认）、`int`、`float` 和 `bool`。布尔值须显式传入 `true` 或 `false`。`0123456` 这样的字符串会保留前导零。`--set` 将值解析为 YAML，形似数字或布尔值的字符串需要在值内加引号。

CLI 声明只转换对应选项的值。扩展仍需校验从 YAML 和 Python 传入的业务参数。长选项名在整个注册表中唯一，重名或占用核心选项都会导致注册失败。使用 `typeast publish --help --config pyproject.toml` 和 `typeast inspect hooks git-review --json` 可查看映射。

## 单独选择文档输入

内置的 `git` 输入提供器负责打开某次提交。[Git 审阅 Hook](../builtins/git-review) 自行声明 `--diff-base` 和 `--diff-deletions`。即使没有调度审阅，也可以检查或渲染某个提交中的文档。

```sh
typeast inspect inputs
typeast check manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

其他输入源可以注册上下文管理器。示例假设 `editions/approved/` 下有另一份内容，入口和 TOML 文件的相对路径与当前工作区一致。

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

# In Plugin.install(engine)
# engine.register(edition, measure_edition)
```

选中的目录提供正文、配置和插件选项。每个插件工厂和本地导入路径都必须已在当前工作区启用。Typeast 从原工作区加载插件代码，并以原工作区为发布路径基准。临时输入在本次操作结束后释放。

在 `pre-publish` 中，`ctx.input` 描述当前输入，`ctx.input.original` 描述原工作区。`ctx.render_bytes` 独立渲染到 `post-render`，沿用本次运行的覆盖值和跳过的 Hook，不写入文档或报告，也不会再次发布。可以传入 [profile 选择函数](../reference/python-api)，根据另一份入口中已有的名称选择配置。`ctx.state` 只在同一次构建中、同一发布前 Hook 的多次调用之间共享。
