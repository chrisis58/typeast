# 使用 Word 导出 PDF

[English](export-pdf.md) · **简体中文**

`export-pdf` 是工作区内置的 `post-publish` 动作。需要 Windows 桌面 Microsoft Word 和 `typeast[word]` 中的 pywin32。默认注册，只有在队列中选中时才启动 Word。

在入口的 YAML 元数据中添加以下配置，再运行 `typeast publish layout.md --profile pdf`。

```yaml
profiles:
  pdf:
    build:
      post-publish: [export-pdf]
```

要在导出后打开 DOCX，使用 `post-publish: [export-pdf, open-output]`。该列表会替换原发布后队列。需要更新目录、域或分页时，在 `pre-publish` 中配置相应步骤。

钩子在独立 Word 实例中只读打开本次发布的 DOCX，直接导出 PDF 并关闭文档，不保存更改。它不调用工作区验收器。`render`、`check` 和 `inspect` 不执行导出。

- PDF 与实际 DOCX 同目录、同名。例如发布另存为 `layout-1.docx` 时生成 `layout-1.pdf`。成功后原子替换同名 PDF，请将需要保留的副本另存到 `output-dir` 之外。
- 构建报告的 `post_publish[].outputs` 记录 PDF 路径。若导出或替换失败，已发布的 DOCX 和原有 PDF 保留，报告记录失败，后续动作停止。关闭占用 PDF 的程序后重新发布。
- `typeast clean` 会删除 `output-dir` 内的全部 PDF，包括旧版和手工修改的副本。可先运行 `typeast clean --dry-run` 预览完整列表。
