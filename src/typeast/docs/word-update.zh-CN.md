# 使用 Word 更新域

[English](word-update.md) · **简体中文**

在入口配置发布前步骤。需要 Windows、桌面 Microsoft Word 和 `typeast[word]` 依赖。

```yaml
build:
  pre-publish: [word-update]
```

运行 `typeast publish 入口.md` 时更新域并保存结果。若已有其他发布步骤，可用 `pre-publish-append` 在队尾追加。检查现有工作区是否已配置包含域更新的布局 Hook，避免重复执行。

`check` 和 `render` 均不会运行发布前队列。
