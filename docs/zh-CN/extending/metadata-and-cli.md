# 元数据与命令行参数

解析器、规则和生命周期 Hook 均可通过 `ctx.meta` 读取只读的 `Metadata` 视图。按数据归属选择存放位置。

| 扩展需要的数据 | 作者填写的位置 | 扩展读取方式 |
| --- | --- | --- |
| 多个扩展共享的文档内容 | `title` | `ctx.meta.get("title")` |
| 单个扩展专用的配置 | `params.transform.reading-note.label` | `ctx.meta.param("label", "Note")` |
| 从外层作用域继承的共享值 | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## 声明有类型的命令行选项（`CliOption`）

在解析器、Transform、Write、Layout 或 Hook 的装饰器上传入 `cli={...}`。每个长选项写入对应扩展的 `params` 命名空间。

```python
from typeast import CliOption, renderer


@renderer.transform(
    "Div.reading-note", name="reading-note", when="leave",
    cli={"--note-label": CliOption("label", metavar="TEXT", help="Default note label")},
)
def label_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.node["c"][1].insert(0, heading)
```

在 `Plugin.install(engine)` 中用 `engine.register(label_note)` 注册规则。`plugin` 和 `combined` 模板中的 `add_label` 已占用同一规则名和选项名。试用本例时，将注册列表中的 `add_label` 换成 `label_note`，其余回调保持不变。本例只接受非空字符串。

这里的 `CliOption("label")` 将 `--note-label` 映射到 `params.transform.reading-note.label`。可在 `manuscript/main.md` 中试用下面的配置和两条笔记。

```markdown
---
title: 阅读记录
params:
  transform:
    reading-note:
      label: 回顾
provide:
  reading:
    label: 笔记
---

::: {.reading-note}
概括文章的主要论点。
:::

::: {.reading-note label="提问"}
哪些假设发生了变化？
:::
```

第一条笔记默认显示**回顾**。下面两条 `publish` 命令都能将它改为**讨论**。第二条保留局部设置的**提问**。去掉 `params` 并省略命令行覆盖值，第一条就会使用继承的**笔记**。

```sh
typeast publish manuscript/main.md --note-label 讨论
typeast publish manuscript/main.md --set params.transform.reading-note.label=讨论
typeast inspect renderer transform::reading-note --json
```

在 Python API 中通过 `overrides` 传入相同结构：

```python
from typeast.workspace import publish

publish(
    "manuscript/main.md",
    overrides={"params": {"transform": {"reading-note": {"label": "讨论"}}}},
)
```

## 取值与合并规则

### 命名空间与优先级 {#rule-names}

