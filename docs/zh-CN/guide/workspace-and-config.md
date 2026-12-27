# 工作区与配置体系

Typeast 按确定性顺序合并工作区默认配置、YAML `include`、模板 frontmatter 和构建 profile，让文档排版、构建流程与正文内容彻底解耦。

## 选择工作区模板 {#starters}

在新目录中运行 `typeast init .` 等同于 `typeast init . --starter manuscript`。需要安装 Typeast 时，先看[快速开始](./getting-started)。

| 工作区 | 初始化命令 | 生成的主要目录 | 适合的工作 |
| --- | --- | --- | --- |
| 原稿 | `typeast init .` | `manuscript/` | 用内置扩展或已安装的插件写作 |
| 插件 | `typeast init . --starter plugin` | `src/`、`tests/` | 开发、测试并分发可复用的 Python 插件 |
| 组合 | `typeast init . --starter combined` | `manuscript/`、`src/`、`tests/` | 在同一项目中编写原稿和本地扩展 |

三种模板都会提供 `pyproject.toml`、`.gitignore`、中英文 README 和对应的 `AGENTS.md`。加上 `--lang zh-CN` 可以生成中文示例。原稿工作区不配置 Python 包构建后端。新建插件或组合工作区时，模板会配置 setuptools，并通过 `path = "src"` 启用本地插件。

