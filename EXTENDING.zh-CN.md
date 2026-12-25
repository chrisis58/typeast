# 扩展 Typeast

[English](EXTENDING.md) · **简体中文** · [在线文档站](https://chrisis58.github.io/typeast/zh-CN/extending/plugin-tutorial)

本文面向使用 Typeast 0.2 的插件开发者。示例插件把 Markdown 中的提示段排成带蓝色粗体标题的 Word 段落，并在正式发布前检查正文中是否至少有两条提示。整个示例只用 Python 和 Typeast 自带的 Pandoc，无需启动 Word。

完成[最小插件](#最小插件)后，可以继续阅读[组合文档与页眉](#组合文档与页眉)，或直接查阅[生命周期与返回值](#生命周期与返回值)和[排错](#排错)。

## 先选扩展点

| 想改变什么 | 选择 | 在哪里启用 |
| --- | --- | --- |
| 输入文件如何解析，哪些子文件参与组装 | `@parser` | 模板的 `parser` |
| 正文或一个 Div 如何转换为 Pandoc 块 | `@renderer` | 模板或 Div 的 `renderer` |
| 一组段落、字符或表格的 Word 样式 | `StyleSpec` 和 `StyleSet` | 在 Renderer 或 Layout 的 `styles` 中声明依赖 |
| 页眉、页脚或某一节的其他版式 | `@layout` | 模板或包围内容的 Div 的 `layout` |
| 在固定阶段检查或改写整份文档 | 对应阶段的 Hook 装饰器 | 入口的 `build` 队列 |
| 为已有 DOCX 提供独立验收命令 | 工作区 `validator` | `workspace.yml` 和 `typeast verify`，详见[独立验收](src/typeast/README.zh-CN.md#独立验收) |

装饰器声明扩展，`engine.register(...)` 把扩展交给当前引擎。模板绑定决定某段内容使用哪个处理器，`build` 队列决定哪些 Hook 在何时运行。仅注册一个 Hook 不会让它自动执行。

## 最小插件

如需从现成项目开始，直接运行 `typeast init book-club --starter renderer --lang zh-CN`（见[初始化新工作区](README.zh-CN.md#初始化新工作区)）。以下教程从零构建另一个独立插件。

先按[快速开始](README.zh-CN.md#快速开始)安装当前仓库的 Typeast。保持虚拟环境激活，在仓库外新建一个空目录 `note-demo`。下面所有相对路径和命令都以这个目录为起点。文件使用 UTF-8 编码。

```text
note-demo/
├── pyproject.toml
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       └── handlers.py
├── workspace.yml
└── manuscript/
    ├── main.md
    └── chapters/
        └── checklist.md
```

### 1. 声明插件包

在 `pyproject.toml` 中声明依赖。发行包名 `typeast-demo-notes` 供 pip 使用，代码和工作区通过模块名 `demo_notes` 导入插件。

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "typeast-demo-notes"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["typeast>=0.2.0a0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]
```

### 2. 把提示段转换为 Word 内容

将下面的代码保存为 `src/demo_notes/handlers.py`。每个提示段前增加一个标题，正文保留原有的加粗、链接和其他块结构。

```python
from typeast import StyleSet, StyleSpec, renderer

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer("guide-note", styles=(NOTE_STYLES,), summary="为提示段添加标题。")
def render_note(ctx):
    label = ctx.params.get("label", ctx.inject("guide.label", default="提示"))
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: guide-note 的 label 必须是非空文本")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [TITLE.wrap([title]), *ctx.blocks]
```

Pandoc 用抽象语法树（AST）表示文档。`ctx.blocks` 是当前节点的块列表，示例中 `Para` 表示段落，`Str` 表示一段文字。内层 Renderer 先执行，外层拿到它的结果。`TITLE.wrap([title])` 生成带有 Word 样式名的 Div，只包住新标题。`styles=(NOTE_STYLES,)` 让引擎在用到这个渲染器时收集样式。若需整份文档无条件启用该样式集，可把 `NOTE_STYLES` 直接传给 `engine.register`。

这里约定标题优先取当前 Div 的 `label`，其次取当前作用域提供的 `guide.label`，最后用“提示”。`ctx.inject` 必须显式传入 `default`。这个优先顺序由示例代码决定。`ctx.params` 只含当前实例的局部参数，跨模板或子树共享的配置用 `provide` 传递。

### 3. 注册渲染器和发布检查

将下面的代码保存为 `src/demo_notes/__init__.py`。工作区用 `Plugin(root, options)` 创建实例，`root` 是配置所在目录，`options` 来自下一步的 YAML。注册绑定方法 `self.check_notes` 后，该方法能读取当前实例的配置。

```python
from io import BytesIO

from docx import Document
from typeast import pre_publish

from .handlers import TITLE, render_note


class Plugin:
    def __init__(self, root, options):
        minimum = options.get("minimum", 1)
        if type(minimum) is not int or minimum < 0:
            raise ValueError("minimum 必须是非负整数")
        self.minimum = minimum

    def install(self, engine):
        engine.register(render_note, self.check_notes)

    @pre_publish("guide-check", read_only=True, summary="检查正文中的提示标题数。")
    def check_notes(self, ctx):
        doc = Document(BytesIO(ctx.data))
        count = sum(p.style.name == TITLE.key for p in doc.paragraphs)
        ctx.report.update(count=count, minimum=self.minimum)
        if count < self.minimum:
            raise ValueError(f"正文只有 {count} 条提示，至少需要 {self.minimum} 条")
        return ctx.data
```

这个检查按 DOCX 主文档顶层段落的样式显示名计数。示例保留了默认显示名，不统计表格单元格、页眉和页脚。如果应用会重命名样式或把提示放入表格，需要相应调整匹配和遍历范围。若只关心源稿中有多少个绑定，可以在解析后检查 AST。

`read_only=True` 要求返回的字节与输入完全相同。只做检查时直接返回 `ctx.data`，重新保存 DOCX 可能改变字节。最终文件是否只读由 `build.read-only` 单独控制。

### 4. 接入工作区

将以下内容保存为 `workspace.yml`。`demo_notes::Plugin` 左边是可导入模块，右边是模块中的可调用对象。配置文件随工作区移动，模块由当前 Python 环境提供。加载插件会执行 Python 代码，只安装和加载可信插件。

```yaml
source-root: manuscript
output-dir: output
plugins:
  - factory: demo_notes::Plugin
    options:
      minimum: 2
```

将以下内容保存为 `manuscript/chapters/checklist.md`。第一个提示段读取共享标题，第二个通过局部属性覆盖标题。`draft` 在这个示例里清空发布前队列，并把草稿写入独立目录。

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

# 出版检查

::: {renderer="guide-note"}
先核对 **标题** 和目录。
:::

::: {renderer="guide-note" label="交付前"}
检查附件链接能否打开。
:::
```

### 5. 安装和验证

在 `note-demo` 目录运行以下命令。可编辑安装方便调试插件，修改普通 Python 源码后重新运行命令即可。改变包结构或依赖时重新安装。

```powershell
python -m pip install -e .
typeast inspect renderers guide-note
typeast inspect styles guide.notes
typeast inspect hooks guide-check
typeast inspect pipeline manuscript/chapters/checklist.md --json
typeast check manuscript/chapters/checklist.md
typeast publish manuscript/chapters/checklist.md
```

在 `inspect pipeline` 的结果里检查 `queues.pre-publish` 是否包含 `guide-check`。`check` 会验证绑定和队列，尚未调用 `render_note` 和 `check_notes`。发布成功后，`output/chapters/checklist.docx` 应包含两个蓝色粗体标题“阅读提示”和“交付前”。在 `output/chapters/checklist.build.json` 中查看 `hooks.pre-publish`，其中 `guide-check` 的 `report` 应包含 `count: 2` 和 `minimum: 2`。

运行 `typeast publish manuscript/chapters/checklist.md --profile draft` 会写出 `output/preview/chapters/checklist.docx`。对比两份构建报告，可以看到草稿跳过了 `guide-check`。

可以把下面的检查保存为 `verify_demo.py`，然后运行 `python verify_demo.py`。它使用临时输出目录验证成功和失败两条路径，保留原来的成品。

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from typeast.workspace import publish

with TemporaryDirectory() as folder:
    root = Path(folder)
    entry = Path("manuscript/chapters/checklist.md")
    output = publish(entry, output=root / "report.docx")
    doc = Document(output)
    titles = [p.text for p in doc.paragraphs if p.style.name == "Guide Note Title"]
    assert titles == ["阅读提示", "交付前"]
    report = json.loads(output.with_suffix(".build.json").read_bytes())
    step = report["hooks"]["pre-publish"][0]["guide-check"]
    assert step["report"] == {"count": 2, "minimum": 2}

    (root / "workspace.yml").write_text(
        "source-root: .\nplugins: [{factory: 'demo_notes::Plugin'}]\n",
        encoding="utf-8",
    )
    empty = root / "empty.md"
    empty.write_text(
        "---\nbuild: {pre-publish: [guide-check]}\n---\n无提示段。\n",
        encoding="utf-8",
    )
    previous = output.read_bytes()
    try:
        publish(empty, output=output)
    except ValueError as exc:
        assert "至少需要 1 条" in str(exc), exc
    else:
        raise AssertionError("缺少提示段时应阻止发布")
    assert output.read_bytes() == previous
```

如果只想试写 Renderer，可以只准备第 2 步的 `handlers.py` 和第 4 步的 `manuscript/chapters/checklist.md`，在已安装 Typeast 的环境中运行下面的命令。底层命令直接加载文件中带装饰器的声明，不读取工作区插件，也不执行 DOCX 发布队列。输出路径必须尚不存在。

```powershell
python -m typeast.engine manuscript/chapters/checklist.md --extension src/demo_notes/handlers.py -o trial.docx
```


## 组合文档与页眉

假设编辑希望从“导读”和“出版检查”两份文件生成一份简报，并在页眉显示简报短标题。手写链接清单可以直接用[内置组合解析器](src/typeast/docs/compose.zh-CN.md)。这里假设顺序由插件统一规定，借此演示三个扩展怎样传递数据。

1. Parser 选择源文件，交给 `assemble` 组装。
2. Renderer 为简报建立逻辑节，向该节写入短标题。
3. Layout 在 DOCX 生成后读取短标题，写入对应 Word 节的页眉。

在 `src/demo_notes/handlers.py` 末尾追加以下代码。`assemble` 中的相对路径从入口模板所在目录解析。这个解析器使用固定文件列表，不读取入口正文。

```python
from typeast import LayoutTarget, layout, parser
from typeast.builtins import assemble


@parser("guide-digest", summary="按导读、检查清单的顺序组装简报。")
def parse_digest(ctx):
    return assemble(ctx, ["chapters/intro.md", "chapters/checklist.md"])


@renderer("guide-intro", summary="以引用块显示导读。")
def render_intro(ctx):
    return [{"t": "BlockQuote", "c": ctx.blocks}]


@renderer("guide-page", section=True, page_break="none")
def render_page(ctx):
    title = ctx.params.get("short-title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{ctx.path}: guide-page 缺少有效的 short-title")
    ctx.section.export("guide-title", title.strip())
    return ctx.blocks


@layout("guide-header", writes=LayoutTarget.HEADER_CONTENT)
def apply_header(ctx):
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["guide-title"]
```

在 `src/demo_notes/__init__.py` 中，保留类的其他部分，将 `install` 方法替换为下列内容。新增的四个函数和原先的两项扩展一起注册。

```python
    def install(self, engine):
        from .handlers import apply_header, parse_digest, render_intro, render_page
        engine.register(
            render_note, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

新建 `manuscript/chapters/intro.md`。导读使用专门的 Renderer，负责添加引用格式。

```markdown
---
renderer: guide-intro
---

本期介绍出版前的检查步骤。
```

**同一节的导出键只能写一次。** 内置 `markdown` 渲染器会导出 `header-title`，没有标题时也会用文件名补上。这里两个子模板共享 `guide-page` 建立的节，只有 `checklist.md` 使用内置渲染器。若省略导读的 `renderer`，两份文件都会写入 `header-title`，即使页眉只读取 `guide-title` 也会报错。需要各自的页眉时，可以让各部件分别拥有逻辑节。

再新建 `manuscript/main.md`，内容如下。

```markdown
---
parser: guide-digest
renderer: guide-page
short-title: 编辑简报
layout: guide-header
build:
  pre-publish: [guide-check]
---
```

```powershell
typeast inspect parsers guide-digest
typeast inspect layouts guide-header
typeast inspect pipeline manuscript/main.md --json
typeast publish manuscript/main.md
```

在 `output/main.docx` 中，导读应出现在“出版检查”之前，页眉应显示“编辑简报”。在 `output/main.build.json` 中，查看 `renderers` 树中 `guide-page` 的 `exports` 以及 `layouts` 中的 `guide-header`。组合构建只运行入口的有效队列。即使 `checklist.md` 已经声明 `guide-check`，也要在 `main.md` 或它继承的工作区默认配置里启用这一步。

### 数据应该放在哪里

| 需要传递的数据 | 接口 | 作用范围 |
| --- | --- | --- |
| 当前提示的标题 | `ctx.params["label"]` | 一次模板或 Div 绑定 |
| 同一区域所有提示的默认标题 | `provide` 与 `ctx.inject("guide.label", default=...)` | 当前绑定和后代，同级分支互不影响 |
| 多个 Renderer 共用的计数器或引用表 | `ctx.state` | 本轮渲染，建议用插件名隔离键 |
| 等所有部件就绪后再核对的引用 | `ctx.defer(callback)` | 渲染结束时调用无参数函数 |
| 从内容传给版式的短标题 | Renderer 的 `ctx.section.export` 与 Layout 的 `ctx.exports` | 当前逻辑节，每个键只能写一次 |
| 供人或工具核对的计数、耗时说明 | `ctx.report` 和 `ctx.log` | 单次调用的报告和进度消息 |

`section=True` 保证 `render_page` 有可写的逻辑节，`page_break="none"` 取消隐含分页。普通容器的 `ctx.section` 可能为 `None`。Layout 中同名的 `ctx.section` 是 python-docx 的 Word 节对象，`ctx.exports` 是只读快照。两个 Layout 在同一节声明重叠的写入目标会触发 `layout_conflict`。详见[分节与布局](src/typeast/docs/layout.zh-CN.md)。

## 生命周期与返回值

下表按常规工作区构建的执行顺序排列。每个 Hook 都接收一个上下文对象。装饰器名使用下划线，YAML 队列名使用连字符。

| 阶段 | 扩展的输入和返回值 | 哪些命令执行 |
| --- | --- | --- |
| `@pre_parse` → `build.pre-parse` | 读取 `ctx.template`，返回原 `Template` 或新 `Template`。组合入口收到的是清单源码 | `check`、`render`、`publish` |
| `@parser` | 从 `ctx.template` 生成完整 Pandoc JSON 文档，包含 `pandoc-api-version`、`meta` 和 `blocks` | 同上 |
| `@post_parse` → `build.post-parse` | 就地检查或修改组装后的 `ctx.ast`，无需返回新树 | 同上 |
| `@pre_render` → `build.pre-render` | 在分派 Renderer 前就地准备 AST 或资源 | `render`、`publish` |
| `@renderer` | 接收 `ctx.blocks`，返回 Pandoc 块列表 | `render`、`publish` |
| `@layout` | 对覆盖的物理节逐节调用，就地修改 `ctx.section` | `render`、`publish` |
| `@post_render` → `build.post-render` | 读取 `ctx.data`，返回处理后的 DOCX 字节 | `render`、`publish` |
| `@pre_publish` → `build.pre-publish` | 普通字节步骤返回 DOCX 字节。可读取 `ctx.entry_metadata`、`ctx.profile`、`ctx.destination` | `publish` |
| `@post_publish` → `build.post-publish` | 读取实际路径 `ctx.docx` 和 `ctx.build_report`，返回 `None` 或 `PostPublishResult` | `publish` |

同一队列按 YAML 数组顺序执行，重复列出的步骤会重复运行。`inspect pipeline` 与 `check` 都会执行到解析后的预检阶段。把昂贵或有外部副作用的操作放在相应的发布阶段，避免在模块导入、插件构造和预检期间执行。

- **改写 AST** 时，`ctx.ast["blocks"]` 包含绑定和参数块。只需遍历顶层绑定时，可从 `typeast` 导入 `edit_bindings`，用 `with edit_bindings(ctx) as bindings:`，依次取得 `(renderer, params, blocks)`。避免在同一步中同时通过绑定视图和原始 AST 修改同一字段。参阅[生命周期接入点](src/typeast/README.zh-CN.md#注册生命周期接入点)。
- **调用桌面 Word** 时，普通 `@pre_publish(..., requires_word=True)` 步骤可就地修改 `ctx.document` 并返回 `None`。需要反复重分页的步骤还要设置 `layout=True` 并返回分页回调。它与 `@layout` 的原生节排版是两个阶段，详见[后处理器契约](src/typeast/README.zh-CN.md#注册后处理器)。
- **生成附加产物** 时，使用 `post-publish` 的实际路径。原定文件被占用时，发布器可能编号另存。发布后步骤失败时，DOCX 已经写出。
- **记录诊断** 时，优先记录计数、字段名和错误位置。`ctx.report` 使用可序列化为 JSON 的数据。节的 `exports` 也进入报告，避免写入敏感内容。

## 打包与交付

插件的函数、绑定方法和样式集可以分散在多个模块中，在 `install` 内统一注册。多个插件共享同一个引擎，建议给扩展名和样式键加稳定的业务前缀。一个批次出现命名冲突，整个批次的注册都会失败。

给扩展声明 `summary` 可让 `typeast inspect` 展示简短说明。若要让单项查询显示完整 Markdown，可在 `@renderer` 中加入 `docs="demo_notes::docs/note.md"`，创建 `src/demo_notes/docs/note.md`，并把以下配置加入插件的 `pyproject.toml`。

```toml
[tool.setuptools.package-data]
demo_notes = ["docs/*.md"]
```

如需中文帮助，请在同一目录提供 `note.zh-CN.md`。上述通配符会同时打包两种语言，用 `typeast inspect renderers guide-note --lang zh-CN` 检查。

插件自带资源可用 `resource_path(__file__, "assets/logo.png")` 定位，模板提供的相对路径用 `resource_path(ctx.path, value)` 解析。图片文件也要列入包数据。自建 Pandoc `Image` 节点时用 `image_target(path)` 编码本地绝对路径。这两个函数都可从 `typeast` 导入。

交付前，在插件根目录运行 `python -m pip wheel --no-deps . -w dist`。在另一个已安装当前 Typeast 的虚拟环境中安装生成的 wheel，从示例工作区执行 `typeast inspect renderers guide-note --json`，核对 `detail.documentation`，再运行 `python verify_demo.py`。这一步能发现可编辑安装掩盖的文件漏包问题。

## 排错

| 现象 | 优先检查 |
| --- | --- |
| `plugin_load_error` | 用 `python -c "from demo_notes import Plugin; print(Plugin)"` 检查当前环境。确认 `factory` 用双冒号，并在工作区下运行命令或显式传入 `--config workspace.yml` |
| `inspect` 找得到 Hook，构建时没执行 | 用相同的 `--profile` 查看 `inspect pipeline` 的 `queues`。检查是否只在子模板启用了步骤，或被入口的空列表清除 |
| `check` 成功，`publish` 失败 | 用 `typeast render manuscript/chapters/checklist.md` 隔离渲染阶段，再看发布前步骤。`render` 要求中间稿路径尚不存在 |
| `guide-check` 计数偏低 | 检查 `Guide Note Title` 的显示名、段落层级和检查之前是否另有步骤修改样式 |
| `layout_conflict` 或 `missing_section` | 核对 Layout 的 `writes`、父子绑定的分节声明，以及发出 `export` 的 Renderer 是否拥有逻辑节 |
| 本地可用，安装 wheel 后查不到帮助 | 核对包数据、`docs` 路径和 `documentation_error` 诊断。可用 `python -m zipfile -l 文件名.whl` 查看归档 |

继续阅读可从[工作区加载与发布](src/typeast/workspace/pipeline.py)、[扩展声明](src/typeast/engine/extensions.py)和[内置扩展示例](src/typeast/builtins/__init__.py)入手。可运行的边界用例见[解析器测试](tests/test_parsers.py)、[样式集测试](tests/test_style_sets.py)、[布局测试](tests/test_layouts.py)与[发布生命周期测试](tests/test_publish_lifecycle.py)。
