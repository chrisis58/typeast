---
title: PackBox Studio 使用手册的图文分页与连续编号
description: 一份 Markdown 排出两版手册。切换版式让折叠图与图注同页，分散在不同小节的 42 个步骤在导出 PDF 后仍连续编号。
---

# PackBox Studio 使用手册的图文分页与连续编号

切换 Typeast 的构建配置，就能用[同一份英文原稿][manual-caption]和九张插图生成 30 页的 Word 版和 31 页的印刷版。

- **印刷版让图与图注同页。** [Word 版][manual-pdf]的纸盒折叠图在第 21 页，图注在第 22 页。[印刷版][manual-print]把五个折叠视图和图注一起排在第 22 页。
- **换了小节，步骤编号仍然连续。** 手册插件让分散的列表共用一套 Word 编号。两版 PDF 的第 6 页都从第 4 步接到第 5 步，后续步骤连续编号至 42。

<!-- @include: @/.vitepress/manual.inc#preview -->

[可编辑 DOCX][manual-docx] · [Word 版 PDF，30 页][manual-pdf] · [印刷版 PDF，31 页][manual-print]

英文手册和插图的作者是 sbarrak。[来源与 MIT 许可][manual-notice]中列出了上游 Markdown、DOCX 和 PDF 的链接。构建时只读取原稿和配图，原版 DOCX 与 PDF 仅供对照。

## 对照两个版本的分页

| 配置 | 成品 | 第 6 部分的起始页 |
| --- | --- | --- |
| `pdf` | [Word 版 PDF][manual-pdf] | 第 24 页，与原版 DOCX 在 Word 中的分页一致。 |
| `print` | [印刷版 PDF][manual-print] | 第 25 页，与上游发布的 PDF 一致。 |

手册插件把插图段落标为 `Manual Plate`。[印刷版配置][manual-defaults]为这个样式启用 `keep-with-next`，让 Word 在分页时把插图和下一段图注一起考虑。相同的规则也用于二、三级标题。正文另启用孤行控制，下边距缩小两磅。字体和 Word 版本也会影响分页。

[`write::instructions` 规则][manual-native]让各段有序列表复用同一个编号 ID。在这份手册的[复排测试][manual-findings-zh]中，Word 刚打开文档就导出 PDF 时，第 5 步曾重新从 1 开始。Typeast 的[内置导出 Hook](../builtins/export-pdf) 会先让 Word 重新分页，再导出 PDF。

## 构建可编辑的手册

<!-- @include: @/.vitepress/manual.inc#versions -->

准备 Git、[uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本，在空目录中执行以下命令。锁文件指定了 PyPI 上的 Typeast 版本。生成 DOCX 无需安装 Word。

```sh
<!-- @include: @/.vitepress/manual.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
```

生成的 `output/PackBox-Studio-User-Manual.docx` 包含 16 张 Word 原生表格，其中三张是第 7 部分的键盘与鼠标速查表。

在安装了桌面 Word 的 Windows 上，可用两种配置导出 PDF。成品位于 `output/` 下，文件名分别为 `PackBox-Studio-User-Manual.pdf` 和 `PackBox-Studio-Print.pdf`。

```sh
uv sync --locked --extra word
uv run --no-sync typeast publish manuscript/main.md --profile pdf
uv run --no-sync typeast publish manuscript/main.md --profile print
```

## 单独修改图注，保留替代文字

在 [main.md][manual-caption] 第 3 部分找到下面的图片和说明。

<!-- @include: @/.vitepress/manual.inc#manual-caption -->

只把加粗的那一行改成 `**Figure 13 — Workspace overview.**`。关闭 DOCX，重新执行发布命令。对照预览第 8 页，查看新文档中界面图下方的图注，再打开图片的替代文字。图注已更新，替代文字仍为 `Figure 13`。

这是手册插件的排版约定。[`transform::chapters` 规则][manual-structure]把紧跟在插图后的独立加粗段落用作图注，同时保留图片本身的说明。

<!-- @include: @/.vitepress/manual.inc#links -->
