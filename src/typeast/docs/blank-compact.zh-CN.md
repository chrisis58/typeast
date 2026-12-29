# 清理中文间距

[English](blank-compact.md) · **简体中文**

在 Markdown 解析之后清理紧邻汉字或中文专用标点的普通空格，保留英文词组内部的空格。源文件保持原样。

```yaml
build:
  post-parse: [blank-compact]
```

请在构建入口或工作区默认配置中启用。每个队列项处理一次完整的 Pandoc AST，包含组合入口展开后的全部部件。

## 在插件里检查清理结果

在插件中用 `engine.register(count_spaces)` 注册下面的回调，并将 `build.post-parse` 设为 `[blank-compact, count-spaces]`。第二个 Hook 会记录清理后正文里剩余的 Pandoc `Space` 节点数。

```python
from typeast import PostParseContext, hook, nodes


@hook.post_parse("count-spaces")
def count_spaces(ctx: PostParseContext) -> None:
    ctx.report["spaces"] = sum(1 for _ in nodes(ctx.ast["blocks"], "Space"))
```
