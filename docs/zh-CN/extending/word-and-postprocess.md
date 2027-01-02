# 后处理与 Word 自动化

对选中原生对象和节属性的修改使用 [Write 与 Layout 规则](./renderer)。整份文档可以使用跨平台的 DOCX 字节处理 Hook（`post-render`、`pre-publish`）、可选的 Windows 桌面 Word 自动化，以及 `post-publish` 动作。

## 字节后处理器（`post-render` 与 `pre-publish`）

- **`@hook.post_render`**：跨平台的 DOCX XML 或样式收尾，在 `typeast render` 预览与正式发布中同时生效。
- **`@hook.pre_publish`**：仅在 `typeast publish` 运行的终稿校验、Git 差异比对或桌面 Word 步骤。

```python
from typeast import PostRenderContext, hook


@hook.post_render("inspect-size", summary="Record intermediate DOCX byte size.")
def inspect_size(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

| 阶段 | 主要上下文字段 |
| --- | --- |
| `post-render` | `ctx.meta`、`ctx.data`（DOCX `bytes`）、`ctx.warn()`、`ctx.log`、`ctx.report` |
| `pre-publish` | `ctx.data`、`ctx.entry`、`ctx.meta`、`ctx.input`、`ctx.render_bytes`、`ctx.state`、`ctx.profile`、`ctx.destination`、`ctx.config_path`、`ctx.writers`、`ctx.document`（常规 Word 步骤为已打开 COM 文档，其余为 `None`）、`ctx.warn()`、`ctx.log`、`ctx.report` |
| `post-publish` | `ctx.meta`、`ctx.workspace`、`ctx.profile`、`ctx.docx`（实际发布 `Path`）、`ctx.build_report`（实际 `.build.json` `Path`）、`ctx.warn()`、`ctx.log`、`ctx.report` |

- 字节 Hook 必须返回 DOCX `bytes`，原文未变时也一样。用 `@hook.pre_publish("name", read_only=True)` 声明只读检查，直接返回 `ctx.data`。若字节发生变化，会触发 `read_only_violation`。`read_only=True` 不能与 `requires_word=True` 共用。
- 在 `pre-publish` 中可通过 `ctx.render_bytes(input="git::HEAD", profile=ctx.profile)` 独立渲染另一输入到 `post-render` 而不落盘。详见[元数据与命令行参数](./metadata-and-cli)。
- 执行顺序由入口生效的队列决定。`pre-publish` 中的 `ctx.state` 只在本次构建的同名 Hook 调用之间共享。`ctx.writers` 列出所有未声明只读的发布前步骤。`ctx.destination` 是计划路径，实际成品路径请在 `post-publish` 中读取 `ctx.docx`。

## DOCX 包完整性校验 {#docx-integrity}

Typeast 会校验生成的 DOCX，以及字节 Hook 或 Word 步骤返回的每次替换字节，检查 ZIP 条目与 CRC、`[Content_Types].xml`、`_rels/.rels` 及 `word/document.xml` 根节点与正文结构。

- **脚注图片关系**：Pandoc 生成 DOCX 后，核心 Writer 会立即检查[脚注中的图片](../reference/docx-options#footnote-pictures)；仅当 `word/_rels/footnotes.xml.rels` 缺失该 ID 且 `word/_rels/document.xml.rels` 唯一指向 `word/media/` 中已存在的内部图片时才补齐关系。重写 DOCX 的 Hook 必须保留这些关系。
- `invalid_docx` 表示包结构损坏、脚注图片关系无法解析或[原生图表关联断开](../reference/docx-options#chart-relationships)。通过 `field` 定位受影响的部件，在 `message` 中查看详情。内嵌图片无法解码时也可能只产生 `invalid_image` 警告。发布前失败会保留上一次的成品和报告。

## Windows 桌面 Word 自动化（`requires_word=True`）

桌面 Word Hook 需要 Windows、Microsoft Word 和 `word` 可选依赖（pywin32）。请保留工作区使用的版本约束。以新建项目为例，按环境执行 `uv add "typeast[word]>=0.2.0a14.dev0,<0.3"`、`poetry add "typeast[word]>=0.2.0a14.dev0,<0.3"` 或 `python -m pip install --pre "typeast[word]>=0.2.0a14.dev0,<0.3"`。

`typeast inspect pipeline manuscript/main.md --json` 根据生效队列返回 `requires_word`，不会启动 Word 或检查安装情况。

### 常规 Word 动作

```python
from typeast import hook


