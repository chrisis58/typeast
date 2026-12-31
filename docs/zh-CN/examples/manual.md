---
title: 复排 PackBox Studio 使用手册
description: 从一份 Markdown 生成带插图的 Word 使用手册，修改图注，核对跨页步骤编号，对照两种 PDF 的分页。
---

# 复排 PackBox Studio 使用手册

翻到 [Word 版 PDF][manual-pdf] 第 21 页，纸盒折叠过程的五个视图排在页末，图注到了第 22 页。再看[印刷版 PDF][manual-print] 第 22 页，插图和图注排在了一起。两版使用[同一份原稿][manual-caption]和九张 PNG。

<!-- @include: @/.vitepress/manual.inc#preview -->

[可编辑 DOCX][manual-docx] · [Word 版 PDF，30 页][manual-pdf] · [印刷版 PDF，31 页][manual-print]

英文手册和插图的作者是 sbarrak。[来源与 MIT 许可][manual-notice]中列出了上游 Markdown、DOCX 和 PDF 的链接。构建时只读取原稿和配图，原版 DOCX 与 PDF 仅供对照。

## 构建可编辑的手册

<!-- @include: @/.vitepress/manual.inc#versions -->

准备 Git、[uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本，在空目录中执行以下命令。锁文件指定了 PyPI 上的 Typeast 版本。生成 DOCX 无需安装 Word。

```sh
<!-- @include: @/.vitepress/manual.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
```

打开 `output/PackBox-Studio-User-Manual.docx`，试着修改第 7 部分速查表中的一个快捷键。全书共有 16 张 Word 原生表格，其中三张在这一节。需要长期保留的修改请写回 Markdown，以免重新构建时被覆盖。

## 单独修改图注，保留替代文字

在 [main.md][manual-caption] 第 3 部分找到下面的图片和说明。

<!-- @include: @/.vitepress/manual.inc#manual-caption -->

只把加粗的那一行改成 `**Figure 13 — Workspace overview.**`。关闭 DOCX，重新执行发布命令。对照预览第 8 页，查看新文档中界面图下方的图注，再打开图片的替代文字。图注已更新，替代文字仍为 `Figure 13`。

这是手册插件的排版约定。[`transform::chapters` 规则][manual-structure]把紧跟在插图后的独立加粗段落用作图注，同时保留图片本身的说明。

## 对照两个版本的分页

在安装了桌面 Word 的 Windows 上，进入同一目录，分别运行两种配置。若要和仓库预览对照，请先撤销刚才的图注修改。

```sh
uv sync --locked --extra word
uv run --no-sync typeast publish manuscript/main.md --profile pdf
uv run --no-sync typeast publish manuscript/main.md --profile print
```

| 配置 | `output/` 中的 PDF | 核对位置 |
| --- | --- | --- |
| `pdf` | `PackBox-Studio-User-Manual.pdf` | 第 6 部分从第 24 页开始，与原版 DOCX 在 Word 中的分页一致。 |
| `print` | `PackBox-Studio-Print.pdf` | 第 6 部分从第 25 页开始，与上游发布的 PDF 一致。 |

[印刷版配置][manual-defaults]让插图和部分标题与下一段同页，为正文启用孤行控制，并将下边距缩小两磅。字体和 Word 版本不同，实际分页可能有差异。

[`write::instructions` 规则][manual-native]让 42 个操作步骤共用同一套编号。内置的 [PDF 导出 Hook](../builtins/export-pdf) 会让 Word 在导出前重新分页。打开两份 PDF 的第 6 页，检查第 4 步之后是否接着第 5 步。两版与各自原件的差异见[复排记录][manual-findings-zh]。

<!-- @include: @/.vitepress/manual.inc#links -->
