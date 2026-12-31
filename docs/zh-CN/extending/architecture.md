# 渲染管线与核心架构

Typeast 将 **Markdown** 解析成 **Pandoc 抽象语法树（AST）**，再生成可编辑的 **DOCX**。作者可以直接写普通 Markdown，只给少数需要特殊处理的节点添加 ID 和类名。插件提供作用于这些节点的规则。

## 五阶段构建管线 {#five-stage-pipeline}

![解析器将 Markdown 转成 Pandoc AST。Transform、Write 和 Layout 规则生成 DOCX，解析和渲染前后均可接入 Hook。](/images/pipeline.zh-CN.svg)

无边框图元表示数据，实线框表示构建阶段，虚线框按输入类型归纳[生命周期 Hook](./lifecycle-and-hooks)。选择器决定规则作用于哪些节点，入口的 `build` 配置决定调用哪些 Hook。

三个命令共用[单一构建生命周期](../contributing/design-principles#single-build-lifecycle)。选择所需的终止阶段即可。每次调用只执行一次前面的阶段，配置和诊断规则保持一致。

| 阶段 | 处理过程 | 命令边界 |
| --- | --- | --- |
| **INIT** | [宿主工作区](../contributing/design-principles#workspace-inputs)用自己的[输入提供器](./metadata-and-cli#input-providers)打开输入，默认使用 `filesystem`。定位入口、检查 Pandoc，按所选配置加载宿主提供的渲染扩展。 | 三个命令均继续。 |
| **LOAD** | 合并工作区默认配置、YAML 引用、前置元数据、profile 和覆盖值。确定输出设置，核对队列中 Hook 的名称和所属阶段。 | 三个命令均继续。 |
| **PARSE** | 执行 `pre-parse`，解析入口及其子文稿，对完整 AST 执行 `post-parse`，检查 AST 结构并校验来源参数。 | `typeast parse` 在匹配规则前结束。仅在指定 `-o` 时写出 [Pandoc JSON 文件](../reference/cli#parse-output)。 |
| **RENDER** | 执行 `pre-render`、校验变更的参数，执行 Transform 和延迟回调。根据最终 AST 匹配 Write 与 Layout。Pandoc 处理引文并生成 DOCX。应用样式、执行 Write、建立物理节、执行 Layout，最后调用 `post-render`。 | `typeast render` 写出中间 DOCX。 |
| **PUBLISH** | 执行 `pre-publish`，在输出锁保护下发布 DOCX 和报告，再把实际路径传给 `post-publish`。 | `typeast publish` 完成发布。 |

`inspect pipeline` 复用截至 `post-parse` 的步骤预览规则匹配（潜在冲突记为警告），[`--final`](../reference/cli#inspection-diagnostics) 继续执行 AST 回调并规划 Write 与 Layout。两者都会执行用户代码但不写出 DOCX；只想查看已注册扩展时运行 `typeast inspect --json`。

模板加载器直接解析开头的 YAML；[内置解析器](/zh-CN/builtins/composable-markdown)处理 Markdown、HTML 块和 `.compose` 链接；Pandoc 将最终 AST 转为 DOCX。

## 选择合适的扩展点

在[如何选择插件接入点](/zh-CN/extending/extension-points)中按任务查找适合的接口。以[一张插图](./lifecycle-and-hooks#choosing-an-extension)为例，可以分别在解析后填入图号、渲染前转换图片、写入 Word 后调整分页。

[装饰器参考](../reference/python-api#decorators)列出接口签名，[插件开发教程](./plugin-tutorial)提供完整实现。

::: details 离线查阅当前版本的接入点指南
在已安装 Typeast 的 Python 环境中运行以下命令，即可读取随包提供的中文指南。

```sh
python -c "from importlib.resources import files; print(files('typeast').joinpath('docs', 'extension-points.zh-CN.md').read_text(encoding='utf-8'))"
```
:::

## 制作读书卡片 {#reading-card}

在已安装 Typeast 的空目录运行下列示例，得到 `card.md` 和 `card.docx`。

```python
from pathlib import Path
from docx.shared import RGBColor
from typeast import LayoutTarget, RenderEngine, render_docx, renderer

@renderer.transform(":root")
def add_label(ctx):
    label = {"t": "Para", "c": [{"t": "Str", "c": "本周共读"}]}
    ctx.node["blocks"].insert(0, {"t": "Div", "c": [["", ["label"], []], [label]]})

@renderer.write("Div.label > Para")
def color_label(ctx):
    for run in ctx.native.runs:
        run.bold = True
        run.font.color.rgb = RGBColor.from_string("174B67")

@renderer.layout(":root", writes=LayoutTarget.HEADER)
def club(ctx):
    ctx.section.header.paragraphs[0].text = "读书会"

source = Path("card.md")
source.write_text("**沙丘**", encoding="utf-8")
engine = RenderEngine(add_label, color_label, club)
Path("card.docx").write_bytes(render_docx(source, engine=engine))
```

Pandoc 将书名读成包含粗体文字的段落。第一条规则插入提示语，第二条规则在最终 AST 上匹配这个**新增的段落**，修改 Word 中的文字样式。最后一条规则设置页眉。书名保留原来的粗体格式。

在工作区复用时，把这些函数放入[插件](./plugin-tutorial)，并在 `install(engine)` 中注册。作用域、优先级与去重规则见[渲染器](./renderer)。

## Parser 输出 {#parser-output}

[Composable Markdown 解析器](/zh-CN/builtins/composable-markdown)解析 `.compose` 链接并检查环路。Markdown 原稿交由 Pandoc 联合读取，支持跨文件脚注和链接定义。其他解析器返回的子树插入对应位置。

```python
from typeast import RenderEngine

tree = RenderEngine().parse("card.md")
print(tree["blocks"])
```

`RenderEngine.parse()` 返回 `post-parse` 之前的树。需要工作区默认配置和本地插件时，使用 [`WorkspaceEngine.parse()`](../reference/python-api#workspace-parse)。[`typeast.workspace.parse()`](../reference/python-api#parsed-tree) 执行完整的 PARSE 阶段，返回带来源和作用域的内存 AST。CLI 仅在请求导出时将其编码为 Pandoc JSON。

### 从 PARSE 到 RENDER {#parse-to-render}

工作区将 [`ParsedDocument`](../reference/python-api#restore-parse) 从 PARSE 交给 RENDER，其中保留 `post-parse` 后的 AST、来源作用域以及 LOAD 冻结的计划（`typeast.plan`）。从 JSON 快照恢复渲染时跳过 LOAD、Parser 与 `post-parse`，在宿主工作区中沿同一条 `pre-render → Transform → Writer → post-render` 路径继续执行。详见[跨阶段数据传递原则](../contributing/design-principles#phase-data)。

### 如何选择 DOCX 接口

- **`typeast.render_docx(path)`**：独立引擎返回校验后的 DOCX 字节（跳过工作区 `post-render` 队列）。
- **`typeast.workspace.render_bytes(source)`**：工作区执行至 `post-render` 并返回字节（接受路径或 `ParsedDocument`，跳过发布队列）。
- **`typeast.workspace.render(source)`**：执行至 `post-render` 并写出新的中间文件（接受路径或 `ParsedDocument`）。只有 `publish` 执行发布 Hook 并写出 `.build.json`。

## 如何选择管线 {#package-architecture}

- **沿用项目配置**。在工作区中通过 `typeast.workspace` 的函数或 `WorkspaceEngine` 构建，复用 `pyproject.toml` 声明的插件和工作区默认值。
- **在 Python 脚本中使用标准扩展**。像上面的[读书卡片](#reading-card)一样创建 `RenderEngine`，按需传入自己的规则。
- **自己决定加载哪些扩展**。用 `RenderPipeline` 注册所需的解析器和规则。例如，只注册 Markdown 解析器就能单独测试自定义转换。

[Python API](../reference/python-api#public-imports) 列出了公开导入路径和[管线配置示例](../reference/python-api#pipeline-defaults)。
