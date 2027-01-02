# 使用 Word 更新域

[English](word-update.md) · **简体中文**

在入口配置发布前步骤。需要 Windows、桌面 Microsoft Word 和 `typeast[word]` 依赖。

```yaml
build:
  pre-publish: [word-update]
```

运行 `typeast publish entry.md` 时更新域并保存结果。若已有其他发布步骤，可用 `pre-publish-append` 在队尾追加。检查现有工作区是否已配置包含域更新的布局 Hook，避免重复执行。

`parse` 和 `render` 会在 LOAD 阶段检查配置的 Hook 名称。只有 `publish` 会执行 `word-update`。可用 `typeast inspect pipeline entry.md --json` 查看 `queues.pre-publish` 和 `requires_word`。检查只反映队列声明的依赖，不会启动 Word 或测试它是否可用。用 `typeast publish entry.md --skip-hook word-update` 可在本次发布中跳过这一步，其他 Word 步骤仍会执行。

自定义排版回调通过 `from typeast.workspace import AppliedWordLayout` 导入结果类型。在 Word 中直接修改当前文档后，返回 `AppliedWordLayout(data)`，让下一轮排版检查使用与这次修改一致的文档字节。

## 排查 Word 更新过程

使用 `typeast publish entry.md --progress plain` 记录启动、打开文档、首次分页、更新域、保存和重新打开的过程。若连续 15 秒没有进度更新，请检查是否有被遮挡的 Word 对话框。若 Word 无法创建工作文件，请确认当前用户对 `TEMP`、`TMP` 和 Word 缓存目录有写入权限。等待提示不会中断 Word。

在版本 3 的构建报告里，按顺序查看 `hooks.pre-publish` 数组中的 `word-update`。每次执行各有一条记录。外层 `status` 表示 Hook 是否完成。`report.status` 是域更新结果，`report.pages` 是页数，`report.indices` 是目录域数量。即使 `indices` 为 `0`，显式安排的域更新也会执行。

`report.pass_history` 逐轮记录耗时和继续排版的原因。`report.timings_seconds` 按操作汇总耗时。退出较慢时分别查看 `quit` 和 `release_com`，Word 退出后 Windows 可能仍在释放 COM 资源。若项目还检查成品链接或书签，请查看 `hooks.post-publish` 中对应检查的 `report`。
