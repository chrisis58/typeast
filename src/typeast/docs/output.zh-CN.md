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

- `close-output` 尝试关闭 Word 中已保存的目标文件及编号副本，保留有未保存修改的窗口。它不修改 DOCX 内容。
- `open-output` 在发布完成后使用系统默认程序打开实际写出的成品。目标被占用而编号另存时，打开新副本。

只需要其中一个动作时，单独配置对应步骤即可。