- 支持 `params.parser.NAME`、`params.transform.NAME`、`params.write.NAME`、`params.layout.NAME` 与 `params.hook.NAME`。三个规则阶段各有独立的命名空间，六个 Hook 阶段共享一个。
- 规则名默认取函数名。不同插件在同一阶段使用相同的 `name` 会触发 `duplicate_rule`，即使它们声明了不同的 CLI 选项。用 `name="guide-note"` 等明确的名称避免冲突。
- 在查询和 JSON 中，`transform::reading-note` 表示 Renderer 的完整标识。装饰器写 `name="reading-note"`，YAML 和 `--set` 仍使用 `params.transform.reading-note.label`。
- 入口遵循[工作区合并优先级](../guide/workspace-and-config#配置合并优先级)。`--set` 与扩展选项按书写顺序合并，同一叶子字段以后者为准。省略选项不会写入默认值。
- **局部覆盖**只影响当前实例。子文稿元数据和 Div 属性优先于入口默认值，局部 `params.<类别>.<名称>` 优先于简写。非字符串类型写在开头的 [`.typeast-params` 块](../builtins/composable-markdown)中。

### 读取 `ctx.meta`

- `ctx.meta` 是普通字段的只读快照，支持 `ctx.meta["author"]["name"]` 等访问方式，不含 `build`、`classes`、`docx`、`include`、`params`、`parser`、`profiles`、`provide` 和 `typeast`。整篇文档 Hook 读取入口字段。要向后续阶段传递修改，可在 `@hook.pre_parse` 中返回 `Template`，或在 AST Hook 中修改 `ctx.ast`。
- `param(key, default=None)` 与 `inject(key, *, default)` 均支持点号路径，仅在键缺失时使用默认值，保留显式 `null`、`false`、`0` 和 `""`。注入的映射为只读，列表转为元组。

### 校验与 Hook 调度

- 显式 `--set` 或 Python `overrides` 须指向已注册的扩展。例如规则不存在时，`params.transform.missing.label` 会触发 `unknown_transform`。显式覆盖已注册但未选中的 Renderer 时，RENDER 和 `inspect pipeline --final` 会报告 `unused_override`，`field` 给出参数路径。单独执行 `parse` 尚未到达此检查。共享 YAML 预设可以包含其他工作区的默认值。
- 给 Hook 传参不会将它加入队列。请在入口配置队列，或用 `--set` 覆盖队列。显式给未调度的 Hook 传参会在解析前触发 `inactive_hook`，包括用 `--skip-hook NAME` 跳过该 Hook 的情况。

### 类型转换与选项冲突

`CliOption` 支持 `str`（默认，保留 `"0123456"` 等前导零）、`int`、`float` 和 `bool`（需显式 `true`/`false`），并支持 `choices=(...)` 与嵌套键（如 `CliOption("style.weight", type=int, choices=(400, 700))`）。

- 长选项名需符合 `--[a-z][a-z0-9-]*`。布尔值必须显式传入 `true` 或 `false`，不区分大小写。浮点数必须为有限值，`choices` 中每个值的类型都要与声明一致。命令行传值不合法会触发 `invalid_option`。
- 扩展内部仍须校验业务约束，因为 YAML 和 Python 传参不经过 CLI 转换。
- 长选项名在全局注册表中必须唯一，不能与核心选项冲突。可通过 `typeast publish --help --config pyproject.toml` 或 `typeast inspect <分类> <名称> --json` 查看。

## 文档输入提供器（`@input_provider`） {#input-providers}

`--input PROVIDER[::SELECTOR]` 选择本次构建的内容来源。省略时使用 [`filesystem`](../builtins/filesystem)。[`git`](../builtins/git-review) 需要提交选择值，读取指定提交时不要求启用审阅。下面的第一条发布命令安排 `git-review` 比较两次提交。最后一条发布当前工作树，跳过审阅。

```sh
typeast inspect inputs
typeast parse manuscript/main.md --input filesystem
typeast parse manuscript/main.md --input git::HEAD
typeast publish manuscript/main.md --input git::HEAD --set 'build.pre-publish=[git-review]' --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

### 读取一份已归档的定稿

Git 历史版本可直接使用内置的 [`git` 提供器](../builtins/git-review)。假设另一份定稿存放在 Git 之外的 `editions/approved/`，归档后保持不变。它与宿主使用相同的相对路径 `pyproject.toml` 和 `manuscript/main.md`。插件代码放在宿主的 `src/edition_plugin/__init__.py`。归档前将下面的声明加入 `pyproject.toml`。

```toml
[[tool.typeast.plugins]]
factory = "edition_plugin::Plugin"
path = "src"
```

工作区按第一个 `::` 将 `edition::approved` 拆成提供器名和选择值。选择值内的 `:` 和后续 `::` 都会保留。调用时，`original.provider` 已经是 `"edition"`，`selector` 为 `"approved"`。单独传提供器名时，`selector` 为 `None`。提供器负责验证选择值，并用上下文管理器保证选定文件在构建期间可读。下面的 Hook 还可以单独渲染定稿并统计大小。

```python
from contextlib import contextmanager
from typeast import BuildInput, hook, input_provider


@input_provider("edition")
@contextmanager
def edition(original: BuildInput, selector: str | None):
    if selector != "approved":
        raise ValueError("Unknown edition")
    root = original.root / "editions" / selector
    yield original.relocate(root).pin(selector)


@hook.pre_publish("measure-edition", read_only=True)
def measure_edition(ctx):
    previous = ctx.render_bytes(input="edition::approved", profile=ctx.profile, role="reference")
    ctx.report["previous_bytes"] = len(previous)
    return ctx.data


class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(edition, measure_edition)
```

运行 `typeast render manuscript/main.md --input edition::approved` 可渲染定稿。要发布当前原稿并统计定稿大小，在当前入口的 `build.pre-publish` 队列中安排 `measure-edition`，运行 `typeast publish manuscript/main.md`。报告中会记录 `previous_bytes`。

### 输入的生命周期和版本标识

如上例所示，插件可通过一次 `engine.register(...)` 同时注册输入提供器和 Hook。`WorkspaceEngine` 用宿主插件的选项注册提供器。独立的 `RenderEngine` 和 `RenderPipeline` 只接收渲染相关扩展。运行 `typeast inspect inputs` 可列出宿主的提供器，无需打开输入。

- 宿主工作区（`ctx.input.original`）提供插件代码和输出路径的基准目录。各版本分别提供原稿、资源、构建配置和渲染插件选项。
- 主构建与嵌套渲染共用一份宿主提供器注册表。例如，发布的版本即使没有声明 `edition`，或配置了其他归档目录，`ctx.render_bytes(input="edition::approved")` 仍会使用宿主的 `edition`。每次调用独立打开和关闭输入。
- 用 `finally` 释放临时资源。即使提供器捕获了构建异常，工作区也会保留原始失败。如果清理也失败，原始错误排在前面，写文件和 JSON 编码错误同样适用。清理诊断用 `extension` 标明提供器，用 `input` 标明实际输入。请分别测试原地读取和重定位后的输入。还应测试操作已完成、清理失败的情况。核对 `parse -o` 的 JSON 结果中的 `output`，以及 `inspect pipeline --json` 的 `coverage.executed` 和 `warnings`。
- 在 `pre-publish` 中，`ctx.render_bytes(...)` 执行一次仅到 `post-render` 的隔离渲染，继承覆盖值与跳过列表，不写文件与报告。省略 `input` 时读取宿主文件，即使外层构建已切换目录。可传 `role`（如 `"baseline"`）在诊断中标明用途。
- 完整快照保留提供器和重新打开输入所需的选择值。只有调用 `pin` 的提供器才声明版本标识。恢复时重新打开该来源，若与声明的版本不同，报告 `input_mismatch`。详见[解析快照](../reference/python-api#restore-parse)。

### 选择路径和版本

| 提供器返回值 | 内容位置 | 恢复时的行为 |
| --- | --- | --- |
| `yield original` | 原目录 | 读取当前资源，例如 `filesystem` |
| `yield original.relocate(root)` | 指定目录 | 重新选择目录并读取当前资源，适用于持续编辑的副本 |
| `yield original.pin(version)` | 原目录 | 使用原选择值重新打开，核对版本，例如由外部工具管理的只读目录 |
| `yield original.relocate(root).pin(commit, selector=commit)` | 指定目录 | 用固定提交代替可能移动的 `HEAD`，再核对版本 |

`relocate` 和 `pin` 都返回新的 `BuildInput`，可交换调用顺序。`is_relocated` 只反映目录是否改变。`pin` 要求非空版本标识和可用于重开的选择值，默认沿用请求值。没有版本保证时直接保留 `identity=None`。只有提供器能保证定稿不可变时，才可像上例一样把定稿名用作版本标识。
