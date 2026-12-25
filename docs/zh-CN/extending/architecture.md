# 渲染管线与核心架构

Typeast 通过五个内置构建阶段和六个可配置 Hook 队列把 Markdown 转化为 Word 文档。理解这条数据流，有助于准确选择扩展接入点，并清楚知道 `check`、`render` 与 `publish` 各自停在哪个边界。

## 五阶段构建管线

**实线边框**表示发布的五个内置阶段，**虚线边框**表示 Hook 队列。每个队列只运行入口有效 `build` 配置中显式选中的步骤。

![Typeast 阶段、Hook 队列与 check/render/publish 停止边界](/images/pipeline.zh-CN.svg)

| 阶段 | 处理内容 | 命令停止边界 |
| --- | --- | --- |
| **INIT** | 读取 `workspace.yml`、定位入口并检查 Pandoc。先注册内置扩展，再调用各插件的 `install(engine)` 注册解析器、渲染器、别名、布局、样式集与 Hook。 | 注册后统一校验引用 |
| **LOAD** | 合并工作区 `defaults`、YAML `include`、入口 frontmatter 和选中的 `--profile`。解析模板别名、输出路径与有效队列。 | `parser: composable-markdown` 选中组合解析器与 `markdown` 渲染器 |
| **PARSE** | 入口 `Template` 经过 `pre-parse`，由选中的 `@parser` 解析（可递归装配子模板），完整 Pandoc AST 再经过 `post-parse`。 | `typeast check` 与 `typeast inspect pipeline` 在工作区 AST 准备后结束 |
| **RENDER** | 执行 `pre-render`（如 `svg-rasterize`）。解析激活的样式集。自底向上调用 `@renderer`（先子后父），再执行 `ctx.defer()`。记录分节边界、交由 Pandoc 处理 Citeproc/嵌入资源并打包 DOCX、应用样式与物理节、执行 `@layout`，最后进入 `post-render`。 | `typeast render` 写出中间稿 DOCX |
| **PUBLISH** | 中间稿 DOCX 字节流经过 `pre-publish`（如 `git-review`、`word-update`、Word 分页回调）。在工作区输出锁保护下写出 DOCX 与 `.build.json`，随后将实际路径传给 `post-publish`。 | `typeast publish` 完成全流程；未指定 `--keep-intermediate` 时中间字节留在内存 |

## 选择合适的扩展点

| 目标 | 接口 | 启用位置 |
| --- | --- | --- |
| 解析自定义输入或动态选择子文件 | `@parser` | 模板 `parser`（或 `template_alias`） |
| 将正文或 Div 转换为 Pandoc 块列表 | `@renderer` | 模板或 Div 的 `renderer` |
| 定义可复用 Word 段落、字符或表格样式 | `StyleSpec` 与 `StyleSet` | 渲染器/布局的 `styles` 或全局 `engine.register(...)` |
| 定制 Word 页眉、页脚或分节属性 | `@layout` | 模板或外层 Div 的 `layout` |
| 在各阶段检查或变换源码、AST、DOCX 字节或 Word 会话 | 六阶段 Hook 装饰器（`@pre_parse` … `@post_publish`） | 入口的 `build` 队列 |
| 独立验收已生成的 DOCX | 工作区 `validator` | `workspace.yml` 与 `typeast verify` |

## 展开 Markdown 与回放

使用底层 CLI 可将单文件或多文件组合稿展开为一份自包含的 Markdown：

```sh
python -m typeast.engine entry.md -o expanded.md
```

展开稿的特性：

- 将每个装配部件转换为显式 `::: {renderer="..."}` Div，并在首个 `{.yaml .typeast-params}` 块中保留有效局部参数、`typeast.context.source` 和 `provide` 作用域。
- 保留布局绑定、`docx` 配置与 `part-style-defaults` 标记，使回放仅激活实际留存的渲染器和布局所需样式集。
- 用 `typeast.expanded` 标明这是展开稿，并记录展开时使用的 profile。

### 回放规则

对展开稿再次执行渲染或发布时：

- 省略 `--profile`，或传入与 `typeast.expanded` 中一致的 profile 名。
- 回放固定使用 `markdown` 解析器，跳过已消费的源码与 AST 队列，并忽略工作区默认配置中的 `parser`、`renderer`、`provide`、`pre-parse`、`post-parse` 和 `pre-render`。
- 若展开稿中显式声明了非空的源码或 AST 队列，会触发 `replay_queue_conflict`。
- 发布队列（`post-render`、`pre-publish`、`post-publish`）仍遵循入口配置。
- 修改源码阶段步骤或 profile 后，请从原始入口重新生成展开稿。

## 子包分层

- **`typeast.engine`**：独立核心层（`RenderPipeline`、`RenderEngine`、`render_docx`、AST/DOCX 写出器、元数据工具），不依赖工作区模块。
- **`typeast.workspace`**：工作区配置、插件工厂加载、输出锁、构建报告、Git 差异审阅、Windows Word COM 会话管理与 CLI。
- **`typeast.builtins`**：内置解析器、渲染器、布局与 Hook，与第三方插件一样完全通过公开的 `engine.register(...)` 注册。
