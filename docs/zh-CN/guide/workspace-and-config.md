# 工作区与配置体系

Typeast 将排版样式、构建队列与章节正文彻底分离：在根目录 `pyproject.toml` 声明工作区，用共享 YAML 维护样式，用 `--profile` 一键切换构建场景。

## 选择工作区模板 {#starters}

在空目录运行 `typeast init .`（默认 `--starter manuscript`），环境安装见[快速开始](./getting-started)。

| 工作区模板 | 初始化命令 | 主要目录 | 适用场景 |
| --- | --- | --- | --- |
| 原稿（默认） | `typeast init .` | `manuscript/` | 使用内置能力或已安装插件写作 |
| 独立插件 | `typeast init . --starter plugin` | `src/`、`tests/` | 开发、测试并分发可复用的 Python 插件 |
| 组合工作区 | `typeast init . --starter combined` | `manuscript/`、`src/`、`tests/` | 同仓编写文稿与本地扩展 |

三种模板都会生成 `pyproject.toml`、`.gitignore`、双语 README 以及分目录的 `AGENTS.md`（加 `--lang zh-CN` 生成中文示例）。`--starter` 只决定初始文件，不会写入配置，原稿工作区随时可以[新增本地插件](#local-plugins)。

三种模板新建的 `pyproject.toml` 都声明 `typeast>=0.2.0a8.dev0,<0.3`。插件和组合工作区通过 `renderer` [声明选择器规则](../reference/python-api#decorators)，用 [`toolkit.text`](../reference/python-api#toolkit) 校验提示标签。已有项目运行 `init .` 会保留原来的依赖声明，请先核对 Typeast 版本。

- **原稿 / 组合工作区**：运行 `typeast publish manuscript/main.md`。
- **独立插件**：不生成原稿目录，用以下命令检查注册并运行隔离测试：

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
│   ├── main.md            # 推荐主入口，编排章节顺序
│   └── chapters/
├── tests/                 # [按需] 基于虚构数据的插件回归测试
└── output/                # 可随时清理的 DOCX、.build.json 与 PDF
```

建议 `manuscript/` 顶层只放 `AGENTS.md`、`defaults.yml` 和 `main.md`，章节与图片放入子目录。命名仅为约定，CLI 可直接传入任意 Markdown 路径。

## 在已有或克隆项目中使用

**为已有 Python 项目添加工作区**（若已有 `[tool.typeast]` 则跳过初始化）：

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a8.dev0,<0.3"
uv run typeast init . --lang zh-CN
```

```sh [Poetry 2]
poetry add "typeast>=0.2.0a8.dev0,<0.3" --allow-prereleases
poetry run typeast init . --lang zh-CN
```

```sh [Conda / venv]
python -m pip install --pre "typeast>=0.2.0a8.dev0,<0.3"
typeast init . --lang zh-CN
```

:::

`init .` 仅在 `pyproject.toml` 末尾追加 `[tool.typeast]`，完整保留原有注释、依赖、构建配置与无关文件。

**克隆已有工作区**（跳过 `init`）：

| 环境 | 安装依赖 | 发布 |
| --- | --- | --- |
| uv | 已有 `uv.lock` 用 `uv sync --locked`，否则用 `uv sync` | `uv run typeast publish manuscript/main.md` |
| Conda / venv | 原稿用 `python -m pip install --pre "typeast>=0.2.0a8.dev0,<0.3"`；带本地插件用 `pip install -e .` | `typeast publish manuscript/main.md` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish manuscript/main.md` |

## `pyproject.toml` 中的 `[tool.typeast]`

一个空的 `[tool.typeast]` 即可按默认规则启用工作区；按需补充以下字段：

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
| `source-root` | `"."` | 计算各入口相对输出路径的原稿根目录 |
| `output-dir` | `"output"` | 专用于可重新生成产物的输出目录 |
| `defaults` | 未设置 | 在入口 `include` 之前加载的共享 YAML 路径 |
| `plugins` | `[]` | 按安装顺序声明的 `[[tool.typeast.plugins]]` 列表 |

工作区字段写在第一个插件表之前；相对路径均以 `pyproject.toml` 所在目录为基准。

::: warning 保持 `output-dir` 仅存放可重新生成的文件
[`typeast clean`](../reference/cli#clean) 会清空整个 `output-dir`，包括手工修改的副本。需要保留的文件请移至目录外，清理前可用 `typeast clean --dry-run` 预览。
:::

::: warning 安全提示
加载工作区插件会导入并执行 Python 代码，请仅在可信的工作区运行 `typeast`。
:::

### 加载本地插件 {#local-plugins}

无需打包安装 wheel，通过 `path = "src"` 即可直接加载本地插件：

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

`path` 必须位于工作区内，包内使用相对导入，例如 `from .renderer import add_label`。省略 `path` 可加载已安装的包。每个插件通过 `install(engine)` 注册规则。针对同一个键，选择器优先级相同时，后加载的插件胜出。详见[渲染器](../extending/renderer)。

### 指定目标模板 {#template-path}

`source-root` 下的任意 Markdown 文件都可作为构建入口——既可发布全篇，也可单独构建某一章：

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

Typeast 从模板目录向上查找最近的含 `[tool.typeast]` 的 `pyproject.toml`（也可用 `--config` 显式指定）。

## 配置合并优先级

配置按从低到高的确定顺序合并：

1. **工作区 `defaults`**（`[tool.typeast].defaults`）
2. **入口 `include` 文件**（从左到右递归展开）
3. **入口 frontmatter**
4. **选中的 profile**（`profiles.<名称>`）
5. **本次运行的覆盖值**（`--set`、扩展 CLI 选项或 Python `overrides`）

映射按键递归合并；列表和标量（含 `false` 和 `[]`）整体替换前值。解析器返回的 Pandoc 元数据仅补充缺失的内容字段（显式 `null` 可阻止回填）。

::: info 构建队列仅由入口控制
只有**当前入口**的有效 `build` 配置决定 Hook 队列、输出路径与只读属性。子章节被组合时忽略自身的 `build`，仅在单独作为入口构建时生效。
:::

自定义工作区可以通过 [`ParameterLoader`](../reference/python-api#source-parameters) 复用这套合并规则。`source.declared` 保留作者直接写下的字段，`source.params` 提供生效值。批量检查时可明确指定应用默认配置的入口，无需启动 Pandoc。

## YAML `include` 与插件预设 {#package-presets}

在入口 frontmatter 或 YAML 顶层使用 `include` 跨文件、跨项目复用配置（支持 `.yml` 和 `.yaml`）：

```yaml
include:
  - config/common.yml
  - typeast::presets/review.yml
  - metadata.yml::document.classification
```

Typeast 统一使用 `::` 指向资源内部成员：YAML 子树（`file.yml::a.b`）、包内预设（`pkg::presets/file.yml`）、插件工厂（`pkg.mod::Plugin`）与包内文档（`pkg::docs/topic.md`）。

- **内置预设**：在 `manuscript/defaults.yml` 中加入 `include: typeast::presets/review.yml` 即可启用内置 `review` profile（在 `build.pre-publish` 调度 `git-review`）。可用 `typeast inspect pipeline manuscript/main.md --profile review` 核对计划。
- **插件预设**：用 `包名::presets/文件名.yml` 引用 `typeast` 或 `[[tool.typeast.plugins]]` 已启用插件的预设（本地 `path = "src"` 与已安装 wheel 写法一致）。详见[随包分发预设](../extending/plugin-tutorial#ship-a-preset)。
- **选择性子树导入**：追加 `::a.b` 只导入指定分支并保留父级键（仅限映射键）。本地路径相对当前文件解析，包内路径从包根目录开始。

## 构建队列与 Profile（`--profile`）

在 `build` 下配置各阶段 Hook 与输出设置，在 `profiles` 下定义不同构建场景：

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
| `profile` | 未设置 | 未传 `--profile` 时默认启用的具名 profile |
| `pre-parse`、`post-parse`、`pre-render`、`post-render`、`pre-publish`、`post-publish` | `[]` | 各阶段按顺序执行的 Hook 列表 |
| `pre-publish-append` | — | 在继承的 `pre-publish` 队尾补入尚未包含的 Hook |
| `output-subdir` | `""`（`publish`）/ `intermediate`（`render`） | 相对 `output-dir` 的子目录 |
| `output-filename` | 入口文件名 + `.docx` | 输出文件名（省略后缀时自动补 `.docx`） |
| `read-only` | `true` | 发布前给成品 DOCX 加上只读属性 |

无需改动原稿即可切换构建场景：

```sh
typeast publish manuscript/main.md                        # 使用 build.profile（draft）
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

- 在 profile 中写 `pre-publish: []` 清空继承队列，写 `pre-publish-append` 则在保留原队列的前提下追加步骤。
- 子文稿和 Div 可使用同名 `profiles.<名称>` 调整局部参数及 `provide`。局部覆盖中不能修改 `parser`、`include` 或 `build`。

### 临时覆盖参数（`--set`） {#entry-overrides}

Profile 优先级为：`--profile` > `--set build.profile=...` > 配置中的 `build.profile`（profile 内不能再设 `build.profile`）。其余 `--set` 与扩展命令行选项在 profile 之后按顺序合并：

```sh
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

每个 `--set` 接受点号键路径与 YAML 值（含空格请整体加引号；传入字面字符串 `"false"` 请写 `--set 'label="false"'`）。覆盖值仅作用于入口；需向下传递给子章节时请覆盖 `provide`。单次跳过某个 Hook 使用 `--skip-hook 名称`。

## 扩展参数与作用域共享（`params` / `provide`）

将 `title`、`author`、`date` 等文档字段留在顶层，扩展配置按作用域区分：

- **扩展专用默认值**使用 `params.<类别>.<名称>`，适用于 `parser`、`transform`、`write`、`layout` 和 `hook`。例如，组合模板注册了一条名为 `reading-note` 的 Transform 规则。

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

  扩展通过 `ctx.meta.inject("theme.ink", default="black")` 读取；父级与兄弟作用域彼此隔离，映射递归合并，显式的 `false`、`0`、`""`、`[]` 与 `null` 均按有效值保留。
