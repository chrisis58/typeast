# 从零开发插件（实战）

本教程带你从零编写一个适用于 Typeast 0.2 的插件：将 Markdown 中的提示块渲染为带加粗蓝色标题的 Word 段落，在发布前检查正文至少包含两条提示，随后进一步扩展自定义多文件组合与动态页眉。

全程只需 Python 3.10+ 和已安装的 Typeast，无需 Microsoft Word。

::: tip 想从现成脚手架开始？
在新目录运行 `uvx typeast init . --starter plugin --lang zh-CN` 可生成独立插件包和测试。希望用示例原稿试用插件时，选择 `--starter combined`。使用 Conda、venv 或 Poetry 时，将对应选项加在[快速开始](../guide/getting-started)中的 `init .` 命令后。下文从空目录手动搭建示例。
:::

## 第一部分：最小可用插件

在仓库外部新建空目录 `note-demo`（所有文件使用 UTF-8 编码）：

```text
note-demo/
├── pyproject.toml
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       ├── handlers.py
│       └── presets/
│           └── digest.yml
└── manuscript/
    ├── main.md
    └── chapters/
        └── checklist.md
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
dependencies = ["typeast>=0.2.0a4.dev0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
demo_notes = ["presets/**/*.yml", "presets/**/*.yaml"]
```

### 2. 编写提示段渲染器

保存为 `src/demo_notes/handlers.py`。它定义了一个可复用的 `StyleSet`，在正文前插入带样式的标题并完整保留原有加粗、链接和子块：

```python
from typeast import CliOption, StyleSet, StyleSpec, renderer

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer("guide-note", styles=(NOTE_STYLES,), summary="Add a title to each note.",
          cli={"--guide-label": CliOption("label", help="Default note label")})
def render_note(ctx):
    fallback = ctx.meta.inject("guide.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: guide-note requires a nonempty text label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [TITLE.wrap([title]), *ctx.blocks]
```

关键点：

- `ctx.blocks` 是当前节点的 Pandoc AST 块列表（内层渲染器会先执行并把结果向上传递）。
- `TITLE.wrap([title])` 将标题段落包裹在指定 Word 样式的 Pandoc Div 中。
- `styles=(NOTE_STYLES,)` 声明样式集依赖，只要使用了 `guide-note` 就会自动激活。
- `ctx.meta.param("label", fallback)` 读取 `params.renderer.guide-note.label` 或局部标签。`ctx.meta.inject("guide.label", default="Note")` 提供共享回退值。普通字段通过 `ctx.meta.get("title")` 读取。详见[元数据与命令行参数](./metadata-and-cli)。

### 3. 注册渲染器与发布前校验

保存为 `src/demo_notes/__init__.py`。Typeast 调用 `Plugin(root, options)` 时，`root` 是配置目录，`options` 来自 `[tool.typeast.plugins.options]`。

```python
from io import BytesIO

from docx import Document
from typeast import pre_publish

from .handlers import TITLE, render_note


class Plugin:
    def __init__(self, root, options):
        minimum = options.get("minimum", 1)
        if type(minimum) is not int or minimum < 0:
            raise ValueError("minimum must be a nonnegative integer")
        self.minimum = minimum

    def install(self, engine):
        engine.register(render_note, self.check_notes)

    @pre_publish("guide-check", read_only=True, summary="Count note titles in the document body.")
    def check_notes(self, ctx):
        doc = Document(BytesIO(ctx.data))
        count = sum(p.style.name == TITLE.key for p in doc.paragraphs)
        ctx.report.update(count=count, minimum=self.minimum)
        if count < self.minimum:
            raise ValueError(f"Found {count} notes, expected at least {self.minimum}")
        return ctx.data
```

声明 `read_only=True` 的 Hook 必须返回完全一致的字节流——务必直接返回 `ctx.data`，因为重新保存 DOCX 可能改变底层字节。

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

::: {renderer="guide-note"}
先核对 **标题** 与目录结构。
:::

