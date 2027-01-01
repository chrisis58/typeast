# 从零开发插件（实战）

本教程从空目录搭建 Typeast 插件。先把 Markdown 提示块渲染成带蓝色粗体标题的 Word 段落，在发布前检查正文中是否至少有两条提示，再组合多份原稿并设置动态页眉。

可以对照[插件接入点职责表](/zh-CN/extending/extension-points)阅读示例。Transform 添加标题，Write 设置段落缩进，Layout 设置页眉，`pre-publish` 检查提示数量。

全程只需 Python 3.10+ 和已安装的 Typeast，无需 Microsoft Word。

::: tip 想从现成脚手架开始？
在新目录运行 `uvx typeast init . --starter plugin --lang zh-CN` 可生成独立插件包和测试。希望用示例原稿试用插件时，选择 `--starter combined`。使用 Conda、venv 或 Poetry 时，将对应选项加在[快速开始](../guide/getting-started)中的 `init .` 命令后。下文从空目录手动搭建示例。
:::

## 第一部分：最小可用插件

在 Typeast 仓库外部新建空目录 `note-demo`。下图展示完成后的目录结构，跟随步骤逐个创建文件并保存为 UTF-8。

```text
note-demo/
├── pyproject.toml
├── verify_demo.py
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       ├── handlers.py
│       └── presets/
│           └── digest.yml
└── manuscript/
    ├── main.md
    └── chapters/
        ├── checklist.md
        └── intro.md
```

### 1. 声明插件包

