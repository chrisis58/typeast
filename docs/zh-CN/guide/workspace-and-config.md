# 工作区与配置体系

在 `pyproject.toml` 中指定原稿目录、输出目录和插件，在 YAML 中维护共享样式，通过 `--profile` 切换不同构建配置。

## 选择工作区模板 {#starters}

在空目录运行 `typeast init .`（默认 `--starter manuscript`），环境安装见[快速开始](./getting-started)。

| 工作区模板 | 初始化命令 | 主要目录 | 适用场景 |
| --- | --- | --- | --- |
| 原稿（默认） | `typeast init .` | `manuscript/` | 使用内置能力或已安装插件写作 |
| 独立插件 | `typeast init . --starter plugin` | `src/`、`tests/` | 开发、测试并分发可复用的 Python 插件 |
| 组合工作区 | `typeast init . --starter combined` | `manuscript/`、`src/`、`tests/` | 同仓编写文稿与本地扩展 |

三种模板都会生成 `pyproject.toml`、`.gitignore`、双语 README 以及分目录的 `AGENTS.md`（加 `--lang zh-CN` 生成中文示例）。`--starter` 只决定初始文件，后续随时可为工作区[添加本地插件](#local-plugins)。

- **原稿 / 组合工作区**：运行 `typeast publish manuscript/main.md`，两者均默认设置 `build.read-only: false`。
- **独立插件**：在项目环境中检查注册并运行隔离测试：

```sh
typeast inspect renderer transform::reading-note
python -m unittest discover -s tests -v
```

## 推荐项目结构

```text
my-project/
├── pyproject.toml         # 依赖、打包配置与 [tool.typeast] 工作区设置
├── src/<package>/         # [按需] 本地插件源码、presets/、assets/ 与 docs/
├── manuscript/            # [按需] 共享默认配置、入口模板与章节目录
│   ├── AGENTS.md          # 面向人与 AI Agent 的写作约定
│   ├── defaults.yml       # 共享 docx 样式与构建 profiles
│   ├── main.md            # 主入口，编排章节顺序
│   └── chapters/
├── tests/                 # [按需] 隔离的插件回归测试
└── output/                # 可随时清理的 DOCX、.build.json 与 PDF
```

目录命名仅为约定，`source-root` 下任意 Markdown 文件都可直接传给 `parse`、`render` 或 `publish`。

## 在已有或克隆项目中使用

三个 Starter 统一使用 `typeast>=0.2.0a14.dev0,<0.3`，生成版本 3 的构建报告，支持 `ctx.warn()` 和 `render`、`publish` 的 JSON 输出。在已有 Python 项目中，[`init`](../reference/cli#init) 会追加 `[tool.typeast]` 并保留已声明的依赖。请先安装或更新 Typeast。

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a14.dev0,<0.3"
uv run typeast init . --lang zh-CN
```

```sh [Poetry 2]
poetry add "typeast>=0.2.0a14.dev0,<0.3" --allow-prereleases
poetry run typeast init . --lang zh-CN
```

```sh [Conda / venv]
python -m pip install --pre "typeast>=0.2.0a14.dev0,<0.3"
typeast init . --lang zh-CN
```

:::

**克隆已有工作区**（跳过 `init`）：

| 环境 | 安装依赖 | 发布 |
| --- | --- | --- |
| uv | 已有 `uv.lock` 用 `uv sync --locked`，否则用 `uv sync` | `uv run typeast publish manuscript/main.md` |
| Conda / venv | 原稿用 `python -m pip install --pre "typeast>=0.2.0a14.dev0,<0.3"`；带本地插件用 `pip install -e .` | `typeast publish manuscript/main.md` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish manuscript/main.md` |

## `pyproject.toml` 中的 `[tool.typeast]`

一个空的 `[tool.typeast]` 即可按默认规则启用工作区；按需补充字段：

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"
defaults = "manuscript/defaults.yml"

[[tool.typeast.plugins]]
factory = "my_plugin.plugin::Plugin"

[tool.typeast.plugins.options]
strict = true
```

| 字段 | 默认值 | 用途 |
| --- | --- | --- |
| `source-root` | `"."` | 入口 `.md` 所在根目录（输出目录保留其相对子目录结构） |
| `output-dir` | `"output"` | 专用于可重新生成产物的输出目录 |
| `defaults` | 未设置 | 在入口 `include` 之前加载的共享 YAML 路径 |
| `plugins` | `[]` | 按加载顺序声明的 `[[tool.typeast.plugins]]` 列表 |

工作区字段需写在第一个 `[[tool.typeast.plugins]]` 表之前。TOML 内的相对路径以配置文件所在目录为基准，CLI 参数路径从当前工作目录解析。

::: warning 保持 `output-dir` 仅存放可重新生成的文件
[`typeast clean`](../reference/cli#clean) 会清空 `output-dir` 内的全部内容（含手工修改副本）。清理前先用 `typeast clean --dry-run` 预览。
:::

::: warning 安全提示
加载工作区插件会执行 Python 代码，请仅在可信的工作区运行 `typeast`。
:::

### 加载本地插件 {#local-plugins}

无需安装 wheel，通过 `path = "src"` 直接加载本地插件：

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

`path` 必须位于工作区内。使用已安装的插件时，省略 `path`。如果几个插件为同一个键提供了优先级相同的规则，后加载的插件优先。要编写自己的插件，参见[插件教程](../extending/plugin-tutorial)。

### 指定目标模板 {#template-path}

`source-root` 下的任意 Markdown 文件都可作为入口——既可发布全篇，也可单独构建某一章：

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

每次构建都要传入源文件路径。即使已经指定路径，`[tool.typeast]` 中的 `entry` 也会触发 `invalid_workspace`，请移除该键。

默认从入口目录向上查找最近的含 `[tool.typeast]` 的 `pyproject.toml`，也可用 `--config file.toml` 显式指定。

## 配置合并优先级

配置按从低到高的顺序确定性合并：

1. **工作区 `defaults`**（`[tool.typeast].defaults`）
2. **入口 `include` 文件**（从左到右递归展开）
3. **入口 frontmatter**
4. **选中的 profile**（`profiles.<名称>`）
5. **本次运行的覆盖值**（`--set`、扩展 CLI 选项或 Python `overrides`）

映射按键递归合并；列表和标量整体替换前值（包括 `false` 和 `[]`）。解析器返回的元数据仅补充缺失的内容字段。

::: info 构建队列仅由入口控制
只有**当前入口**的有效 `build` 配置决定 Hook 队列、输出路径与只读属性。子章节被组合时忽略自身的 `build`，仅在单独作为入口构建时生效。
:::

## YAML `include` 与插件预设 {#package-presets}

在入口 frontmatter 或共享 YAML 顶层使用 `include` 复用配置（支持 `.yml` 和 `.yaml`）：

```yaml
include:
  - config/common.yml
  - typeast::presets/review.yml
  - metadata.yml::document.classification
```

Typeast 统一使用 `::` 定位资源内部成员：YAML 子树（`file.yml::a.b`）、包内预设（`pkg::presets/file.yml`）、插件工厂（`pkg.mod::Plugin`）与包内文档（`pkg::docs/topic.md`）。

- **内置审阅预设**：加入 `include: typeast::presets/review.yml` 即可注册 `review` profile，用于调度 `git-review`。
- **插件预设**：用 `包名::presets/文件名.yml` 引用任意已启用插件的预设（本地 `path = "src"` 与已安装 wheel 写法一致）。详见[随包分发预设](../extending/plugin-tutorial#ship-a-preset)。
- **子树导入**：追加 `::a.b` 只导入指定分支并保留父级键。

请使用 UTF-8 编码、键名唯一且为字符串的 YAML。字面文本 `"true"` / `"false"` 需加引号；拒绝 YAML 别名与循环引用。使用 `*heading` 这样的别名会触发 `invalid_template`，诊断会指出文件、行号和列号。请用 `include` 复用配置。

## 构建队列与 profile（`--profile`） {#build-profiles}

在 `manuscript/defaults.yml` 或入口 frontmatter 中定义具名 profile（`draft` 跨平台可用；`interactive` 和 `pdf` 继承 `word-update`，需要 [Windows 桌面 Word](../extending/word-and-postprocess)）：

```yaml
build:
  profile: draft
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
  output-filename: "技术规范"
  read-only: true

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

| `build` 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `profile` | 未设置 | 未传 `--profile` 时默认启用的 profile |
| `pre-parse`、`post-parse`、`pre-render`、`post-render`、`pre-publish`、`post-publish` | `[]` | 各阶段按顺序执行的 Hook 列表 |
| `pre-publish-append` | — | 在继承的 `pre-publish` 队尾追加尚未包含的 Hook |
| `output-subdir` | 未设置 | `output-dir` 下的相对子目录（未设置时 `publish` 输出到 `output-dir`，`render` 输出到 `intermediate/`） |
| `output-filename` | 入口主文件名 + `.docx` | 不含目录的输出文件名（`.docx` 后缀可选） |
| `read-only` | `true` | 将生成的 DOCX 设为只读（示例模板中为 `false`） |

```sh
typeast publish manuscript/main.md                        # 使用 build.profile（draft）
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

子文稿与 Div 也可在同名 profile 下调整局部参数与 `provide`，但不能调度 Hook 或修改 `parser`。profile 内禁止出现 `include`、嵌套 `profiles` 或 `build.profile`。

### 临时覆盖参数（`--set`） {#entry-overrides}

Profile 优先级为 `--profile` > `--set build.profile=...` > 配置中的 `build.profile`。其余 `--set` 与扩展命令行选项在选中 profile 之后按顺序合并：

```sh
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

每个 `--set` 接受点号键路径与 YAML 值（含空格或字面字符串如 `--set 'label="false"'` 时加引号）。单次跳过某个 Hook 使用 `--skip-hook 名称`。

## 扩展参数与作用域共享（`params` / `provide`）

将 `title`、`author`、`date` 等文档字段留在顶层，扩展设置按作用域区分：

- **扩展专用默认值（`params.<类别>.<名称>`）**：适用于 `parser`、`transform`、`write`、`layout` 和 `hook`：

```yaml
params:
  transform:
    reading-note:
      label: 会前准备
```

  单个 Div 上的局部属性（如 `label="提问"`）优先级更高；扩展还可声明有类型的 CLI 选项（如 `--note-label`）。详见[元数据与命令行参数](../extending/metadata-and-cli)。

- **向下继承的共享值（`provide`）**：沿模板树传递公共配置，无需逐个文件复制：

```yaml
provide:
  theme:
    ink: black
profiles:
  draft:
    provide:
      theme:
        ink: gray
```

  使用 `theme.ink` 的插件默认得到 `black`，加上 `--profile draft` 后得到 `gray`。在某一章中覆盖颜色只影响该章及其子章节。映射递归合并，显式设置的 `false`、`0`、`""`、`[]` 与 `null` 都会保留。