::: {renderer="guide-note" label="交付前核对"}
检查本地附件链接是否可以正常打开。
:::
```

### 5. 安装与验证

在 `note-demo` 目录中执行以下命令。使用 Poetry 时，可以先执行 `poetry install --no-root` 安装依赖，后续将 `uv run` 换成 `poetry run`。在已激活且已安装依赖的 Conda 或 venv 环境中省略 `uv run`。

```sh
uv run typeast inspect renderers guide-note
uv run typeast inspect styles guide.notes
uv run typeast inspect hooks guide-check
uv run typeast inspect pipeline manuscript/chapters/checklist.md --json
uv run typeast check manuscript/chapters/checklist.md
uv run typeast publish manuscript/chapters/checklist.md
```

- `output/chapters/checklist.docx` 中将出现加粗蓝色的“阅读提示”与“交付前核对”标题。
- `output/chapters/checklist.build.json` 的 `hooks.pre-publish` 下会记录 `guide-check` 及其 `{"count": 2, "minimum": 2}`。
- 运行 `uv run typeast publish manuscript/chapters/checklist.md --profile draft` 会跳过 `guide-check` 并输出到 `output/preview/chapters/checklist.docx`。

仅需单独测试单个渲染器文件时，也可用底层命令绕过工作区直接导出：

```sh
uv run python -m typeast.engine manuscript/chapters/checklist.md --extension src/demo_notes/handlers.py -o trial.docx
```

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

下面将一篇导语和上面的清单组合成一份简报，并把渲染器导出的短标题传给原生 Word 布局写入页眉：

1. `@parser` 按固定顺序调用 `typeast.builtins.assemble`。
2. `@renderer(..., section=True)` 建立逻辑节并导出 `guide-title`。
3. `@layout(..., writes=LayoutTarget.HEADER_CONTENT)` 读取 `ctx.exports["guide-title"]` 写入 Word 节页眉。

在 `src/demo_notes/handlers.py` 末尾追加：

```python
from typeast import LayoutTarget, layout, parser
from typeast.builtins import assemble


@parser("guide-digest", summary="Assemble the introduction and checklist in order.")
def parse_digest(ctx):
    return assemble(ctx, ["chapters/intro.md", "chapters/checklist.md"])


@renderer("guide-intro", summary="Display the introduction as a block quote.")
def render_intro(ctx):
    return [{"t": "BlockQuote", "c": ctx.blocks}]


@renderer("guide-page", section=True, page_break="none")
def render_page(ctx):
    title = ctx.meta.get("short-title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{ctx.path}: guide-page requires a valid short-title")
    ctx.section.export("guide-title", title.strip())
    return ctx.blocks


@layout("guide-header", writes=LayoutTarget.HEADER_CONTENT)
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
            render_note, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

新建 `manuscript/chapters/intro.md`：

```markdown
---
renderer: guide-intro
---

本期汇总发布前需要核对的关键事项。
```

::: warning 同一逻辑节内每个导出键只能写入一次
内置 `markdown` 渲染器会自动导出 `header-title`。由于 `guide-page` 建立的共享节同时覆盖 `intro.md` 和 `checklist.md`，这里让 `intro.md` 使用 `guide-intro`，避免两个模板在同一节内重复导出 `header-title`。若各部件需要独立页眉，请分别赋予独立逻辑节。
:::

### 随包分发 YAML 预设 {#ship-a-preset}

将共用布局、发布队列和草稿配置保存为 `src/demo_notes/presets/digest.yml`。第 1 步的 `package-data` 规则会将这个文件放入插件的 wheel。

```yaml
layout: guide-header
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
renderer: guide-page
short-title: 发布简报
---
```

查询并发布：

```sh
uv run typeast inspect parsers guide-digest
uv run typeast inspect layouts guide-header
uv run typeast inspect pipeline manuscript/main.md --json
uv run typeast publish manuscript/main.md
```

## 扩展中的数据存放位置速查

| 数据用途 | 接口 | 作用域 |
| --- | --- | --- |
| 当前提示块标签或局部选项 | `ctx.meta.param("label")` | 单个模板或 Div 绑定 |
| 整棵子树的共享默认值 | `provide` 与 `ctx.meta.inject("guide.label", default=...)` | 当前绑定及后代，与兄弟节点隔离 |
| 跨部件可变计数或引用表 | `ctx.state` | 单次渲染过程（键名请加插件前缀） |
| 全部部件渲染完成后的延迟校验 | `ctx.defer(callback)` | 渲染收尾时执行的无参回调 |
| 渲染器向布局传递节级数据 | `ctx.section.export(...)` → `ctx.exports` | 同一逻辑节内每个键仅可写一次 |
| 单次调用的统计与进度日志 | `ctx.report` 与 `ctx.log` | 构建报告与 stderr 进度回调 |

## 常见排障

| 现象 | 优先检查 |
| --- | --- |
| `plugin_load_error` | 检查 `path = "src"`、`src/demo_notes/__init__.py` 和 `factory` 的双冒号。用 `uv run typeast inspect renderers` 检查工作区实际加载的扩展。 |
| 配置了 Hook 但从未执行 | 用 `uv run typeast inspect pipeline ... --profile ...` 检查 `queues`，确认声明在入口而非子模板，且未被 profile 清空。 |
| `check` 通过但 `publish` 失败 | 先运行 `uv run typeast render manuscript/chapters/checklist.md -o preview.docx` 到新路径，区分渲染期错误与 `pre-publish` 阶段错误。 |
| `layout_conflict` 或 `missing_section` | 检查布局 `writes` 是否重叠、父子 `section=True` 归属，并对可复用容器加 `if ctx.section is not None` 保护。 |
| 打成 wheel 安装后查不到帮助 | 检查 `[tool.setuptools.package-data]`、`docs="包名::路径.md"` 格式，并用 `python -m zipfile -l file.whl` 核对包内文件。 |
