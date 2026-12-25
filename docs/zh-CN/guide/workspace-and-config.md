# 工作区与配置体系

Typeast 按确定性顺序合并工作区默认配置、YAML `include`、模板 frontmatter 和构建 profile，让文档排版、构建流程与正文内容彻底解耦。

## `workspace.yml`

在工作区根目录创建 `workspace.yml`。所有配置路径均相对于该文件解析：

```yaml
source-root: pages
output-dir: output
defaults: defaults.yml
plugins:
  - factory: my_plugin.plugin::Plugin
    options:
      strict: true
validator: my_plugin.verify::check_docx
```

| 字段 | 是否必填 | 说明 |
| --- | --- | --- |
| `source-root` | 否（默认 `.`） | 计算相对输出子目录的源码根目录 |
| `output-dir` | 否（默认 `output`） | 成品与中间稿的输出根目录 |
| `defaults` | 否 | 共享 YAML 默认配置，在所有入口的 `include` 之前加载 |
| `plugins` | 否 | 插件工厂列表（`factory: 模块::可调用对象` 及可选 `options` 字典） |
| `validator` | 否 | 供 `typeast verify` 调用的独立验收回调（`模块::可调用对象`） |

默认情况下，工作区命令从输入文件（`clean` 和 `inspect` 从当前工作目录）向上查找 `workspace.yml`；也可通过 `--config path/to/workspace.yml` 显式指定。

::: warning 安全提示
加载工作区插件会导入并执行 Python 代码。请仅在可信的工作区和插件上运行 `typeast` 命令。
:::

## 资源引用语法（`::`）

Typeast 在配置和扩展中统一使用双冒号 `::` 分隔资源与成员：

| 使用位置 | 示例 | 含义 |
| --- | --- | --- |
| 模板或 YAML `include` | `identity.yml::profile.codes` | 仅导入指定子树，并保留其父级键结构 |
| `workspace.yml` 的 `plugins[].factory` | `example.plugin::Plugin` | 导入插件工厂函数或类 |
| `workspace.yml` 的 `validator` | `example.word::verify` | 导入独立 DOCX 验收回调 |
| 扩展的 `docs` | `example::docs/note.md` | 从 Python 包内加载 Markdown 帮助文档 |

## 配置合并优先级

对于当前构建入口，Typeast 按优先级从低到高依次合并：

1. **工作区 `defaults`**（由 `workspace.yml` 指定）
2. **入口 `include` 列表**（按从前到后顺序合并，支持递归嵌套 `include`）
3. **入口 frontmatter**
4. **选中的 `--profile` 覆盖项**（来自 defaults、include 与入口）
5. **CLI 命令行参数**（如 `-o` / `--output`、`--no-diff`）

映射（dict）按键递归合并；列表和标量（包括 `false` 和 `[]`）整体替换先前的配置。

::: info 构建队列仅由入口控制
只有**当前入口**合并后的有效 `build` 配置决定 Hook 队列、输出路径和文件只读属性。子模板与 Div 绑定在被组合时不能调度或修改 `build` 步骤；子模板只有在独立作为入口构建时才使用自身的 `build`。
:::

## YAML `include`

任意模板或 YAML 文件均可声明顶层 `include`（单个 `.yml`/`.yaml` 路径或有序列表），路径相对于声明它的文件解析：

```yaml
---
include:
  - config/common.yml
  - config/print.yml
  - metadata.yml::document.classification
parser: composable-markdown
---
```

### 选择性子树导入

在路径后追加 `::` 和点分键路径即可只导入局部子树，同时保留父级映射键。例如 `metadata.yml::document.classification` 只会合并 `document: {classification: ...}`，不引入同级的其他字段。

- 目标文件内的嵌套 `include` 会先完整展开，再执行子树截取。
- 路径只支持映射键（不支持列表下标或键名中包含字面点号）。
- 文件缺失、后缀错误、非映射顶层、缺失键或循环引用都会在预检阶段明确报错。
- 其他资源路径（如 `docx.reference-doc`）仍相对于入口 Markdown 解析。

## 构建设置与队列（`build`）

在入口或 `defaults.yml` 的 `build` 下配置各阶段队列与输出行为：

```yaml
build:
  pre-parse: []
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  post-render: []
  pre-publish: [git-review, word-update]
  post-publish: []
  output-subdir: final
  output-filename: "技术规范"
  read-only: true
```

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `pre-parse`、`post-parse`、`pre-render`、`post-render`、`pre-publish`、`post-publish` | `[]` | 各阶段按数组顺序执行的 Hook 名称列表 |
| `pre-publish-append` | — | 在继承的 `pre-publish` 队尾补充尚未包含的步骤，保留原有顺序 |
| `output-subdir` | `""`（`publish`）/ `intermediate`（`render`） | 相对 `output-dir` 的子目录；保留入口相对 `source-root` 的目录层级 |
| `output-filename` | 入口文件名 + `.docx` | 输出文件名（省略后缀时自动补 `.docx`） |
| `read-only` | `true` | 发布前给成品 DOCX 添加只读文件属性（设为 `false` 则可写） |

`render` 要求目标路径尚不存在；`publish` 会替换已验证的旧成品，目标被占用或锁定时自动选择编号文件名（如 `report-1.docx`）。

## 构建 Profile（`--profile`）

在顶层 `profiles` 中预置不同构建场景，无需反复改动入口文件：

```yaml
build:
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]

profiles:
  draft:
    build:
      output-subdir: preview
      pre-publish: []
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
  pdf:
    build:
      post-publish: [export-pdf]
```

通过命令行切换：

```sh
typeast publish pages/report.md --profile draft
typeast publish pages/report.md --profile interactive
typeast publish pages/report.md --profile pdf
```

- 请求的 profile 名称必须在入口（或其继承配置）中定义，否则预检报错。
- Profile 名称**不会**自动成为输出目录名，需显式设置 `output-subdir` / `output-filename`。
- 空列表（`pre-publish: []`）清空继承的队列；`pre-publish-append` 保留原队列并补入缺失步骤。
- 子模板和 Div 绑定可声明同名的 `profiles.<name>` 来覆盖自身的局部参数和 `provide`，但不能切换 `parser`、`renderer`、`include` 或 `build`。

## 共享参数与作用域（`provide` / `ctx.inject`）

用 `provide` 在模板树中向下传递共享配置，同时保持各节点的局部 `ctx.params` 干净独立：

```yaml
parser: composable-markdown
provide:
  theme:
    ink: black
    size: 11
  citations:
    strict: true
profiles:
  draft:
    provide:
      theme:
        ink: gray
      citations:
        strict: false
```

渲染器与布局读取共享值时必须显式传入关键字参数 `default`：

```python
ink = ctx.inject("theme.ink", default="black")
```

- 声明覆盖当前实例及其全部后代，不影响父级与兄弟作用域。
- 映射递归合并；列表、标量和 `null` 替换先前值。
- 仅在路径缺失时回退到 `default`；`false`、`0`、`""`、`[]` 和 `null` 均按有效值保留。
- 返回的映射为只读视图，列表转为元组。
- 引擎会自动从 `ctx.params` 中剥离 `build`、`profiles`、`docx` 和 `provide`，避免干扰渲染器局部参数。
