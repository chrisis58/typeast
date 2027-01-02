# 关闭旧窗口和打开成品

[English](output.md) · **简体中文**

用入口的 profile 配置交互式发布。

```yaml
profiles:
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
```

运行 `typeast publish 入口.md --profile interactive`。追加步骤保留原发布前队列，发布后列表会替换原列表。

- `close-output` 通过 `win32com` 连接已有的 Word 会话。模块或会话不可用时，原样返回 DOCX。它不会启动 Word，也不会让计划中的 `requires_word` 变为 `true`。
- Hook 按输出目录和主文件名匹配，包括 `main-1` 等编号副本。匹配时不检查扩展名，因此同目录下主文件名相同、扩展名不同的已保存文档也可能关闭。有未保存修改的窗口会保留。
- `open-output` 在发布完成后使用系统默认程序打开实际写出的成品。目标被占用而编号另存时，打开新副本。

只需要其中一个动作时，单独配置对应步骤即可。

## 处理输出冲突

`render --json` 返回 `output_exists` 时，目标 DOCX 路径已被占用。默认路径、`-o` 和其他进程抢先写入的情况都可以换一个文件名重试。如果普通文件占用了父目录，命令会返回 `io_error`，请先修复目录。两类诊断的 `field` 都是 `output`，`path` 指向请求的文件。

## 找到实际发布的副本

运行 `typeast publish entry.md --quiet --json`，查看 `outputs`。即使未启用这两个 Hook，目标被占用时也可能编号另存。只有 DOCX 和报告两个文件名都可用，Typeast 才使用该编号。如果目录中只剩 `main-1.build.json`，Typeast 会跳过该编号，尝试写入 `main-2.docx` 和 `main-2.build.json`。CLI 和报告各记录一次 `output_renamed`，其中 `path` 是请求的路径，`actual_path` 是实际写出的路径。

首次写入报告失败时，Typeast 会尝试恢复原 DOCX 或移除新文件。若回滚也失败，报告错误之后会出现 `output_rollback_failed`。即使 `outputs` 为空，磁盘上的文档也可能与报告不匹配，请在重试前核对两个路径。未成功保存的文件组合不会列入 `outputs`，也不会触发改名警告。

在 Windows 上，若替换 DOCX 的错误和 `output_rollback_failed` 都指向原 DOCX，请检查原文件的只读属性是否已恢复。此时发布停止，不再尝试编号另存。

若发布后 Hook 失败，按顺序查看 `diagnostics`。如果更新报告也失败，报告诊断排在 Hook 错误之后，`path` 指向报告。遇到 `io_error` 时检查写入权限，遇到 `validation_error` 时检查报告能否编码为 UTF-8 JSON。此时命令退出后报告仍可能显示 `running`。

在版本 3 的构建报告中，`hooks.post-publish` 按执行顺序排列。例如 `open-output` 成功时，`message` 说明已请求打开成品，`outputs` 为空数组。动作失败时查看同一条记录的 `error` 和 `diagnostic`。CLI 的 `outputs` 汇总本次命令写出的文件。

即使 `post-publish` 调用失败，也要查看 `outputs`。如果 Hook 返回了有效的产物，但 `ctx.report` 中的统计无效，`validation_error` 会指出 `report` 下的具体字段。最终报告将该次调用标为 `failed`，`report` 置为 `{}`，仍保留 `message` 和 `outputs`。CLI 也会列出这些路径。

如果看到 `invalid_post_publish_result`，请按 `field` 检查插件[返回值](extension-points.zh-CN.md#synchronous-callbacks)。例如，`result.outputs[1]` 表示第二个路径有误。本次调用返回的整组路径都不会登记。DOCX 和此前登记的产物仍然保留。
