# 内置扩展

Typeast 的 wheel 内含两种输入提供器、解析器、选择器规则、生命周期 Hook 和中英双语帮助。下列命令均可离线运行。

::: tip 查阅与安装版本一致的帮助
本站和 `typeast inspect` 的扩展帮助均来自 `src/typeast/docs/`。若安装版本与网站版本不同，请用 CLI 查看随当前版本分发的帮助。
:::

先按任务查阅[插件接入点职责表](./extension-points)，判断有哪些内置扩展可以复用。[插图示例](../extending/lifecycle-and-hooks#choosing-an-extension)展示了三个内置扩展如何配合。

## 命令行离线查询

```sh
typeast inspect                                              # 浏览全部已注册扩展
typeast inspect --builtins                                   # 仅查看内置扩展（忽略当前工作区插件）
typeast inspect inputs filesystem --lang zh-CN               # 查看默认输入的行为
typeast inspect inputs git --lang zh-CN                      # 查看如何选择指定提交作为输入
typeast inspect parsers composable-markdown --lang zh-CN     # 原稿语法、组合与 AST
typeast inspect renderer transform::running-title --lang zh-CN # 页眉标题与章节导出
typeast inspect renderer transform::section --lang zh-CN     # 独立分节与分页方式
typeast inspect renderer write::keep-together --lang zh-CN   # Word 同页组
typeast inspect renderer layout::page-layout --lang zh-CN    # 页眉与页码
typeast inspect hooks word-update --json                     # 获取 JSON 结构化详情
```

可离线打开已安装包中的 `typeast/docs/extension-points.zh-CN.md`，也可以用 Python 输出整份指南。

```sh
python -c "from importlib.resources import files; print(files('typeast').joinpath('docs', 'extension-points.zh-CN.md').read_text(encoding='utf-8'))"
```

## 输入提供器

默认的 [`filesystem`](./filesystem) 直接读取工作区文件。读取历史提交时用 [`git`](./git-review)。若定稿另存于归档目录，可参考[自定义输入提供器示例](../extending/metadata-and-cli#input-providers)。

## 解析器与渲染器

| 扩展 | 分类 | 默认加载位置 | 简介 |
| --- | --- | --- | --- |
| [Composable Markdown 解析器](./composable-markdown) | 解析器 | `RenderEngine` | 读取 Pandoc Markdown，处理[组合链接](./compose)与资源路径，生成一棵 AST |
| [`running-title`](./running-title) | Transform | `RenderEngine` | 离开 `:root` 时计算默认页眉标题 |
| [`section`](./section) | Transform | `RenderEngine` | 标记独立节，可选是否另起一页 |
| [`keep-together`](./keep-together) | Write | `RenderEngine` | 将 `Div.keep-together` 内的段落和表格尽量排在同一页 |
| [`table-header`](./table-header) | Write | `RenderEngine` | 为设置了样式的表格绘制表头横线 |
| [`page-defaults`](./layout) | Layout | `RenderEngine` | 读取文档默认的页眉与页码设置 |
| [`page-layout`](./layout) | Layout | `RenderEngine` | 按节配置页眉（`text` 固定文字、`heading` 标题域或 `left`/`right` 左右对齐）与页码格式 |

## 生命周期 Hook

| Hook | 所属阶段 | 运行前提 | 简介 |
| --- | --- | --- | --- |
| [`blank-compact`](./blank-compact) | `post-parse` | 跨平台 | 删除紧邻汉字和中文专用标点的普通空格 |
| [`numbered-references`](./numbered-references) | `post-parse` | 跨平台 | 按 Pandoc 结构识别图、表和公式，为空文本引用链接补入编号 |
| [`svg-rasterize`](./svg-rasterize) | `pre-render` | 跨平台（`resvg-py`、`Pillow`） | 将本地 SVG 图片按文件去重转为高清 PNG 嵌入 DOCX |
| [`git-review`](./git-review) | `pre-publish` | Git | 将当前渲染结果与 Git 历史提交对比，在 Word 中以批注或删除线标注差异 |
| [`word-update`](./word-update) | `pre-publish` | Windows + Word（`typeast[word]`） | 刷新文档各区域的 Word 域，包括目录和图表目录 |
| [`close-output`](./output) | `pre-publish` | 可选的 Word 集成 | 尝试在现有 Word 会话中关闭已保存的副本，无法连接 COM 时跳过 |
| [`export-pdf`](./export-pdf) | `post-publish` | Windows + Word（`typeast[word]`） | 使用桌面 Word 为已发布 DOCX 导出同名 PDF |
| [`open-output`](./output) | `post-publish` | 系统默认程序 | 使用系统默认应用打开本次实际发布的成品 |

## 默认注册范围

- 从 `typeast` 导入 `RenderPipeline`，只使用自己注册的扩展。
- 从 `typeast` 导入 `RenderEngine`，使用上表中的解析器、选择器规则和渲染阶段的 Hook。
- 从 `typeast.workspace` 导入 `WorkspaceEngine`，额外加载 `filesystem`、`git`、`git-review`、`word-update`、`close-output`、`export-pdf`、`open-output` 以及 `[tool.typeast]` 中声明的插件。

单独使用辅助函数时，[从 `typeast.builtins` 导入](../reference/python-api#public-imports)。仅导入辅助函数不会改变管线的注册内容。

所有 Hook 注册后仅用于发现与校验，只有在入口有效 `build` 队列中显式选中时才会执行。
