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

运行 `typeast publish entry.md --quiet --json`，查看 `outputs`。即使未启用这两个 Hook，目标被占用时也可能另存为 `main-1.docx` 和 `main-1.build.json`。CLI 和报告各记录一次 `output_renamed` 警告。其中 `path` 是请求的 DOCX 路径，`actual_path` 是实际写出的副本。首次写报告失败时，Typeast 回滚 DOCX，不发出改名警告。

若发布后 Hook 失败，按顺序查看 `diagnostics`。如果更新报告也失败，报告诊断排在 Hook 错误之后，`path` 指向报告。遇到 `io_error` 时检查写入权限，遇到 `validation_error` 时检查报告能否编码为 UTF-8 JSON。此时命令退出后报告仍可能显示 `running`。
