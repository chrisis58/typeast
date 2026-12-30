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