@hook.pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # 就地编辑 ctx.document 并返回 None，或返回替换后的 DOCX bytes。
    return None
```

连续的常规 Word 动作共用一个会话。直接在文档上修改时，Word 在回调之间重新分页并保存。返回有改动的字节时会重新打开工作副本。常规动作不启动下文的迭代刷新流程。若修改后需要刷新域，可在队尾安排 [`word-update`](/zh-CN/builtins/word-update)。

在 `hooks.pre-publish` 中，每个动作有自己的状态、用时和 `report`。同一会话的首条调用还包含 `word_session`，其中 `word_actions` 表示本组连续操作数，`timings_seconds` 汇总整个会话的耗时。

### 迭代式 Word 排版与域更新（`layout=True`）

`@renderer.layout` 规则在渲染阶段设置节属性。需要 Word 实际分页结果时，例如跨页续表补题注并同步目录页码，使用 `@hook.pre_publish(..., requires_word=True, layout=True)`。

```python
from typeast import hook
from typeast.workspace import AppliedWordLayout


@hook.pre_publish("my-word-layout", requires_word=True, layout=True)
def my_word_layout(ctx):
    def paginate(saved_bytes, document):
        # 返回值：
        # - None：排版已稳定；
        # - AppliedWordLayout(mirrored_bytes)：原位修改并同步镜像字节（无需重开文档）；
        # - new_docx_bytes：写出并重新打开修改后的 DOCX。
        return None

    return paginate
```

外层 Hook 接收 `ctx.data`，此时 `ctx.document` 为 `None`。它可以返回上例中的分页回调，或返回 `None` 采用默认更新流程。没有分页回调且没有待更新的目录域（`TOC`）时，Typeast 可以跳过启动 Word。即使文档没有 `TOC` 域，显式安排的 `word-update` 也会提供回调。

1. **首次刷新**：Word 分页、更新各文档区域的域（含目录与图表目录），保存后首次调用分页回调。
2. **迭代排版**：稳定时返回 `None`，就地编辑 `document` 后返回 `AppliedWordLayout(mirrored_bytes)`，或返回新 DOCX `bytes` 以写出并重开（返回未改动字节报 `invalid_docx`）。
3. **最终验证**：稳定后再次刷新域，比对各轮总页数与 `TOC` 结果，最后只读重开核对缓存。

可在 `paginate` 上设置可选属性：`max_layout_changes`（默认 `30`）、`accepts_loaded_docx = True`（纯排版轮次复用已加载字节）以及 `page_number_verification = True`（非 `TOC` 域稳定时仅校验页码）。

在[构建报告](../reference/build-report#hook-records)的 `hooks.pre-publish` 中找到对应的分页 Hook。该步骤的 `report` 记录页数 `pages`、各项耗时 `timings_seconds`、轮次 `passes`、`field_update_passes` 与每轮结果 `pass_history`。插件显式写入 `ctx.report` 的同名字段优先。Word 自动化报错时，`field` 标明失败的操作，例如 `word.initial_pagination` 或 `word.save`。

## 发布后动作（`@hook.post_publish`） {#post-publish-result}

发布后动作在 DOCX（`ctx.docx`）与初始 `.build.json`（`ctx.build_report`）落盘后执行。

- 需要启动 Word 时声明 `requires_word=True` 供 `inspect` 发现，并自行管理 Word 会话。
- 没有返回信息时使用 `return None`。只提供说明时返回 `PostPublishResult("已检查")`。若还生成了文件，保存后再返回 `PostPublishResult("已保存", (path,))`。单个路径也需要末尾的逗号。
- `message` 必须是字符串，`outputs` 必须是由 `pathlib.Path` 组成的元组，默认为 `()`。说明和路径都要能编码为 UTF-8。路径不能含空字符（`NUL`）。插件负责保存文件，Typeast 按返回顺序登记路径，不检查文件是否存在。
- 返回值无效时，`invalid_post_publish_result` 的 `field` 指向具体位置，例如 `result.outputs[1]` 表示第二个路径。该次调用的 `message` 和 `outputs` 都会省略。Typeast 单独校验 `ctx.report`，即使统计无效，[构建报告](../reference/build-report#hook-records)和 CLI 仍会列出有效返回值中的产物。
- 动作失败时队列停止，命令返回非零退出码，已发布的 DOCX 保留。若报告更新成功，`hooks.post-publish` 记录失败动作的 `diagnostic`。若更新也失败，CLI 依次列出动作错误、关联错误和报告诊断。

### 记录导航验收结果 {#navigation-checks}

本例核对 `word/document.xml` 中显式内部超链接指向的书签是否存在于同一部件。检查范围不含通过关系引用的链接、域指令和页眉等其他部件。把结果写入 `ctx.report["navigation"]`。

```python
from xml.etree import ElementTree
from zipfile import ZipFile
from typeast import hook


