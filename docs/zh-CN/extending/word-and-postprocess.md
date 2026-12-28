# 后处理与 Word 自动化

Typeast 将跨平台的 DOCX 字节后处理（`post-render`、`pre-publish`）与 Windows 桌面 Microsoft Word 自动化（`requires_word=True`、`layout=True`）及发布后动作（`post-publish`）清晰解耦。

## 字节后处理器（`post-render` 与 `pre-publish`）

希望在 `typeast render` 中间预览与正式发布中同时生效的 DOCX 样式/XML 处理请使用 `@post_render`；仅在 `typeast publish` 执行的校验、Git 比对或 Word 步骤请使用 `@pre_publish`。

```python
from typeast import PostRenderContext, post_render


@post_render("inspect-size", summary="Record intermediate DOCX byte size.")
def inspect_size(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

| 阶段 | 可用上下文字段 |
| --- | --- |
| `post-render` | `ctx.meta`、`ctx.data`（DOCX `bytes`）、`ctx.log`、`ctx.report` |
| `pre-publish` | `ctx.data`、`ctx.entry`（入口 `Path`）、`ctx.meta`、`ctx.input`、`ctx.render_bytes`、`ctx.state`、`ctx.profile`、`ctx.destination`（计划输出 `Path`）、`ctx.config_path`、`ctx.writers`（按顺序记录非只读写入者名称的元组）、`ctx.document`（常规 Word 步骤为已打开 COM 文档，其余为 `None`）、`ctx.log`、`ctx.report` |
| `post-publish` | `ctx.meta`、`ctx.workspace`、`ctx.profile`、`ctx.docx`（实际发布的 `Path`）、`ctx.build_report`（实际 `.build.json` 路径）、`ctx.log`、`ctx.report` |

三个阶段都能读取 `pre-render` 后的入口字段，包括源码和 AST 步骤的修改。每个回调通过独立的 `ctx.meta` 视图读取普通字段，使用 `ctx.meta.param("key")` 读取本 Hook 的专用参数，使用 `ctx.meta.inject("key", default=None)` 读取共享值。发布前可以通过 `ctx.render_bytes(input="git:HEAD", profile=ctx.profile)` 将另一个输入渲染到 `post-render`。详见[元数据与命令行参数](./metadata-and-cli)。

- 只读校验或外部动作（如 `close-output`）可声明 `@pre_publish("name", read_only=True)`；若返回了修改后的字节流会导致发布失败（不可与 `requires_word=True` 共用）。
- 执行顺序完全由入口 `build.pre-publish` 列表决定，与插件注册顺序无关。

## DOCX 包校验 {#docx-integrity}

`render_docx()`、工作区渲染和发布都会检查生成的 DOCX。字节 Hook 或 Word 步骤替换文档时，引擎在下一个使用者接收这些字节前再次检查。校验包括 ZIP 条目和 CRC、`[Content_Types].xml` 中的主文档类型、`_rels/.rels` 中的内部主文档关系，以及 `word/document.xml` 的文档根节点和正文。版面、分页和域结果仍由相应的验收步骤核对。

核心 Writer 在 Pandoc 生成 DOCX 后会检查一次[脚注图片](../reference/docx-options#footnote-pictures)。每个内嵌图片 ID 优先在 `word/_rels/footnotes.xml.rels` 中解析。只有脚注表缺少该 ID，且 `word/_rels/document.xml.rels` 中同名 ID 唯一指向 `word/media/` 下实际存在的内部图片时，才复制这条关系。替换 DOCX 的 Hook 需要保留这些关系。

遇到关系缺失且无法补齐、ID 重复、目标指向外部或类型冲突时，`invalid_docx` 的 `path` 指向源文件，`field` 指向相关的包内部件，`message` 包含图片 ID。例如，两张关系表都缺少 `rId7` 时，可在 `word/footnotes.xml` 中定位 `r:embed="rId7"`，再核对两张关系表和目标图片文件。

例如，插件只把 `word/document.xml` 写回一个新 ZIP 时，构建会以 `invalid_docx` 中止，`field` 指向缺失的 `[Content_Types].xml`。发布前失败会保留上一次的 DOCX 和构建报告。`post-publish` 运行时成品已发布，动作失败会停止后续动作，并把结构化诊断写入现有报告的 `post_publish` 记录。

## Windows 桌面 Word 自动化（`requires_word=True`）

桌面 Word Hook 需要 Windows、Microsoft Word 以及 `typeast[word]`（`pywin32`）。按项目环境选择 `uv add "typeast[word]"`、`poetry add "typeast[word]"` 或 `python -m pip install --pre "typeast[word]"` 安装可选依赖。

### 常规 Word 动作

```python
from typeast import pre_publish


@pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # ctx.document 是打开的 Word COM 文档，ctx.data 为当前保存的字节。
    # 可就地修改 ctx.document 并返回 None，或返回替换后的 DOCX bytes。
    return None
```

队列中连续的常规 Word 动作复用同一个 Word 会话，并在相邻步骤之间保存。

### 迭代式 Word 排版与域更新（`layout=True`）

对于依赖真实分页结果的复杂排版（例如跨页续表补题注并同步保证目录页码准确），声明 `requires_word=True, layout=True`：

```python
from typeast import pre_publish
from typeast.workspace.word import AppliedWordLayout


@pre_publish("my-word-layout", requires_word=True, layout=True)
def my_word_layout(ctx):
    def paginate(saved_bytes, document):
        # 检查 `document` 中当前的实际页码位置。
        # 返回值：
        # - None：排版已稳定，不再改动；
        # - AppliedWordLayout(mirrored_bytes)：已直接修改打开文档并同步镜像字节，Word 原地重新分页；
        # - new_docx_bytes：要求构建器写出并重新打开修改后的 DOCX。
        return None

    return paginate
```

Word 排版收敛流程：

1. **首次完整刷新**：Word 先刷新所有文档区域中的域并更新目录与索引，再调用分页回调。
2. **排版迭代轮次**：
   - 返回 `AppliedWordLayout(data)` 时，`data` 必须反映该次就地修改，Word 直接重新分页而无需重开文档。
   - 返回普通 `bytes` 时，构建器写出并重新打开文档。
   - 排版稳定前，域缓存可能仍停留在上次完整刷新结果，回调应以当前实际页码为准；启用 `accepts_loaded_docx` 的回调可收到上次修改的字节镜像。
3. **最终刷新与复核**：
   - 排版稳定后，Word 再次执行完整域/目录刷新并复查回调。
   - 支持 `page_number_verification` 的回调可直接核查目录页码，跳过未变化条目；若复查产生改动则再次触发完整刷新。
   - 最终验收会核对总页数、目录结果以及重新打开文档后保存的域缓存，一切以 Word 最终保存的文件为准。
4. **上限与统计**：
   - 默认最多执行 30 次排版改动，可在回调上设置 `max_layout_changes` 覆盖。
   - 构建报告中，`word_export.passes` 统计全部轮次（含纯排版轮次），`word_export.field_update_passes` 仅统计完整刷新轮次，终端进度信息也会区分二者。

`word_export.timings_seconds` 分别记录启动、打开文件、首次分页、域更新、保存和重开的用时。`pass_history` 逐轮记录轮次 `number`、模式 `mode`（`fields`、`layout` 或 `page-numbers`）、结果 `outcome` 和用时 `elapsed_seconds`。例如，`changed-in-place` 和 `reopened` 分别表示原位修改和重开文件。页码复查后若需要 `full-refresh`，`reason` 会标出原因，如 `page-count` 表示页数变化。最后一轮的 `stable` 记录包含稳定后的页数。每轮用时已包含该轮调用的操作。

Word 自动化错误通过 `field` 标出具体操作，例如 `word.initial_pagination` 或 `word.save`。插件回调失败会保留原始诊断。若有多个排版 Hook，可查看各自 `report` 中的 `word_export` 了解每次会话。

## 发布后动作（`@post_publish`）

发布后动作在 DOCX 与初始 `.build.json` 写出后运行。`ctx.docx` 与 `ctx.build_report` 分别指向这两个文件。

- 需要启动 Word 的发布后动作应声明 `requires_word=True` 供 `inspect` 发现，并自行管理 Word 会话。
- 返回 `PostPublishResult(message, outputs=())` 或 `None`。如果生成了额外文件，将路径放入 `outputs` 元组。
- 某个动作失败时会中止后续动作并返回非零退出码，但已发布的 DOCX 与构建报告完整保留，`post_publish` 字段记录已完成项和失败原因。

### 记录导航验收结果 {#navigation-checks}

没有目录的文档也可能包含内部链接。在 `@post_publish` Hook 中检查 `ctx.docx` 的跳转目标，把结果写入 `ctx.report["word_navigation"]`，并在同一份 Hook 报告里记录检查范围或数量。假设插件中的 `check_targets` 返回已检查的目标数和缺失目标列表，可以这样接入。

```python
@post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["word_navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["word_navigation"] = "passed" if count else "not-applicable"
```

显式报告的 `failed` 优先级最高。仅成功完成的 Hook 可以报告 `passed` 或 `not-applicable`，前者优先。没有验收结果时，`word_navigation` 保持 `not-run`。只写入状态会继续执行队列，需要让命令失败并停止后续动作时应抛出异常。

### 用同一条规则检查新成品和已有 DOCX {#document-checks}

假设报告必须包含一级标题。将检查函数和 Hook 放在插件的 `src/my_plugin/checks.py` 中。Hook 读取 `ctx.docx` 指向的实际成品，即使发布时因文件占用改用了编号文件名，也能检查到本次输出。

```python
from pathlib import Path
import sys

from docx import Document
from typeast import PostPublishResult, post_publish


def check_headings(path):
    doc = Document(path)
    count = sum(p.style.name == "Heading 1" for p in doc.paragraphs)
    if not count:
        raise ValueError("缺少一级标题")
    return count


@post_publish("check-headings")
def check_report(ctx):
    ctx.report["headings"] = check_headings(ctx.docx)
    return PostPublishResult("标题检查通过")


if __name__ == "__main__":
    print(check_headings(Path(sys.argv[1])))
```

在插件的 `install(engine)` 中导入 `from .checks import check_report`，调用 `engine.register(check_report)`，再把 `check-headings` 加入入口的 `build.post-publish` 队列。发布成功后，`.build.json` 中的 `hooks.post-publish` 会记录一级标题数量。需要在写出成品前拦截问题时，改用只读的 `@pre_publish` 检查文档字节。

要复验已有文档，在项目根目录运行 `python src/my_plugin/checks.py output/report.docx`。脚本直接读取该文件，无需重新构建原稿。

## 输出锁与原子发布

插件可将任何阶段生成的可丢弃文件写到工作区的 `output-dir` 下。[`typeast clean`](../reference/cli#clean) 清空整个目录，无需读取发布报告。`PostPublishResult.outputs` 只用于告知用户文件位置。需要保留的交付物应写入或复制到输出目录之外。

- `render` 和 `publish` 可以并发执行。清理通过 `.typeast/locks/outputs.lock` 独占工作区的输出。工作区繁忙时会跳过清理，清理期间新启动的写入操作会报错。
- 各个发布任务还会单独锁定实际输出路径。
- 发布器在整个替换与初始 `.build.json` 写入期间持锁，并在替换 DOCX 前校验报告数据的 JSON 可序列化性（字符串路径、有限数值）。
- 目标被其他发布进程或 Word 占用时，`publish` 自动改用编号文件名（如 `report-1.docx`）并报告实际路径。
- 若初始报告写入失败，构建器会在锁保护下尝试恢复旧 DOCX 或清理新文件。