新项目可使用以下 `pyproject.toml`。已有项目保留原来的打包配置，用所选的环境管理工具添加缺少的依赖即可。第 4 步将通过 `path = "src"` 直接加载 `demo_notes`。

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "typeast-demo-notes"
version = "0.1.0"
readme = {text = "用于排版阅读提示并检查发布条件的 Typeast 插件。", content-type = "text/markdown"}
requires-python = ">=3.10"
dependencies = ["typeast>=0.2.0a13.dev0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
demo_notes = ["presets/*.yml", "presets/*.yaml"]
```

### 2. 用两条规则处理提示段

将以下内容保存为 `src/demo_notes/handlers.py`。第一条规则插入标题并声明样式集。第二条规则缩进提示段的直接子段落，保留行内强调、链接和嵌套内容。

```python
from typeast import CliOption, StyleSet, StyleSpec, renderer, toolkit

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer.transform("Div.guide-note", name="guide-note", when="leave", styles=(NOTE_STYLES,),
                    summary="Add a title to each note.",
                    cli={"--guide-label": CliOption("label", help="Default note label")})
def render_note(ctx):
    fallback = ctx.meta.inject("guide.label", default="Note")
    label = toolkit.text(ctx.meta.param("label", fallback), "guide-note.label", nonempty=True)
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    body = ctx.node["c"][1]
    ctx.report["body_blocks"] = len(body)
    body.insert(0, TITLE.wrap([title]))


@renderer.write("Div.guide-note > Para", name="guide-body")
def format_body(ctx):
    from docx.shared import Pt

    ctx.native.paragraph_format.left_indent = Pt(12)
```

`ctx.node["c"][1]` 是当前 Div 的块列表。标题在另一个 Div 内，因此 `Div.guide-note > Para` 只缩进正文。详见[渲染器](./renderer)。

- `when="leave"` 表示先处理子节点。
- `TITLE.wrap([title])` 将标题段落包裹在指定 Word 样式的 Pandoc Div 中。
- `styles=(NOTE_STYLES,)` 声明样式集依赖，只要使用了 `guide-note` 就会自动激活。
- [`toolkit.text`](../reference/python-api#toolkit) 接受字符串或数字。`nonempty=True` 会拒绝空白文本，错误中包含 `guide-note.label`。
- `ctx.meta.param("label", fallback)` 读取 `params.transform.guide-note.label` 或局部标签。`ctx.meta.inject("guide.label", default="Note")` 提供共享回退值。普通字段通过 `ctx.meta.get("title")` 读取。详见[元数据与命令行参数](./metadata-and-cli)。

### 3. 注册两条规则与发布前校验

保存为 `src/demo_notes/__init__.py`。用 `from .handlers import …` 从同一个包加载规则，这样本地 `path = "src"` 和安装后的 wheel 都能找到它们。Typeast 调用 `Plugin(root, options)` 时，`root` 是配置目录，`options` 来自 `[tool.typeast.plugins.options]`。

```python
from io import BytesIO

from docx import Document
from typeast import hook

from .handlers import TITLE, format_body, render_note


class Plugin:
    def __init__(self, root, options):
        minimum = options.get("minimum", 1)
        if type(minimum) is not int or minimum < 0:
            raise ValueError("minimum must be a nonnegative integer")
        self.minimum = minimum

    def install(self, engine):
        engine.register(render_note, format_body, self.check_notes)

    @hook.pre_publish("guide-check", read_only=True, summary="Count note titles in the document body.")
    def check_notes(self, ctx):
        doc = Document(BytesIO(ctx.data))
        count = sum(p.style.name == TITLE.key for p in doc.paragraphs)
        ctx.report.update(count=count, minimum=self.minimum)
        if count < self.minimum:
            raise ValueError(f"Found {count} notes, expected at least {self.minimum}")
        return ctx.data
```

本例通过 `doc.paragraphs` 统计正文顶层段落。表格、页眉或页脚中的同样式标题不计入总数。`read_only=True` 要求返回的字节与输入完全一致。请直接返回 `ctx.data`，重新保存 DOCX 可能改变底层字节。

### 4. 配置工作区与示例文档

将以下配置追加到工作区根目录的 `pyproject.toml`。

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"

[[tool.typeast.plugins]]
factory = "demo_notes::Plugin"
path = "src"

[tool.typeast.plugins.options]
minimum = 2
```

保存为 `manuscript/chapters/checklist.md`：

```markdown
---
provide:
  guide:
    label: 阅读提示
build:
  pre-publish: [guide-check]
profiles:
  draft:
    build:
      pre-publish: []
      output-subdir: preview
---

# 发布检查清单

::: guide-note
先核对 **标题** 与目录结构。
:::

::: {.guide-note label="交付前核对"}
检查本地附件链接是否可以正常打开。
:::
```

### 5. 安装与验证

在 `note-demo` 目录中执行以下命令。使用 Poetry 时，可以先执行 `poetry install --no-root` 安装依赖，后续将 `uv run` 换成 `poetry run`。在已激活且已安装依赖的 Conda 或 venv 环境中省略 `uv run`。

```sh
uv run typeast inspect renderer transform::guide-note
uv run typeast inspect renderer write::guide-body
uv run typeast inspect styles guide.notes
uv run typeast inspect hooks guide-check
uv run typeast inspect pipeline manuscript/chapters/checklist.md --explain "Div.guide-note > Para" --json
uv run typeast parse manuscript/chapters/checklist.md
uv run typeast publish manuscript/chapters/checklist.md
```

- `output/chapters/checklist.docx` 中将出现加粗蓝色的“阅读提示”与“交付前核对”标题。
- `output/chapters/checklist.build.json` 的 `hooks.pre-publish` 下会记录 `guide-check` 及其 `{"count": 2, "minimum": 2}`。
- 运行 `uv run typeast publish manuscript/chapters/checklist.md --profile draft` 会跳过 `guide-check` 并输出到 `output/preview/chapters/checklist.docx`。

如果只需预览排版，运行 `uv run typeast render manuscript/chapters/checklist.md -o trial.docx`。这条命令会加载工作区插件，执行到 `post-render`。`guide-check` 在发布前执行，预览时会跳过它。请使用尚不存在的输出路径。

### 6. 自动化回归脚本

保存为 `verify_demo.py` 并运行 `uv run python verify_demo.py`，在临时目录中同时验证通过和拦截分支：

```python
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from docx import Document
from typeast.workspace import publish

with TemporaryDirectory() as folder:
    root = Path(folder)
    entry = Path("manuscript/chapters/checklist.md")
    output = publish(entry, output=root / "report.docx")
    doc = Document(output)
    titles = [p.text for p in doc.paragraphs if p.style.name == "Guide Note Title"]
    assert titles == ["阅读提示", "交付前核对"]
    report = json.loads(output.with_suffix(".build.json").read_bytes())
    step = report["hooks"]["pre-publish"][0]["guide-check"]
    assert step["report"] == {"count": 2, "minimum": 2}

    copytree("src/demo_notes", root / "src/demo_notes")
    (root / "pyproject.toml").write_text(
        '[tool.typeast]\n[[tool.typeast.plugins]]\nfactory = "demo_notes::Plugin"\npath = "src"\n',
        encoding="utf-8",
    )
    empty = root / "empty.md"
    empty.write_text(
        "---\nbuild: {pre-publish: [guide-check]}\n---\n这里没有提示块。\n",
        encoding="utf-8",
    )
    previous = output.read_bytes()
    try:
        publish(empty, output=output)
    except ValueError as exc:
        assert "expected at least 1" in str(exc), exc
    else:
        raise AssertionError("缺少提示块时发布应失败")
    assert output.read_bytes() == previous
```

---

## 第二部分：组合文档与动态页眉

下面把导语和清单组合成一份简报，短标题由 Transform 规则导出，Layout 规则读取并写入 Word 页眉。

1. `@parser` 按固定顺序调用 `typeast.builtins.assemble`。
2. `@renderer.transform("Div.guide-page")` 为该范围导出 `guide-title`。
3. `@renderer.layout("Div.guide-page", ...)` 读取 `ctx.exports["guide-title"]` 设置页眉。

在 `src/demo_notes/handlers.py` 末尾追加：

```python
from typeast import LayoutTarget, parser, renderer
from typeast.builtins import assemble


@parser("guide-digest", summary="Assemble the introduction and checklist in order.")
def parse_digest(ctx):
    return assemble(ctx, ["chapters/intro.md", "chapters/checklist.md"])


@renderer.transform("Div.guide-intro", when="leave", summary="Display the introduction as a block quote.")
def render_intro(ctx):
    body = ctx.node["c"][1]
    body[:] = [{"t": "BlockQuote", "c": list(body)}]


@renderer.transform("Div.guide-page", name="guide-title")
def render_page(ctx):
    title = ctx.meta.get("short-title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{ctx.path}: guide-page requires a valid short-title")
    ctx.section.export("guide-title", title.strip())


@renderer.layout("Div.guide-page", name="guide-header", writes=LayoutTarget.HEADER_CONTENT)
def apply_header(ctx):
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["guide-title"]
```

更新 `src/demo_notes/__init__.py` 中的 `install`：

```python
    def install(self, engine):
        from .handlers import apply_header, parse_digest, render_intro, render_page
        engine.register(
            render_note, format_body, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

新建 `manuscript/chapters/intro.md`：

```markdown
---
classes: [guide-intro]
---

本期汇总发布前需要核对的关键事项。
```

::: warning 同一逻辑节内每个导出键只能写入一次
简报共用一节，只有 `guide-title` 规则导出这个键。需要独立的章节标题时，给每章设置 `classes: [chapter, section]`，每章各导出一个标题。详见[独立分节](/zh-CN/builtins/section)。
:::

### 随包分发 YAML 预设 {#ship-a-preset}

将共用布局、发布队列和草稿配置保存为 `src/demo_notes/presets/digest.yml`。第 1 步的 `package-data` 规则会将这个文件放入插件的 wheel。

```yaml
classes: [guide-page]
build:
  pre-publish: [guide-check]
profiles:
  draft:
    build:
      pre-publish: []
      output-subdir: preview
```

在入口用 Python 包名 `demo_notes` 引用预设。本地开发和安装 wheel 后使用相同写法。其他工作区先安装插件并启用 `demo_notes::Plugin`，使用已安装的版本时省略 `path = "src"`。如果只需要队列，用 `demo_notes::presets/digest.yml::build` [选择子树](../guide/workspace-and-config#package-presets)。

新建 `manuscript/main.md`：

```markdown
---
include: demo_notes::presets/digest.yml
parser: guide-digest
short-title: 发布简报
---
```

检查组合后的入口并发布。生成的 `output/main.docx` 以“发布简报”为页眉，引言显示为引用块。共享预设为全文安排一次 `guide-check`。检查清单自己的队列仅在单独构建该文件时执行。

```sh
uv run typeast inspect parsers guide-digest
uv run typeast inspect renderer layout::guide-header
uv run typeast inspect pipeline manuscript/main.md --json
uv run typeast publish manuscript/main.md
```

如果要将这份插件交付到离线工作区，并在交付包中省去 Python 源码，参见[离线交付编译后的插件](./lifecycle-and-hooks#compiled-plugins)。

## 扩展中的数据存放位置速查

| 数据用途 | 接口 | 作用域 |
| --- | --- | --- |
| 当前提示块标签 | `ctx.meta.param("label")` | 单个文稿或 Div |
| 子树共享的默认值 | `provide` 与 `ctx.meta.inject("guide.label", default=...)` | 当前作用域及后代 |
| 跨部件可变计数或引用表 | `ctx.state` | 单次渲染过程（键名请加插件前缀） |
| 最终 AST 校验前的处理 | `ctx.defer(callback)` | Transform 遍历后的无参回调 |
| 标记逻辑节 | `ctx.section.mark(...)` | 在 Transform 中对文档根或文档级 Div 调用一次，由 Writer 完成实际分节。 |
| 向布局传递节数据 | `ctx.section.export(...)` → `ctx.exports` | 同一逻辑节内每个键仅可写一次 |
| 单次调用的统计与进度日志 | `ctx.report` 与 `ctx.log` | 构建报告与 stderr 进度回调 |

## 常见排障

| 现象 | 优先检查 |
| --- | --- |
| `plugin_load_error` | 核对 `path = "src"`、包内导入以及 `module::callable` 工厂写法。遇到语法错误，按 `line` 和 `column` 定位到报告中的 Python 源文件。 |
| `plugin_init_error` | 插件已导入。检查工厂入参、选项与 `install(engine)` 实现。运行 `typeast inspect renderer --json` 即可重新检查，无需构建文档。 |
| 配置了 Hook 但从未执行 | 运行 `uv run typeast inspect pipeline manuscript/main.md --json`，再加 `--profile draft` 对比结果。本例中的 `draft` 会清空 `queues.pre-publish`。 |
| `parse` 通过但 `publish` 失败 | 先运行 `uv run typeast render manuscript/chapters/checklist.md -o preview.docx` 到新路径，区分渲染期错误与 `pre-publish` 阶段错误。 |
| `rule_conflict` 或 `layout_conflict` | 如果出现在 `warnings` 中，先[加 `--final` 核实](../reference/cli#inspection-diagnostics)。确认为错误后，检查 `match.key` 下优先级并列的候选，或同一作用域链上互相重叠的 `writes` 声明。 |
| 打成 wheel 安装后查不到帮助 | 检查 `[tool.setuptools.package-data]`、`docs="包名::路径.md"` 格式，并用 `python -m zipfile -l file.whl` 核对包内文件。 |
