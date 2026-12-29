# 使用 Word 更新域

[English](word-update.md) · **简体中文**

在入口配置发布前步骤。需要 Windows、桌面 Microsoft Word 和 `typeast[word]` 依赖。

```yaml
build:
  pre-publish: [word-update]
```

运行 `typeast publish 入口.md` 时更新域并保存结果。若已有其他发布步骤，可用 `pre-publish-append` 在队尾追加。检查现有工作区是否已配置包含域更新的布局 Hook，避免重复执行。

`parse` 和 `render` 会在 LOAD 阶段检查配置的 Hook 名称。只有 `publish` 会执行 `word-update`。

自定义排版回调通过 `from typeast.workspace import AppliedWordLayout` 导入结果类型。在 Word 中直接修改当前文档后，返回 `AppliedWordLayout(data)`，让下一轮排版检查使用与这次修改一致的文档字节。

## 排查 Word 更新过程

使用 `typeast publish 入口.md --progress plain` 记录启动、打开文档、首次分页、更新域、保存和重新打开的过程。若连续 15 秒没有进度更新，请检查是否有被遮挡的 Word 对话框。若 Word 无法创建工作文件，请确认当前用户对 `TEMP`、`TMP` 和 Word 缓存目录有写入权限。等待提示不会中断 Word。

构建报告中，`word_export.timings_seconds` 按操作汇总用时。退出较慢时可分别查看 `quit` 和 `release_com`。Word 退出后，Windows 可能仍在释放 COM 资源。`word_export.pass_history` 逐轮记录用时及继续排版的原因。`word_toc_update` 描述目录更新情况。在发布后 Hook 报告最终文件的链接或书签检查结果之前，`word_navigation` 保持 `not-run`。
