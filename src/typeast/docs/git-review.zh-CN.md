# Git 差异审阅

[English](git-review.md) · **简体中文**

在入口选择 `git-review`，按发布队列的顺序将当前 DOCX 与历史基准比较。基准只渲染到 `post-render`，不会执行发布步骤。建议把审阅放在修改文档的其他发布步骤之前。

```yaml
build:
  pre-publish: [git-review]
```

```text
typeast publish layout.md
typeast publish layout.md --diff-base HEAD~1 --diff-target HEAD
typeast publish layout.md --no-diff
```

两次构建采用目标入口选中的 profile 和同一组 `--set` 或 Python `overrides` 参数。各版本使用各自的 frontmatter 和默认配置。若历史基准没有目标入口选择的 profile，Typeast 会记录提示并采用该基准的基础配置。

默认比较 HEAD 与工作树。工作树干净时，仍从本地文件渲染，报告保留 `target: working-tree`，并将 `target_commit` 记为当前 HEAD 的完整 SHA。仓库中有已暂存、未暂存或未忽略的未跟踪文件时，`target_commit` 为 `null`，会正常渲染基准并比对。Git 忽略的输出等文件不影响判断，请将审阅所需的输入纳入版本管理。

当目标与基准 SHA 相同且审阅之前没有可能修改文档的发布步骤时，跳过基准渲染和比对，报告记录 `skipped: identical-commits`。此规则也适用于显式指定的目标提交。没有仓库或提交时自动跳过。删除内容默认以批注展示，使用 `--diff-deletions strike` 改为删除线。`--no-diff` 跳过比对，不能同时指定其他差异选项。

基准和目标版本都必须在仓库内相同的相对路径下包含入口和带有 `[tool.typeast]` 的 TOML 文件。各版本分别读取自己的 `pyproject.toml` 或 `--config` 指定的文件。缺少文件、缺少配置表或配置无效都会中止审阅。比较旧项目时，请选择已迁移的提交作为基准或目标。工作树迁移后，在新配置提交到 HEAD 前，可用 `--no-diff` 跳过审阅。

对于声明了 `path` 的本地插件，审阅使用当前工作区的 Python 代码，按各版本的 `options` 初始化。历史配置中的 `factory` 和 `path` 必须与当前工作区启用的声明一致。Typeast 不会从 Git 快照导入本地插件。

兼容旧快照时，若组合入口没有声明 `pre-render` 且子模板曾启用 `svg-rasterize`，历史渲染会对全文运行一次 SVG 转换。当前工作树只使用入口的有效队列。