`--starter` 只影响初始化时生成的文件。Typeast 不在项目配置中保存这个选项。之后可以给原稿工作区[添加本地插件](#local-plugins)，无需重新初始化。

### 查看生成结果

原稿和组合工作区可以运行 `typeast publish manuscript/main.md`。组合工作区的第二章用 `reading-note` 为提示段添加标题。

插件工作区没有示例原稿。以下命令在项目环境中检查扩展注册并使用临时原稿验证渲染结果。

```sh
typeast inspect renderers reading-note
python -m unittest discover -s tests -v
```

例如，在 `my-plugin` 目录初始化的插件包位于 `src/my_plugin/`。使用 `uv build --wheel` 构建后，在另一个工作区安装该 wheel，并声明 `factory = "my_plugin::Plugin"`。已安装的插件省略 `path`。

## 推荐项目目录结构

Typeast 推荐一套统一目录结构：将 `pyproject.toml` 放在根目录，**插件代码目录（`src/`）**与**原稿目录（`manuscript/`）**按需存在：

```text
my-project/
├── pyproject.toml         # 依赖、打包配置与 [tool.typeast] 工作区设置
├── uv.lock 或 poetry.lock # 按所选工具生成的锁文件（可选）
├── src/<package>/         # [按需] 插件代码、assets/ 固定排版素材、docs/ 离线帮助
├── manuscript/            # [按需] 原稿目录（顶层仅放 AGENTS.md、defaults.yml 与 main.md，其余放子目录）
│   ├── AGENTS.md
│   ├── defaults.yml       # [按需] 共享 docx 样式与构建 profiles
│   ├── main.md
│   └── chapters/
└── tests/                 # [按需] 基于虚构数据的插件回归测试
```

- **入口与子目录约定**：推荐在 `manuscript/` 顶层只保留 `AGENTS.md`、`defaults.yml` 与 `main.md`，将各章节与资源放入 `manuscript/chapters/`（及按需扩展 `figures/`、`appendices/` 等子目录）。这仅为推荐约定，不限制具体文件名，命令行可显式传入任意入口路径。
- **AI 协作约定拆分**：同时包含原稿与插件代码的工作区，可在根目录放简短总览 `AGENTS.md`，并分别在 `manuscript/AGENTS.md`（写作规范）和 `src/AGENTS.md`（插件与测试规范）维护各自规则。

## 在已有项目中使用 Typeast

### 为 Python 项目添加工作区

已有 `pyproject.toml` 时，先用项目的包管理工具添加 Typeast，再执行一次 `init .`。已有 `[tool.typeast]` 时跳过初始化。

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a4.dev0,<0.3"
uv run typeast init . --lang zh-CN
```

```sh [Poetry 2]
poetry add typeast --allow-prereleases
poetry run typeast init . --lang zh-CN
```

```sh [Conda / venv]
python -m pip install --pre typeast
typeast init . --lang zh-CN
```

:::

`init .` 会在 `pyproject.toml` 末尾追加 `[tool.typeast]`，保留原有注释、依赖、构建后端和包发现设置。如果原稿或插件文件与模板冲突，初始化会在写入前停止。详见 [CLI 参考](../reference/cli)。

### 克隆已有工作区

克隆后跳过 `init`。原稿和组合工作区可以按下表发布，独立插件则使用上面的测试命令。使用 uv 或 Poetry 时，请把对应的锁文件提交到仓库。

| 环境 | 安装依赖 | 发布 |
| --- | --- | --- |
| uv | 已有 `uv.lock` 时使用 `uv sync --locked`，否则使用 `uv sync` | `uv run typeast publish manuscript/main.md` |
| Conda 或 venv | 原稿工作区使用 `python -m pip install --pre typeast`，带默认打包配置的插件或组合工作区使用 `python -m pip install -e .` | `typeast publish manuscript/main.md` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish manuscript/main.md` |

使用 uv 时，第一次运行 `uv run` 会同步环境并生成 `uv.lock`。要更新 Typeast，依次运行 `uv lock --upgrade-package typeast` 和 `uv sync --locked`。

## `pyproject.toml` 中的 `[tool.typeast]`

在管理依赖的 `pyproject.toml` 中加入一个空的 `[tool.typeast]` 表，即可按内置默认值启用工作区。下面的完整示例假设已安装 `my_plugin`。仅使用内置功能时，保留前三个字段即可，省略 `validator` 和插件配置。

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"
defaults = "manuscript/defaults.yml"
validator = "my_plugin.verify::check_docx"

[[tool.typeast.plugins]]
factory = "my_plugin.plugin::Plugin"

[tool.typeast.plugins.options]
strict = true
```

| 字段 | 默认值 | 用途 |
| --- | --- | --- |
| `source-root` | `"."` | 用于计算各入口相对输出路径的原稿根目录 |
| `output-dir` | `"output"` | 正式成品与中间文件的输出目录 |
| `defaults` | 未设置 | 共享 YAML 配置路径，在入口的 `include` 之前加载 |
| `validator` | 未设置 | `typeast verify` 调用的 `模块::可调用对象` |
| `plugins` | `[]` | 每个插件对应一个 `[[tool.typeast.plugins]]` 表，按声明顺序安装 |

工作区字段写在第一个插件表之前。`[tool.typeast.plugins.options]` 为紧邻的上一个插件工厂提供参数。工作区内的相对路径均以 TOML 文件所在目录为基准。

::: warning `output-dir` 只存放可以重新生成的文件
[`typeast clean`](../reference/cli#clean) 会清空整个输出目录，包括手动复制或修改的文件。需要长期保留的副本请另存到目录外。可先运行 `typeast clean --dry-run` 核对清理范围。
:::

### 从工作区加载本地插件 {#local-plugins}

在名为 `my-report` 的目录运行 `typeast init . --starter combined` 会生成以下声明。已有原稿工作区可以直接添加 `src/typeast_my_report_plugin/` 及其插件代码，然后在 `pyproject.toml` 末尾加入相同的声明。

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

`path` 指向包含 Python 包的目录。上例会从 `src/typeast_my_report_plugin/__init__.py` 加载 `Plugin`。路径相对于 TOML 所在目录，必须在工作区内且不能包含 `..`。每个源码目录单独加载，插件内部使用 `from .renderers import render_note` 等相对导入。省略 `path` 时，Typeast 按 Python 环境的正常导入规则查找工厂。

`init .` 不改动已有的依赖和包发现配置。本地渲染和测试无需安装工作区包。若要分发插件或注册 `[project.scripts]` 命令，请按照构建后端的要求配置包发现并安装项目。`validator` 也需要能从当前 Python 环境导入。

### 指定目标模板 {#template-path}

对渲染引擎而言，所有 Markdown 模板的地位相同。每次运行 `check`、`inspect pipeline`、`render` 或 `publish` 时，你指定的模板就是本次处理的入口。

在示例工作区中，`main.md` 通过 [`.compose` 链接](./writing-and-composition)组合两章，因此第一条命令生成全文。第二条命令直接处理 `next-steps.md`，只生成该章。

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

模板路径相对于当前目录解析，文件必须位于 `source-root` 内。Typeast 从模板所在目录向上查找最近的、包含 `[tool.typeast]` 的 `pyproject.toml`。也可以用 `--config` 指定配置文件。`clean` 和扩展列表查询从当前目录查找配置。Git 审阅在两个版本中使用同一个仓库相对路径。

已有工作区可以删除 `[tool.typeast]` 下的 `entry`，并在脚本和 CI 命令中写明模板路径。

### 迁移已有工作区

将 `workspace.yml` 中的工作区字段移至 `[tool.typeast]`，按上例将插件列表改为 TOML 表数组。保留原有的 `defaults.yml`、YAML `include`、构建 profile 和 Markdown frontmatter。要加载共享配置，请显式填写 `defaults` 路径。迁移后移除旧工作区文件。[Git 审阅](../builtins/git-review)要求比较双方都具备 TOML 工作区配置。如果 HEAD 仍使用旧格式，首次构建可加 `--skip-hook git-review`。

::: warning 安全提示
加载工作区插件会导入并执行 Python 代码。请仅在可信的工作区和插件上运行 `typeast` 命令。
:::

## 资源引用语法（`::`）

Typeast 在配置和扩展中统一使用双冒号 `::` 分隔资源与成员：

| 使用位置 | 示例 | 含义 |
| --- | --- | --- |
| 模板或 YAML `include` | `identity.yml::profile.codes` | 仅导入指定子树，并保留其父级键结构 |
| 模板或 YAML `include` | `notes::presets/book.yml::build.post-parse` | 从插件预设中导入解析后队列 |
| `[tool.typeast]` 的 `plugins[].factory` | `example.plugin::Plugin` | 导入插件工厂函数或类 |
| `[tool.typeast]` 的 `validator` | `example.word::verify` | 导入独立 DOCX 验收回调 |
| 扩展的 `docs` | `example::docs/note.md` | 从 Python 包内加载 Markdown 帮助文档 |

## 配置合并优先级

构建原稿时，Typeast 按以下顺序合并配置，越靠后的设置优先级越高。

1. **工作区 `defaults`**（由 `[tool.typeast]` 指定）
2. **入口 `include` 列表**（按从前到后顺序合并，支持递归嵌套 `include`）
3. **入口 frontmatter**
4. **所选 profile 的配置**，来自合并后的 `profiles`
5. **本次运行的覆盖值**，来自 `--set` 或 Python API 的 `overrides` 映射

映射（dict）按键递归合并；列表和标量（包括 `false` 和 `[]`）整体替换先前的配置。

解析器运行时，上述配置已经确定。解析器返回的 Pandoc 文档元数据只补充缺失的内容字段，包括映射中缺失的键。例如，入口没有配置标题时，可以从 Pandoc 的 `%` 标题块读取。显式设置 `title: null` 会阻止回填。详见[解析器元数据](../extending/lifecycle-and-hooks#parser-metadata)。

::: info 构建队列仅由入口控制
只有**当前入口**合并后的有效 `build` 配置决定 Hook 队列、输出路径和文件只读属性。子模板与 Div 绑定在被组合时不能调度或修改 `build` 步骤；子模板只有在独立作为入口构建时才使用自身的 `build`。
:::

## YAML `include`

在 Markdown 的 frontmatter 或 YAML 文件顶层设置 `include`。可以填写单个引用，也可以按顺序列出多项。本地文件和包内资源都支持 `.yml` 与 `.yaml`。

```yaml
include:
  - config/common.yml
  - typeast::presets/review.yml
  - metadata.yml::document.classification
```

内置预设提供 `review` 配置。在 `manuscript/defaults.yml` 中加入 `include: typeast::presets/review.yml`，然后对比两次检查的结果。

```sh
typeast inspect pipeline manuscript/main.md
typeast inspect pipeline manuscript/main.md --profile review
```

第二次检查会在 `build.pre-publish` 中显示 `git-review`。选择这个 profile 时，它会整体替换该阶段原有的列表。如果还需要保留其他步骤，请在 profile 的同一队列中一并列出。

### 使用插件预设 {#package-presets}

预设是随 Python 包分发的 YAML 映射。例如在 `my-report` 目录中创建 `combined` 工作区后，插件会为阅读提示提供默认标签。可以在 `manuscript/defaults.yml` 中引用预设，再按需覆盖标签。

```yaml
include: typeast_my_report_plugin::presets/reading.yml
params:
  renderer:
    reading-note:
      label: 本次讨论
```

`::` 前填写 Python 导入包名。可引用 `typeast` 自带的预设，以及 `[[tool.typeast.plugins]]` 中已启用插件提供的预设。例如，工厂是 `notes.plugin::Plugin` 时，可引用 `notes::presets/book.yml`。安装 wheel 后还需启用插件。本地 `path = "src"` 和已安装的 wheel 使用相同的引用。插件作者可参阅[随包分发预设](../extending/plugin-tutorial#ship-a-preset)。

### 选择性子树导入

- 本地文件以声明 `include` 的文件所在目录为基准。包内相对路径用 `/` 分隔，解析后必须留在包内。例如 `presets/book.yml` 可以引用包根目录的 `../common.yml`。显式的 `包名::路径` 始终从对应包的根目录开始。
- 引擎先展开目标文件的嵌套引用，再选择子树。`notes::presets/book.yml::build.post-parse` 只导入对应队列，`metadata.yml::document.classification` 只导入本地文件中的指定值。两种写法都保留父级键，选择器仅支持按映射键逐层访问，不支持列表下标或键名中包含字面点号。
- 各项按从左到右的顺序合并，当前文件的设置最后生效。多个预设声明同一阶段时，后一个列表整体替换前一个列表，`[]` 可以清空队列。预设可以定义 `profiles`，`include` 仍写在 profile 外层。
- `--set include=typeast::presets/review.yml` 和 Python 的 `overrides` 也支持同样的引用。运行时引入的配置按本次覆盖值的优先级合并。
- 使用 Git 输入时，本地 YAML 来自选定提交，包内预设来自当前环境中安装的插件或当前工作区的本地插件。需要复现构建时请固定插件版本。

预检会报告缺失的资源或键、无效 YAML 和循环引用。其他资源的路径规则保持不变，例如 `docx.reference-doc` 仍以入口 Markdown 为基准。

## 构建设置与队列（`build`）

在入口或 `manuscript/defaults.yml` 的 `build` 下配置各阶段队列与输出行为：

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
| `profile` | 未设置 | 当前入口默认选择的具名 profile |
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
  profile: draft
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
typeast publish manuscript/main.md
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

- 构建原稿时，请在入口、引入的 YAML 或工作区默认配置中定义所选 profile。
- Profile 名称**不会**自动成为输出目录名，需显式设置 `output-subdir` / `output-filename`。
- 空列表（`pre-publish: []`）清空继承的队列；`pre-publish-append` 保留原队列并补入缺失步骤。
- 子模板和 Div 绑定可声明同名的 `profiles.<name>` 来覆盖自身的局部参数和 `provide`，但不能切换 `parser`、`renderer`、`include` 或 `build`。

### 选择 profile 与临时覆盖参数 {#entry-overrides}

上例默认选择 `draft`。Typeast 只决定一次 profile 名称，优先级从高到低依次为 `--profile`（Python 的 `profile=`）、显式传入的 `--set build.profile=...`、入口及其引入的 YAML 或默认配置中的 `build.profile`。未选择时采用基础配置。名称须为 `profiles` 中已定义的非空字符串。profile 内部不能再次设置 `build.profile`。

Typeast 先应用选中的 profile，再合并其余覆盖值，随后选择 Parser、安排 Hook 队列和确定输出路径。覆盖值只作用于入口。子模板可用同名局部 profile。如果需要向后代传递配置，请覆盖 `provide` 中的字段。

```sh
typeast inspect pipeline manuscript/main.md --set build.read-only=false --json
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

每个 `--set` 接受点号分隔的键路径和 YAML 值。按传入顺序合并，映射递归合并，后面的标量和列表替换前值，`false`、`0` 和 `[]` 都有效。包含空格时请为整个参数加引号。若要传入字符串 `false`，可用 `--set 'label="false"'`。

`check --json`、`inspect pipeline --json`、Parser 和发布 Hook 的上下文及报告的 `build_profile` 都使用同一选择。`-o` 指定最终输出路径，`--skip-hook git-review` 从实际发布队列中移除 `git-review`。`--quiet` 等终端选项仅由 CLI 使用。

## 扩展参数

标题 `title`、作者 `author` 等文档字段可以直接放在顶层。各扩展的专用默认值放在 `params.<类别>.<名称>` 下，类别为 `parser`、`renderer`、`layout` 或 `hook`。例如组合模板在 `manuscript/defaults.yml` 中为本地渲染器指定标签。

```yaml
params:
  renderer:
    reading-note:
      label: 会前准备
```

`typeast publish manuscript/main.md --note-label 讨论` 只在本次构建中设置 `params.renderer.reading-note.label`。Div 上的局部 `label` 仍然优先。扩展用 `ctx.meta.param("label")` 读取该参数。详见[元数据与命令行参数](../extending/metadata-and-cli)。

## 共享参数与作用域（`provide` / `ctx.meta.inject`）

使用 `provide` 沿模板树向下传递共享值，无需将它们逐一写入子模板的普通字段。

```yaml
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

各扩展读取共享值时都需要显式传入关键字参数 `default`。

```python
ink = ctx.meta.inject("theme.ink", default="black")
```

- 声明覆盖当前实例及其全部后代，不影响父级与兄弟作用域。
- 映射递归合并；列表、标量和 `null` 替换先前值。
- 仅在路径缺失时回退到 `default`；`false`、`0`、`""`、`[]` 和 `null` 均按有效值保留。
- 返回的映射为只读视图，列表转为元组。
- `ctx.meta` 展示普通字段，排除 `build`、`profiles`、`docx`、`params`、`provide` 和结构选择字段。
