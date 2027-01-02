# 使用 Word 导出 PDF

[English](export-pdf.md) · **简体中文**

`export-pdf` 是工作区内置的 `post-publish` 动作。需要 Windows、桌面版 Microsoft Word 和 `typeast[word]` 中的 pywin32。默认注册，只有在队列中选中时才启动 Word。

在入口的 YAML 元数据中添加以下配置，再运行 `typeast publish layout.md --profile pdf`。

```yaml
profiles:
  pdf:
    build:
      post-publish: [export-pdf]
```

发布前可以运行 `typeast inspect pipeline layout.md --profile pdf --json`，检查 `queues.post-publish` 是否包含 `export-pdf`。`requires_word: true` 说明所选步骤需要 Word，检查过程不会验证本机是否已安装 Word。

要在导出后打开 DOCX，使用 `post-publish: [export-pdf, open-output]`。该列表会替换原发布后队列。需要把目录、域或分页更新保存到 DOCX 时，在 `pre-publish` 中配置相应步骤，例如 [`word-update`](word-update.zh-CN.md)。

Hook 在独立 Word 实例中只读打开本次发布的 DOCX，先重新分页，确保跨页列表连续编号，再导出 PDF 并关闭文档，不保存更改。`render`、`parse` 和 `inspect` 不执行导出。

- PDF 与实际 DOCX 同目录、同名。例如发布另存为 `layout-1.docx` 时生成 `layout-1.pdf`。成功后原子替换同名 PDF，请将需要保留的副本另存到 `output-dir` 之外。
- 在构建报告的 `hooks.post-publish` 数组中找到 `export-pdf`，查看该次调用的 `outputs` 获取 PDF 路径。若导出或替换失败，已发布的 DOCX 和原有 PDF 保留，报告记录失败，后续动作停止。关闭占用 PDF 的程序后重新发布。
- `typeast clean` 会删除 `output-dir` 内的全部 PDF，包括旧版和手工修改的副本。可先运行 `typeast clean --dry-run` 预览完整列表。

## 排查导出缓慢或失败

若 `diagnostic.field` 指向 `report` 下的统计字段，请先查看本次调用的 `outputs`。即使统计校验失败，已返回的 PDF 路径也会保留。

最终报告的 `elapsed_seconds` 包含 PDF 导出。`timings_seconds` 中的 `Post-publish: export-pdf` 记录导出总用时。`hooks.post-publish` 中的 `export-pdf.report.timings_seconds` 分别记录 Word 启动、打开 DOCX、重新分页（`repaginate`）、导出 PDF、关闭文件、退出 Word 和释放 COM 资源（`release_com`）的耗时。COM 调用失败时会保留对应耗时，在同一条记录的 `diagnostic.field` 中可查看 `word.repaginate` 或 `word.export_pdf` 等字段。请检查被遮挡的 Word 对话框、临时目录的写入权限以及输出目录的可用空间。
