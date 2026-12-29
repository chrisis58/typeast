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
| `post-render` | `ctx.meta`、`ctx.data`（DOCX `bytes`）、`ctx.log`、`ctx.report` |
| `pre-publish` | `ctx.data`、`ctx.entry`、`ctx.meta`、`ctx.input`、`ctx.render_bytes`、`ctx.state`、`ctx.profile`、`ctx.destination`、`ctx.config_path`、`ctx.writers`、`ctx.document`（常规 Word 步骤为已打开 COM 文档，其余为 `None`）、`ctx.log`、`ctx.report` |
| `post-publish` | `ctx.meta`、`ctx.workspace`、`ctx.profile`、`ctx.docx`（实际发布 `Path`）、`ctx.build_report`（实际 `.build.json` `Path`）、`ctx.log`、`ctx.report` |

- 只读校验或外部动作（如 `close-output`）应声明 `@hook.pre_publish("name", read_only=True)`；若返回改动后的字节流会导致发布失败，且不可与 `requires_word=True` 共用。
- 在 `pre-publish` 中可通过 `ctx.render_bytes(input="git:HEAD", profile=ctx.profile)` 独立渲染另一输入到 `post-render` 而不落盘。详见[元数据与命令行参数](./metadata-and-cli)。
- 执行顺序完全由入口 `build` 队列决定，与插件注册顺序无关。

## DOCX 包完整性校验 {#docx-integrity}

Typeast 会校验生成的 DOCX，以及字节 Hook 或 Word 步骤返回的每次替换字节，检查 ZIP 条目与 CRC、`[Content_Types].xml`、`_rels/.rels` 及 `word/document.xml` 根节点与正文结构。

- **脚注图片关系**：Pandoc 生成 DOCX 后，核心 Writer 会立即检查[脚注中的图片](../reference/docx-options#footnote-pictures)；仅当 `word/_rels/footnotes.xml.rels` 缺失该 ID 且 `word/_rels/document.xml.rels` 唯一指向 `word/media/` 中已存在的内部图片时才补齐关系。重写 DOCX 的 Hook 必须保留这些关系。
- **诊断定位**：关系缺失且无法补齐、重复、指向外部、类型冲突或包结构损坏都会以 `invalid_docx` 中止构建，在 `path`、`field`（受损包内部件）与 `message`（图片 ID）中指明原因。发布前失败会完整保留上一次的 DOCX 与构建报告。

## Windows 桌面 Word 自动化（`requires_word=True`）

桌面 Word Hook 需要 Windows、Microsoft Word 与 `typeast[word]`（`pywin32`），按环境执行 `uv add "typeast[word]"`、`poetry add "typeast[word]"` 或 `python -m pip install --pre "typeast[word]"` 安装。

### 常规 Word 动作

```python
from typeast import hook


@hook.pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # 就地编辑 ctx.document 并返回 None，或返回替换后的 DOCX bytes。
    return None
```

队列中连续的常规 Word 动作复用同一 Word 会话，并在步骤间保存。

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

排版收敛流程：

1. **首次完整刷新**：Word 先刷新所有文档区域中的域与目录，再调用回调。
2. **排版迭代**：返回 `AppliedWordLayout(data)` 原地重排，或返回 `bytes` 写出并重开（中间轮次以当前实际页码为准；需接收上次镜像字节可启用 `accepts_loaded_docx`）。默认最多 30 次改动（可通过 `max_layout_changes` 调整）。
3. **最终刷新与复核**：排版稳定后执行完整域/目录刷新，支持可选的 `page_number_verification` 回调，并在重开文档后核验总页数与保存的缓存。

逐项操作用时（`word_export.timings_seconds`）、轮次统计（`passes`、`field_update_passes`）与每轮结果（`pass_history`）均记入[构建报告](../reference/build-report)。Word 自动化报错会在 `field` 中标出具体操作（如 `word.initial_pagination`、`word.save`）。

## 发布后动作（`@hook.post_publish`）

发布后动作在 DOCX（`ctx.docx`）与初始 `.build.json`（`ctx.build_report`）落盘后执行。

- 需要启动 Word 时声明 `requires_word=True` 供 `inspect` 发现，并自行管理 Word 会话。
- 返回 `PostPublishResult(message, outputs=())` 或 `None`，在 `outputs` 元组列出生成的额外文件路径。
- 任一动作失败会停止后续队列并返回非零退出码，已发布的 DOCX 保留，`.build.json` 的 `post_publish` 记录失败原因与结构化 `diagnostic`。

### 记录导航验收结果 {#navigation-checks}

在 `@hook.post_publish` 中核验成品的内部链接与书签，并将状态写入 `ctx.report["word_navigation"]`：

```python
from typeast import hook


@hook.post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["word_navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["word_navigation"] = "passed" if count else "not-applicable"
```

状态优先级为 `failed` > `passed` > `not-applicable`（默认 `not-run`）。需要中止队列并让命令失败时应抛出异常。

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

在 `Plugin.install(engine)` 中注册 `check_report` 并加入入口 `build.post-publish`（如需在写盘前阻断，改用 `read_only=True` 的 `@hook.pre_publish`）。复验已有文件时直接运行 `python src/my_plugin/checks.py output/report.docx`。

## 输出锁与原子发布

- 可丢弃产物统一放入 `output-dir`；[`typeast clean`](../reference/cli#clean) 会清空该目录而不依赖 `.build.json`。
- `render` 与 `publish` 支持并发；清理通过 `.typeast/locks/outputs.lock` 独占工作区输出，有活跃构建时自动跳过。
- 每次发布单独锁定目标路径，替换 DOCX 前校验 `.build.json` 的 JSON 可序列化性；目标被 Word 或其他进程占用时自动切换编号文件名（`report-1.docx`），初始报告写入失败时在锁内尝试回滚。