def check_targets(path):
    with ZipFile(path) as package:
        root = ElementTree.fromstring(package.read("word/document.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    names = {item.get(w + "name") for item in root.iter(w + "bookmarkStart")}
    targets = [item.get(w + "anchor") for item in root.iter(w + "hyperlink")
               if item.get(w + "anchor") and not item.get(rel_id)]
    return len(targets), set(targets) - names


@hook.post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["navigation"] = "passed" if count else "not-applicable"
```

先在 `hooks.post-publish` 的 `check-links` 记录中确认 `status` 为 `completed`，再读取 `report.navigation`。没有记录说明该检查未运行。若有多次调用，逐次读取结果。向 `ctx.report` 写入 `failed` 只记录数据，需要中止队列时应抛出异常。

### 用同一套规则检查新成品与已有 DOCX {#document-checks}

将检查逻辑写成独立函数，既可接入 `@hook.post_publish`，也能作为独立脚本复验已有文件：

```python
from pathlib import Path
import sys

from docx import Document
from typeast import PostPublishResult, hook


def check_headings(path):
    doc = Document(path)
    count = sum(p.style.name == "Heading 1" for p in doc.paragraphs)
    if not count:
        raise ValueError("缺少一级标题")
    return count


@hook.post_publish("check-headings")
def check_report(ctx):
    ctx.report["headings"] = check_headings(ctx.docx)
    return PostPublishResult("标题检查通过")


if __name__ == "__main__":
    print(check_headings(Path(sys.argv[1])))
```

在 `Plugin.install(engine)` 中注册 `check_report`，并将 `check-headings` 加入入口的 `build.post-publish` 队列。复查已有文件时运行 `python src/my_plugin/checks.py output/report.docx`。若要在写出 DOCX 前拦截问题，请改用 `@hook.pre_publish` 并设置 `read_only=True`。从 `io` 导入 `BytesIO`，在内存中调用 `check_headings(BytesIO(ctx.data))`，通过后原样返回 `ctx.data`。

## 输出锁与原子发布

- 可丢弃产物统一放入 `output-dir`；[`typeast clean`](../reference/cli#clean) 会清空该目录而不依赖 `.build.json`。
- `parse -o`、`render` 和 `publish` 写出文件时持有工作区共享锁。清理需要独占 `.typeast/locks/outputs.lock`，工作区繁忙时会跳过。普通 `parse` 不获取输出锁。
- 每次发布都会锁定目标路径，替换 DOCX 前校验报告数据。目标被 Word 或其他进程占用时，从 `ctx.docx` 和 `ctx.build_report` 获取实际带编号的文件路径。[`output_renamed` 警告](../reference/build-report#diagnostic-codes)记录原定和实际写出的 DOCX 路径。
