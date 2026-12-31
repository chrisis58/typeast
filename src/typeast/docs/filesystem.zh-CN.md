# 用 `filesystem` 读取工作区文件

[English](filesystem.md) · **简体中文**

`parse`、`inspect pipeline`、`render` 和 `publish` 默认使用 `filesystem` 输入提供器。它直接读取当前工作区，包含已保存的改动和未跟踪的文件。下面两条命令选择相同的输入。

```sh
typeast parse manuscript/main.md --json
typeast parse manuscript/main.md --input filesystem --json
```

入口文件路径直接写在命令中。`filesystem` 不接受选择值。需要读取已提交的版本时用 [`git::HEAD`](git-review.zh-CN.md)。启用 `git-review` 后，仍可把 `filesystem` 目标与 Git 基线比较。

## 路径与快照

- 解析摘要、管线计划和构建报告的 `input` 均为 `{"provider":"filesystem","identity":null}`。诊断保留原路径。在 `pre-publish` 中，`ctx.input.provider` 为 `"filesystem"`，`ctx.input.is_relocated` 为 `False`。调用 `ctx.render_bytes()` 时省略输入也会读取宿主文件。
- `parse -o` 输出标准 Pandoc JSON。`ParsedDocument.to_json()` 的完整快照还会在 `typeast.input` 中记录 `selector: null`。恢复渲染时沿用保存的 AST，从 `from_json(..., config=...)` 指定的宿主读取当前资源。资源指纹变化时给出警告。
- 快照格式版本不符时，`ParsedDocument.from_json()` 报告 `invalid_parsed_document` 并列出所需版本和实际版本。请用原参数重新运行 `typeast.workspace.parse(entry)`，重新应用 AST 编辑，再用 `to_json()` 保存快照。
- 如需接入其他来源，参见[如何选择插件接入点](extension-points.zh-CN.md)。提供器可以直接返回原始 `BuildInput`，用 `relocate(root)` 切换路径，用 `pin(identity, selector=...)` 在重新打开输入时校验版本，也可以组合这两项操作。
