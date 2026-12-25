# 清理中文间距

[English](blank-compact.md) · **简体中文**

在 Markdown 解析之后清理紧邻汉字或中文专用标点的普通空格，保留英文词组内部的空格。源文件保持原样。

```yaml
build:
  post-parse: [blank-compact]
```

请在构建入口或工作区默认配置中启用。每个队列项处理一次完整的 Pandoc AST，包含组合入口展开后的全部部件。
