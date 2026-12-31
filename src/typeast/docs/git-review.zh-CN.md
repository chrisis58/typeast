# Git 输入与差异审阅

[English](git-review.md) · **简体中文**

## 用 `git` 读取指定版本

工作区通过 `@input_provider("git")` 注册 `git`。在 `--input git::HEAD` 中，`git` 选择提供器，`HEAD` 指定版本。命令行和 Python 的 `input` 参数都使用 `提供器::选择值` 语法。`--diff-base` 直接接收版本。提供器将版本解析为具体提交，在临时目录中打开该提交的文件，无需切换分支。`original.relocate(root).pin(commit, selector=commit)` 分别重定位路径、固定恢复时的提交。引擎、插件代码和输出位置仍由当前工作区提供。

```sh
typeast inspect inputs
typeast render layout.md --input git::HEAD
```

这会用提交中的入口、配置和资源渲染一份草稿。省略 `--input` 时直接读取工作树。何时需要自定义输入提供器，见[插件接入点指南](extension-points.zh-CN.md)。

## 用 `git-review` 比较文档

在入口选择 `git-review`，按发布队列的顺序将当前 DOCX 与历史基准比较。基准只渲染到 `post-render`，不会执行发布步骤。建议把审阅放在修改文档的其他发布步骤之前。

比较范围是正文段落中的可见内容，包括表格单元格。新增和改动的内容会高亮，删除的内容以批注或红色删除线显示。这些标注不会生成 Word 的修订记录。格式、页面布局、页眉、脚注和域指令不参与比较。

```yaml
build:
  pre-publish: [git-review]
params:
  hook:
    git-review:
      deletions: comments
```

如需按次启用，在入口 frontmatter 或共享 YAML 中加入 `include: typeast::presets/review.yml`。选择 `--profile review` 后，预设会把发布前队列设为 `[git-review]`，并用批注显示删除内容。若工作区已有同名 profile 或还要执行其他步骤，请用 `typeast inspect pipeline layout.md --profile review` 核对合并结果。

以下命令假定上述队列已经生效。若使用预设，请给每条 `publish` 命令加上 `--profile review`，并确保所选目标版本定义了该 profile。

```sh
typeast publish layout.md
typeast publish layout.md --diff-base HEAD~1 --input git::HEAD
typeast publish layout.md --diff-deletions strike
typeast publish layout.md --skip-hook git-review
typeast inspect hooks git-review --json
```

`--diff-base` 和 `--diff-deletions` 由 Hook 自行声明，分别设置本次构建的 `params.hook.git-review.base` 与 `params.hook.git-review.deletions`。省略 `base` 时自动查找 HEAD。显式指定的版本必须能解析到提交。在 YAML 中给形似数字的提交哈希加引号。传入审阅参数不会把 Hook 加入队列。

比较两次提交时，`--input git::HEAD` 选择目标，`--diff-base HEAD~1` 选择基线。Hook 通过 `ctx.render_bytes(input=..., role="baseline")` 调用同一个 `git` 提供器读取基线。省略 `--input` 或显式指定 [`--input filesystem`](filesystem.zh-CN.md) 时，目标来自当前工作树，Hook 仍可从 Git 读取基线。

`parse`、`render` 和 `inspect pipeline` 都可以独立使用 `--input`。只需发布指定版本时，可加 `--skip-hook git-review` 跳过已安排的比较。用 Python 比较两次提交的写法如下。

```python
from typeast.workspace import publish

publish("layout.md", input="git::HEAD", overrides={
    "params": {"hook": {"git-review": {"base": "HEAD~1"}}},
})
```

已有两份 DOCX 时，可以直接比较文件字节，得到标记后的目标文档和统计信息。这条路径无需 Git 仓库或工作区。

```python
from pathlib import Path
from typeast.builtins import compare_docx

baseline = Path("before.docx").read_bytes()
target = Path("after.docx").read_bytes()
annotated, counts = compare_docx(baseline, target)
print(counts["changed_paragraphs"])
```

在 Python 中，`doc = parse("layout.md", input="git::HEAD")` 记录具体提交。即使 `HEAD` 移动，`render_bytes(doc)` 和 `render_bytes(ParsedDocument.from_json(doc.to_json()))` 也会从原提交读取图片等资源。这三个名称都从 `typeast.workspace` 导入。原提交和宿主插件需要保持可用。只有发布时才会执行 `git-review`。

## 定位出错的版本

比较失败时，先看终端里有没有 `baseline`。如果打开或渲染审阅基线时出错，Hook 会把 `input.role` 设为 `baseline`。目标版本的错误没有这个标记。诊断仍保留实际失败的阶段和扩展，例如 `parser` 和 `composable-markdown`。

可以在当前工作区单独检查出错的版本。

```sh
typeast parse layout.md --input git::HEAD~1 --json
typeast inspect pipeline layout.md --input git::HEAD~1 --final --json
```

