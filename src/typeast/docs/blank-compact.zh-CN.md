# 清理中文间距

[English](blank-compact.md) · **简体中文**

在 Markdown 解析之后清理紧邻汉字或中文专用标点的普通空格，保留英文词组内部的空格。源文件保持原样。

```yaml
build:
  post-parse: [blank-compact]
```

在入口或工作区默认配置中启用。Hook 处理组合后的正文，包括标题、表格单元格和图片替代文字，也会整理入口与组合来源的 `keywords` 列表中的字符串。其他元数据、代码和公式内容保持原样。

例如，`中文 API guide` 会变为 `中文API guide`。汉字或中文标点两侧的普通空格会被移除，即使相邻文字带有加粗格式或链接。换行和不换行空格会保留。

## 在插件里检查清理结果

在插件中用 `engine.register(count_spaces)` 注册下面的回调，并将 `build.post-parse` 设为 `[blank-compact, count-spaces]`。第二个 Hook 会记录清理后正文里剩余的 Pandoc `Space` 节点数。

```python
from typeast import PostParseContext, hook, nodes


@hook.post_parse("count-spaces")
def count_spaces(ctx: PostParseContext) -> None:
    ctx.report["spaces"] = sum(1 for _ in nodes(ctx.ast["blocks"], "Space"))
```
