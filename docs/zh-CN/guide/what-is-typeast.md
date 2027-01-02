# 什么是 Typeast

Typeast 把 Markdown 原稿排成可编辑的 Word 文档。写学位论文、研究报告或技术规范时，你可以分章维护正文、插图和引用，在一处设置整份文档的字体、间距和页面布局。

## 为什么选择 Typeast？

假设三个人合写一份研究报告，每人负责一章。定稿时，编辑要求统一调整标题的段前间距。只要改一次[共享样式](./styling-and-layout)，三章就会一起更新。审阅者拿到 DOCX 后，仍然可以在 Word 里直接修改文字和表格。

- **调整章节顺序**时，在[入口文件](./writing-and-composition)中移动链接即可，各章的文件位置保持不变。
- **维护图表和公式引用**时，可以启用[自动编号](/zh-CN/builtins/numbered-references)。文献引用由 Pandoc 根据文献库排版。
- **协作审稿**时，作者和 [AI Agent](./working-with-agents) 可以在 Git 中核对原稿改动。习惯使用 Word 的审阅者可以查看[带标记的差异稿](/zh-CN/builtins/git-review)。

可以先看[期刊论文](../examples/article)如何对齐公式编号、[投标文件](../examples/tender)如何更新条款引用，以及[使用手册](../examples/manual)如何让图和图注同页。需要定期换数据或为不同读者排版时，可以对照两期[统计月报](../examples/report)和三版[算术试卷](../examples/exam)。

## Typeast 如何工作？

**Markdown → Pandoc AST → DOCX**

Typeast 将各章组合成一棵表示文档结构的树，称为抽象语法树（AST）。树中保留了标题的层级、表格的行列等信息。Typeast 按项目设置应用排版规则，借助 Pandoc 生成可在 Word 中编辑的标题和表格。

使用内置规则即可在 Windows、macOS 或 Linux 上生成 DOCX。只有在需要[用 Word 刷新目录](/zh-CN/builtins/word-update)等可选操作时，才需要 Windows 和桌面版 Word。

## 工作区一览

在[默认工作区](./getting-started)里，`manuscript/main.md` 按阅读顺序列出两章。

```markdown
[项目概览](chapters/overview.md){.compose}

[后续计划](chapters/next-steps.md){.compose}
```

要修改正文，打开 `manuscript/chapters/` 下的章节文件。要统一调整样式，编辑 `manuscript/defaults.yml`。使用 uv 时，在工作区根目录运行以下命令发布整份文档。

```sh
uv run typeast publish manuscript/main.md
```

打开 `output/main.docx`，可以看到「项目概览」中的读书活动时间表和第二章「后续计划」。[构建报告](../reference/build-report)与它位于同一目录。Word 中的修改不会自动同步到原稿。重新发布前，请把采纳的修改写回源文件。

## 下一步

- 跟着[快速开始](./getting-started)创建工作区，生成并修改第一份 Word 文档。
- 在[正文写作与多文件组合](./writing-and-composition)中了解插图、表格、公式和文献的写法。
- 查看[工作区与配置](./workspace-and-config)，了解如何共享样式、切换草稿和正式版。
- 需要自定义排版时，参考[从零开发插件](../extending/plugin-tutorial)。