失败时查看 `diagnostics[].input`。Git 输入的 `input.provider` 为 `git`，`input.identity` 是完整提交哈希。若未能打开该输入，`input.selector` 会记录请求的版本。HEAD 移动后，可用已解析的完整哈希复现问题。`chapters/body.md` 等路径相对于该版本的工作区根目录。上面两条命令将这个版本作为目标单独检查，不执行审阅 Hook。

`parse --json` 成功时也返回已解析的 `input.identity` 和该版本的 `resource_base`。标准 Pandoc JSON 只含资源引用。完整快照在 Git 临时目录关闭前计算本地资源指纹，恢复后在原提交中核对。编辑 AST 后，`doc.to_json()` 从已锁定的提交读取新增的相对引用。输入版本不一致时，保存会报告 `input_mismatch`。外部绝对路径仍指向原文件。

插件可在 PARSE 阶段用 `ctx.resources.add("values.csv")` 声明额外的本地文件。对 Git 临时检出目录中的文件，即使传入绝对路径，`typeast.dependencies` 也会保存提交内的相对路径，保证恢复时读取同一版本。

在 `post-parse` 中，可用 `ctx.view.select("Div.chapter")` 查找子稿。调用 `ctx.resources.add(hit.meta["data_file"], relative_to=hit.path, field="data_file")` 后，若路径无效，`invalid_resource` 会给出提交标识 `input.identity`、子稿相对于仓库根目录的路径和字段名，便于定位到对应版本。

Git 的临时输入目录在本次读取结束后释放。`post-parse` Hook 可以用 `ctx.resource_base / "figures/plot.png"` 检查当前版本中的文件，在 AST 中保留 `figures/plot.png`。避免把临时目录的绝对地址写入快照或 `parse -o` 导出。临时文件由插件管理，可在 `pre-render` 重新生成，待 Writer 读取后再清理。

审阅基线的结构化警告会出现在`publish --json`、发布报告的 `warnings` 和进度事件中，`input.role` 为 `baseline`。查看警告自身的 `input.identity` 和 `path`，即使目标来自另一个提交也能定位到基线。Writer 转换失败时，`pandoc_event` 会在有对应 Pandoc 事件时提供事件名。即使使用 `--quiet`，CLI 也会逐条显示主错误和 `error.related` 中的关联诊断。每条基线错误都保留对应的提交和路径。

## 比较时如何选择 profile

目标先按常规构建规则选择 profile。`git-review` 根据目标的实际选择决定基准使用的配置。两边各自读取对应版本的 frontmatter、引入的 YAML 和工作区默认值，并应用相同的 `--set` 或 Python `overrides`。

| 目标的实际选择 | 基准的处理方式 |
| --- | --- |
| 未选择 profile | 使用基础配置，即使基准的 `build.profile` 指定了默认值 |
| 选择了 `draft`，基准也有 `draft` | 应用基准版本自己的 `draft` 定义 |
| 选择了 `draft`，基准没有 `draft` | 使用基础配置并记录回退原因，忽略基准的其他默认 profile |

`git-review` 的报告用 `target_profile` 和 `base_profile` 记录两边的选择，`null` 表示基础配置。仅在基准缺少目标所选的名称时，报告才会包含 `profile_fallback: missing-in-base`。如果目标本身指定了不存在的名称，构建会报 `unknown_profile`。

## 选择版本与处理快照

默认比较 HEAD 与工作树。工作树干净时，仍从本地文件渲染，报告保留 `target: working-tree`，并将 `target_commit` 记为当前 HEAD 的完整 SHA。仓库中有已暂存、未暂存或未忽略的未跟踪文件时，`target_commit` 为 `null`，会正常渲染基准并比对。Git 忽略的输出等文件不影响判断，请将审阅所需的输入纳入版本管理。

当两个 SHA 一致且此前没有可能修改文档的写入步骤时，Hook 跳过基准渲染，报告记录 `skipped: identical-commits`。没有仓库、Git 命令或首个提交时，自动审阅会跳过。删除内容默认以批注展示，使用 `--diff-deletions strike` 可改成红色删除线。同一队列重复安排审阅时，后续调用记录 `skipped: already-reviewed`。

基准和目标版本都必须在仓库内相同的相对路径下包含入口和带有 `[tool.typeast]` 的 TOML 文件。各版本分别读取自己的 `pyproject.toml` 或 `--config` 指定的文件。缺少文件、缺少配置表或配置无效都会中止审阅。

目标与基准共用宿主工作区的输入提供器及其选项。两个版本使用当前引擎与插件代码，分别按各自的 `options` 初始化渲染扩展。历史配置里的每个 `factory` 及可选的 `path` 都必须与当前工作区已启用的插件一致。Typeast 不会从快照导入 Python 代码。

工作树与提交快照使用相同的模板语法和 Hook 队列规则。只有入口的有效队列能安排 `svg-rasterize` 等步骤。自动审阅和显式审阅遇到无效的渲染配置都会报错。
