---
title: 投标文件的分册与交叉引用
description: 社区图书馆投标文件用一套章节生成三份文件，分册时重排条款编号，宽表单独横排并延续页码。
---

# 投标文件的分册与交叉引用

同一段技术响应在[合订本][Bid-pdf]中是第 6.1 条，在[技术响应册][Technical-pdf]中是第 1.1 条。两份文件里的 R01 都能跳到这段正文。

- **分册时自动更新引用。** 原稿用 [`req=R01`][answer] 标记响应。Typeast 先按入口组合章节，[投标插件][bid-review]再确定条款号，把响应原文、编号和跳转链接一起填入[逐项响应表][matrix]。
- **宽表单独横排。** 合订本第 24 页是纵向正文。插件为响应表单独分节，第 25、26 页改为横向，页码连续。翻到第 26 页，六列的表头会再次出现。

本例的[采购背景][tender-brief]、机构和报价均为虚构。原稿、插图、数据和插件均采用 [MIT 许可证][tender-license]。

<!-- @include: @/.vitepress/tender.inc#preview -->

## 选择分册

| 文件 | 入口 | 可编辑的 Word 文档 | Word 导出的 PDF |
| --- | --- | --- | --- |
| 合订本 | [main.md][combined] | [Library-Bid.docx][Bid-docx] | [26 页][Bid-pdf] |
| 商务报价册 | [commercial.md][commercial] | [Library-Price.docx][Price-docx] | [7 页][Price-pdf] |
| 技术响应册 | [technical.md][technical] | [Library-Technical.docx][Technical-docx] | [21 页][Technical-pdf] |

合订本通过 [`.compose` 链接](../guide/writing-and-composition)依次引入四部分内容。

<!-- @include: @/.vitepress/tender.inc#combined -->

商务报价册只引入前两部分。技术响应册引入封面与目录、技术与交付、响应矩阵，即使缺少报价 CSV 也能单独构建。工作区插件按实际引入顺序编排章号、表号和图号。

## 复用版式

合订本使用 [25 个 Word 命名样式][bid-styles]。[工作区渲染规则][bid-format]分三步处理宽表。`transform::bid-volume` 标明节的范围，`write::bid-table` 把表头标为跨页重复，`layout::bid-page` 根据这一节的 `wide` 参数设置纸张方向。

[跨馆归还时序图][transfer]和[故障恢复时间轴][recovery]均可直接编辑 SVG 源文件。[SVG 栅格化钩子](../builtins/svg-rasterize)将两图转为 PNG 嵌入 Word。`write::bid-figure` 让插图与图题保持同页。另一种图表排版方式见[期刊论文示例](./article)。

## 本地构建

<!-- @include: @/.vitepress/tender.inc#versions -->

准备 Python 3.10 或更高版本、[uv](https://docs.astral.sh/uv/) 和宋体或思源宋体等中文字体。在空目录中运行以下命令。

```sh
<!-- @include: @/.vitepress/tender.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
uv run --locked typeast publish manuscript/commercial.md
uv run --locked typeast publish manuscript/technical.md
```

在 `output/` 中打开成品。生成 DOCX 无需安装 Word。若目录页码显示为横线，可在桌面 Word 中按 Ctrl+A 全选，再按 F9 更新域。预览文件使用工作区的 `pdf` 配置在 Windows 桌面 Word 中导出，字体不同可能影响分页。

## 动手改两处

### 修改培训单价

将 [items.csv][items] 中 P08 的单价从 `1625.50` 改为 `1625.75`，重新发布 `manuscript/commercial.md`。四场培训合计增加 1 元。查看新版商务报价册第 3–5 页，投标函、开标一览表和分项报价表中的总价应同时从 151,712.00 元变成 151,713.00 元。

[`bid-data` 解析器][bid-data]以分为单位计算金额，生成 Pandoc 表格。[`bid-review` 钩子][bid-review]在解析结束后读取合计金额，填入各处的大小写金额。

### 修改一项技术响应

在 [scope.md][answer] 中改写方括号里的句子，保留需求编号。

<!-- @include: @/.vitepress/tender.inc#answer -->

重新发布 `manuscript/technical.md`。[逐项响应表][matrix]中的 R01 行会引用新句子，点击“详见”列的编号可跳回相应条款。要查看漏答提示，去掉 `{.answer req=R01}` 后运行以下命令。

```sh
uv run --locked typeast parse manuscript/technical.md
```

钩子会在排版前对照[需求清单][requirements]核对逐项响应。重新发布前记得恢复标记。

<!-- @include: @/.vitepress/tender.inc#links -->
