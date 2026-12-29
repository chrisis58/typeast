# 内置扩展

Typeast 的 wheel 内含解析器、选择器规则、生命周期 Hook 和中英双语帮助。下列命令均可离线运行。

::: tip 单一事实来源（Single Source of Truth）
本栏目下的每一篇内置扩展详情页，均直接同步自 Python 包内的 `src/typeast/docs/`——与 `typeast inspect` 在本地离线展示的 Markdown 完全一致。
:::

## 命令行离线查询

```sh
typeast inspect                                              # 浏览全部已注册扩展
typeast inspect --builtins                                   # 仅查看内置扩展（忽略当前工作区插件）
typeast inspect parsers composable-markdown --lang zh-CN     # 原稿语法、组合与 AST
typeast inspect renderer transform::running-title --lang zh-CN# 页眉标题与章节导出
typeast inspect renderer transform::section --lang zh-CN     # 独立分节与分页方式
typeast inspect renderer write::keep-together --lang zh-CN   # Word 同页组
typeast inspect renderer layout::page-layout --lang zh-CN    # 页眉与页码
typeast inspect hooks word-update --json                     # 获取 JSON 结构化详情
```

## 解析器与渲染器

| 扩展 | 分类 | 默认加载位置 | 简介 |
| --- | --- | --- | --- |
| [Composable Markdown 解析器](./composable-markdown) | 解析器 | `RenderEngine` | 读取 Pandoc Markdown，处理[组合链接](./compose)与资源路径，生成一棵 AST |
| [running-title](./running-title) | Transform | `RenderEngine` | 离开 `:root` 时计算默认页眉标题 |
| [section](./section) | Transform | `RenderEngine` | 标记独立节，可选是否另起一页 |
| [keep-together](./keep-together) | Write | `RenderEngine` | 将 `Div.keep-together` 内的段落和表格尽量排在同一页 |
| [table-header](./table-header) | Write | `RenderEngine` | 为设置了样式的表格绘制表头横线 |
| [page-defaults](./layout) | Layout | `RenderEngine` | 读取文档默认的页眉与页码设置 |
| [`page-layout`](./layout) | 布局 | `RenderEngine` | 按节配置页眉（固定文字、STYLEREF 标题域、左右制表对齐）与页码格式 |

## 生命周期 Hook

| Hook | 所属阶段 | 运行前提 | 简介 |
| --- | --- | --- | --- |
| [`blank-compact`](./blank-compact) | `post-parse` | 跨平台 | 删除紧邻汉字和中文专用标点的普通空格 |
| [`numbered-references`](./numbered-references) | `post-parse` | 跨平台 | 按 Pandoc 结构识别图、表和公式，为空文本引用链接补入编号 |
| [`svg-rasterize`](./svg-rasterize) | `pre-render` | 跨平台（`resvg-py`、`Pillow`） | 将本地 SVG 图片按文件去重转为高清 PNG 嵌入 DOCX |
| [`git-review`](./git-review) | `pre-publish` | Git | 将当前渲染结果与 Git 历史提交对比，在 Word 中以批注或删除线标注差异 |
| [`word-update`](./word-update) | `pre-publish` | Windows + Word（`typeast[word]`） | 刷新全篇所有文档区域的 Word 域与目录 |
| [`close-output`](./output) | `pre-publish` | Windows + Word（`typeast[word]`） | 发布前尝试关闭已保存的目标 Word 窗口（含编号副本） |
| [`export-pdf`](./export-pdf) | `post-publish` | Windows + Word（`typeast[word]`） | 使用桌面 Word 为已发布 DOCX 导出同名 PDF |
| [`open-output`](./output) | `post-publish` | 系统默认程序 | 使用系统默认应用打开本次实际发布的成品 |

## 默认注册范围

- 从 `typeast` 导入 `RenderPipeline`，只使用自己注册的扩展。
- 从 `typeast` 导入 `RenderEngine`，使用上表中的解析器、选择器规则和渲染阶段的 Hook。
- 从 `typeast.workspace` 导入 `WorkspaceEngine`，额外加载 `git`、`git-review`、`word-update`、`close-output`、`export-pdf`、`open-output` 以及 `[tool.typeast]` 中声明的插件。

单独使用辅助函数时，[从 `typeast.builtins` 导入](../reference/python-api#public-imports)。仅导入辅助函数不会改变管线的注册内容。

所有 Hook 注册后仅用于发现与校验，只有在入口有效 `build` 队列中显式选中时才会执行。
