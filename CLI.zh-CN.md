# typeast 构建命令

[English](CLI.md) · **简体中文** · [在线文档站](https://chrisis58.github.io/typeast/zh-CN/reference/cli)

`typeast`、`python -m typeast` 和 `python -m typeast.workspace` 使用同一套工作区命令。生成 Word 文档需要 Pandoc。选用 Word 域更新、分页等步骤时，还需要 Windows 桌面 Word 和 `typeast[word]` 所提供的 Python 依赖。

## 选择命令

| 命令 | 执行范围 | 结果 |
| --- | --- | --- |
| `typeast init [目录名]` | 包内工作区脚手架 | 交互或非交互创建新工作区（支持 `--starter`、`--lang`、`--output-dir`、`--no-input`、`--overwrite`、`--json`） |
| `typeast inspect` | 加载已注册的扩展。 | 按解析器、渲染器及别名、Layout、Hook 和样式集分表展示。 |
| `typeast inspect parsers [名称]`、`typeast inspect renderers [名称]`、`typeast inspect layouts [名称]` 或 `typeast inspect hooks [名称]` | 列出指定类别或查询单项。 | 省略名称时展示摘要，提供名称时展示详情。 |
| `typeast inspect styles [名称]` | 查询具名样式集。 | 清单显示样式数量和使用者，详情列出样式键和定义。 |
| `typeast inspect pipeline 入口.md` | 按发布配置预检到 `post-parse`。 | 查看生效队列、部件来源和预定输出。 |
| `typeast check 入口.md` | 执行到 `post-parse`，包括工作区的 AST 准备回调。 | 检查模板组装、渲染器注册和生效的队列，终端输出预检结果。 |
| `typeast render 入口.md` | 执行到 `post-render`。 | 写出中间 DOCX，适合检查渲染和排版结果。 |
| `typeast publish 入口.md` | 执行完整管线，包括 `pre-publish` 和 `post-publish`。 | 写出 DOCX 和同名 `.build.json`，随后按队列处理成品。 |
| `typeast verify 文件.docx` | 调用工作区为现有 DOCX 配置的 `validator`。 | 由校验器验证文件并生成验收产物。 |
| `typeast clean` | 清理当前工作区配置的 `output-dir`。 | 删除构建产物和清理后为空的子目录，保留输出根目录。 |

`check`、`render` 和 `publish` 共用[渲染管线](src/typeast/README.zh-CN.md#渲染管线)，在不同阶段结束。`verify` 和 `clean` 是独立命令。

## 工作区、profile 与输出

在工作区根目录创建 `workspace.yml`，并设置源文件目录和输出目录。

```yaml
source-root: .
output-dir: output
```

| 参数 | 支持的命令 | 作用 |
| --- | --- | --- |
| `--config 文件.yml` | 全部 | 指定工作区配置。省略时，文档命令从输入文件向上查找 `workspace.yml`，`clean` 和扩展清单从当前目录向上查找。配置中的目录以配置文件所在目录为基准。 |
| `--profile 名称` | `inspect pipeline`、`check`、`render`、`publish` | 应用入口的命名覆盖。子模板与嵌入式渲染器可通过同名 profile 覆盖局部参数及子树共享的 `provide`，构建队列仍由入口决定。可调整队列、输出设置或其他 frontmatter 字段。例如 `draft` 可以清空发布前队列。具体行为由该 profile 的配置决定。 |
| `-o 文件.docx` 或 `--output 文件.docx` | `inspect pipeline`、`render`、`publish` | 指定输出路径，优先于模板和 profile。 |
| `--quiet` | `publish`、`verify` | 隐藏 stderr 上的进度和等待提示。命令仍输出结果或错误。 |

`render` 和 `publish` 默认保留入口相对于 `source-root` 的子目录。两者都可用 `build.output-subdir` 和 `build.output-filename` 自定义输出。省略子目录设置时，`render` 写入 `<output-dir>/intermediate/`，`publish` 写入 `<output-dir>/`。生成的 DOCX 默认只读，可用 `build.read-only: false` 生成可编辑文件。

本地附件超链接按每份 DOCX 的输出目录换算，包括 `-o` 指定的成品和 `--keep-intermediate` 保留的中间稿。附件仍从原位置读取。

`render` 要求输出路径尚不存在。`publish` 可替换上次成品，目标被占用或正在被另一发布使用时会编号另存。终端和报告均使用实际写出的路径。[构建配置与产物](src/typeast/README.zh-CN.md#构建配置)

## 扩展发现与管线查询

单项帮助默认显示英文。运行 `typeast inspect renderers markdown --lang zh-CN` 可切换到简体中文，`zh` 是简写。`--lang` 可放在 `inspect` 后或类别参数之后。Python 接口使用 `inspect_extensions("renderers", name="markdown", lang="zh-CN")`。查询优先读取同目录下的 `*.zh-CN.md`，找不到时回退到扩展声明的文档。`detail.docs` 指向实际读取的文件，`detail.documentation` 包含正文。语言选项只影响文档，命令、字段和构建结果不变。

```text
typeast inspect
typeast inspect --builtins --json
typeast inspect parsers
typeast inspect parsers composable-markdown --json
typeast inspect renderers
typeast inspect renderers markdown --json
typeast inspect layouts page-layout --json
typeast inspect hooks
typeast inspect hooks --config workspace.yml --json
typeast inspect hooks word-update
typeast inspect styles
typeast inspect pipeline layout.md --profile draft --json
typeast check layout.md --profile draft --json
```

`typeast inspect` 按类别分表展示扩展。单独查询某一类别时使用相同的表头。文本列左对齐，数量右对齐。

| 命令 | 表头 | 读法 |
|---|---|---|
| `typeast inspect parsers` | `PARSER`、`SUMMARY` | 解析器名称和摘要。默认使用 `markdown`，组合清单选用 `composable-markdown`。 |
| `typeast inspect layouts` | `LAYOUT`、`SUMMARY` | 区域排版扩展。命名查询返回 `writes`、样式依赖和包内文档。 |
| `typeast inspect renderers` | `RENDERER`、`SUMMARY` | 渲染器名称和摘要。别名以 `note -> markdown` 的形式标明目标。 |
| `typeast inspect hooks` | `STAGE`、`HOOK`、`SUMMARY` | 按执行阶段列出 hook 名称和摘要。 |
| `typeast inspect styles` | `STYLE SET`、`STYLES`、`RENDERERS` | `STYLES` 是集合内的样式数量。`RENDERERS` 列出关联渲染器，全局生效的集合显示 `global`。存在 Layout 依赖时追加 `LAYOUTS` 列。 |

例如，下表中的 `example.body` 包含 10 个样式，供两个渲染器使用。`example.shared` 对所有文档生效。要查看全局集合的显式关联，可运行 `typeast inspect styles example.shared`。

```text
STYLE SET       STYLES  RENDERERS
example.body        10  appendix, chapter
example.shared       3  global
```

摘要优先使用显式声明，其次取回调文档字符串首行。没有说明时显示 `-`，JSON 中的 `summary` 为空字符串。表头只用于终端文本清单。自动化脚本可使用 `--json` 读取稳定的结构化字段。

按名称查询可查看完整说明、实现来源和签名。仅查询单项时，Typeast 才会读取扩展声明的包内 Markdown 并输出全文。未声明 `docs` 时使用回调文档字符串。比如 `typeast inspect parsers composable-markdown` 会说明组合模板如何展开，并给出 Markdown 清单示例。Hook 详情会标明启用的特性，例如 `word-update` 需要 Word 并参与布局处理。

这些命令默认加载当前工作区的插件。查找不到 `workspace.yml` 时只列出内置扩展。用 `--builtins` 跳过工作区，或用 `--config` 明确选择配置，两者互斥。指定的配置缺失、无效或插件加载失败时命令报错。查询清单会导入插件、调用工厂并执行注册，无需提供模板。仅在可信工作区加载插件。

Agent 可以按需选择 JSON 输出范围。

- `inspect --json` 返回精简的 `parsers`、`renderers`、`aliases`、`layouts`、`styles` 和 `hooks` 数组。每项含 `name` 和 `summary`，别名另含 `target` 与 `parser`，hook 另含 `stage`。
- `inspect parsers --json`、`inspect renderers --json`、`inspect layouts --json` 和 `inspect hooks --json` 返回分类清单，包括 `summary`、`docs` 和注册信息。渲染器还提供 `section`、`page_break` 和声明依赖的样式集名称数组 `styles`，别名提供渲染器 `target` 与解析器 `parser`。清单不读取文档正文。底层命令临时加载的 `--extension` 文件不在工作区清单内。
- `inspect parsers 名称 --json`、`inspect renderers 名称 --json`、`inspect layouts 名称 --json` 和 `inspect hooks 名称 --json` 将单项放在 `detail` 中。`detail.kind` 为 `parser`、`renderer`、`alias`、`layout` 或 `hook`。`detail.docs` 给出包资源引用或 `null`，`detail.documentation` 给出 Markdown 正文或回调文档字符串，两者均缺失时正文为空字符串。别名的 `target_renderer` 仅提供目标的注册信息。可按目标名称另行查询文档。
- `inspect styles --json` 返回具名样式集的 `name`、`summary`、`global_scope`、`renderers` 和 `keys`。`renderers` 列出装饰器声明或手工关联该集合的渲染器，与 `inspect renderers` 的 `styles` 对应。集合全局生效后仍保留这些关联。被 Layout 引用的集合另外提供 `layouts` 名称数组。`inspect styles 名称 --json` 在 `detail.styles` 中按 Word 样式键列出类型、显示名和选项。这是插件注册时的定义，入口 YAML 的覆盖值在构建时合并。
- `hooks` 按阶段列出回调，标明 `stage`、`requires_word`、`layout` 和 `read_only`。注册的步骤是否执行取决于当前入口的配置。

例如 `typeast inspect parsers composable-markdown --builtins --json` 返回 `detail.docs` 为 `typeast::docs/compose.md`，`detail.documentation` 包含组合模板示例。参数、限制和示例统一在 Markdown 中维护。扩展作者可参考[扩展元数据与包内文档](src/typeast/README.zh-CN.md#扩展元数据与包内文档)。

`inspect pipeline` 使用 `publish` 的配置合并和队列解析规则。它与 `check` 一样会运行入口的 `pre-parse` 队列、所选 Parser、`post-parse` 及工作区 AST 准备回调。插件在这些阶段的代码会实际执行。引擎在 `pre-render` 之前停止，不生成 DOCX，不启动 Word 或执行 Git 比对。可用 `--no-diff` 查看跳过 Git 审阅的计划。

| JSON 字段 | 用途 |
| --- | --- |
| `config`、`source`、`profile`、`plugins`、`pandoc` | 定位配置和入口，核对 profile、插件工厂及 Pandoc 版本。 |
| `requested_parser`、`parser`、`requested_renderer`、`renderer` | 对照请求值和生效的解析器、渲染器。没有显式指定解析器时 `requested_parser` 为 `null`。 |
| `queues` | 按阶段列出入口的有效队列，模板别名不向队列添加步骤。 |
| `templates`、`parts`、`bindings` | 模板加载与回放信息、最终部件顺序和正文中显式绑定的 Div。重复实例保留。 |
| `ast_schedule` | 按阶段列出完整 AST 的处理顺序。每项的 `paths` 表示覆盖的来源，整个列表对应一次调用。 |
| `output`、`output_read_only`、`requires_word` | 发布预定路径、只读设置，以及发布前或发布后队列中是否存在声明需要 Word 的步骤。插件自行调用的外部工具由插件说明。实际路径可能因文件占用而变化。 |

入口合并工作区默认配置、include 和 profile 后确定六个构建队列。入口统一选择 profile，子模板和显式绑定可以通过同名 `profiles` 覆盖各自的参数。只有入口的 `build` 生效。`parser: composable-markdown` 支持嵌套清单。普通正文可以用 [Div 的 `renderer` 属性](src/typeast/docs/markdown.zh-CN.md) 指定块渲染器。用 `typeast inspect renderers markdown` 查看 `{.yaml .typeast-params}` 参数块示例。Div 属性和参数块中的 `build` 选项不参与构建。`inspect pipeline` 展示预检阶段发现的绑定，实际调用顺序可从[构建报告](#构建报告)中按先子后父的顺序读取。

## 结构化诊断

`check` 和所有 `inspect` 查询都支持 `--json`。成功结果和错误诊断均在 stdout 输出一个 UTF-8 JSON 对象，中文直接显示，换行和引号等按 JSON 规则转义。插件的普通 `print` 输出转到 stderr。对象包含 `schema_version`（当前为 `1`）、`command`、`ok`、`diagnostics`。成功时退出码为 0，诊断数组为空，查询结果位于同一对象的顶层。检查失败时退出码为 1，返回首个错误。参数用法错误由命令行解析器以文本报告，退出码为 2。

每条诊断包含 `code`、`message`、`path`、`field` 和 `hint`。无法定位的路径或字段为 `null`。例如入口将 `word-update` 放进 `build.post-parse` 时，`code` 为 `wrong_hook_stage`，`path` 指向入口，`field` 为 `build.post-parse`。调用方可按错误码选择后续操作。

| 错误码示例 | 建议操作 |
| --- | --- |
| `workspace_not_found`、`invalid_workspace`、`invalid_yaml` | 核对配置路径、YAML 结构和字段类型。 |
| `invalid_renderer_params` | 核对 `typeast-params` 的 YAML 映射、键名及其与 Div 属性的冲突。 |
| `plugin_load_error`、`plugin_init_error` | 核对插件安装、工厂名和选项。 |
| `documentation_error` | 按 `path` 中的资源引用核对安装包、Markdown 文件及 UTF-8 编码。 |
| `unknown_renderer`、`unknown_hook`、`wrong_hook_stage` | 查询同一配置下的渲染器或 hook 清单。 |
| `unknown_profile`、`unknown_build_option`、`invalid_queue` | 检查指定 profile、构建键名和队列列表。 |
| `template_cycle`、`replay_queue_conflict` | 检查模板引用链，或在源模板配置步骤后重新生成展开稿。 |

## 预检、渲染和发布

```text
typeast check layout.md --profile draft
typeast render layout.md -o preview.docx
typeast publish layout.md --profile draft
typeast publish layout.md --keep-intermediate --no-diff
```

`check` 加载真实配置并执行源码及 `post-parse` 队列，因此能发现动态组装的子模板、循环引用和配置错误。需要验证渲染器实际生成的内容，例如跨部件 `ctx.defer` 回调解析的引用，应运行 `render` 或 `publish`。

| 发布参数 | 作用 |
| --- | --- |
| `--keep-intermediate` | 将进入 `pre-publish` 前的 DOCX 另存于 `<output-dir>/intermediate/`。实际路径记录在 `intermediate_output`，`-o` 仍指定最终成品路径。 |
| `--no-diff` | 直接发布当前工作树，跳过 Git 比对。`inspect pipeline` 也接受该选项。与其他差异参数互斥。 |
| `--diff-base 提交` | 显式指定基准提交。队列含 `git-review` 时，自动比对默认使用 `HEAD`。 |
| `--diff-target 提交` | 显式指定目标提交。省略时目标是当前工作树。 |
| `--diff-deletions {comments,strike}` | 选择删除内容的展示方式，默认是 Word 批注。 |

省略 `--diff-target` 时，干净工作树的 `target_commit` 使用 HEAD 的完整 SHA，`target` 仍为 `working-tree`。如果与基准相同且审阅之前没有写入步骤，报告记录 `skipped: identical-commits`，跳过基准渲染和 DOCX 比对。详见 [Git 审阅](src/typeast/docs/git-review.zh-CN.md)。

显式差异参数要求 `build.pre-publish` 选择 `git-review`。自动读取的 Git 基准含有已移除的配置时，发布会提示迁移、在 `git-review` 的报告中记录 `skipped: legacy-configuration`，再继续处理当前稿。显式指定同一基准会报错。基准在内存中执行到 `post-render`。目标按队列顺序执行，建议将 `git-review` 放在改变文档内容的发布步骤之前。

要在发布前关闭已保存的旧 Word 窗口、发布后打开实际写出的成品，可在入口的 YAML frontmatter 中定义以下 profile，再运行 `typeast publish layout.md --profile interactive`。打开和关闭窗口只由队列控制。

```yaml
profiles:
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
```

`pre-publish-append` 保留已有队列并补入尚未选中的步骤。`post-publish` 替换原列表，如有其他发布后动作，需一并列出。

在 Windows 桌面 Word 环境下，将上例的发布后队列改为 `post-publish: [export-pdf, open-output]` 即可先导出同名 PDF，再打开 DOCX。只导出 PDF 时使用 `post-publish: [export-pdf]`。成功后会替换同名 PDF。详见 [PDF 导出](src/typeast/docs/export-pdf.zh-CN.md) 或运行 `typeast inspect hooks export-pdf --builtins`。

发布后动作失败会停止余下动作并返回错误。已写出的 DOCX 和报告仍可使用，报告中的 `post_publish` 会记录已执行的动作及失败原因。[发布后处理](src/typeast/README.zh-CN.md#发布后处理)

## 构建报告

`publish` 自动在实际 DOCX 旁写同名 `.build.json`。`check`、`inspect` 和 `render` 不写发布报告。终端进度及扩展日志走 stderr，`--quiet` 关闭进度输出，报告照常写入。

`style_sets` 是本次文档启用的具名样式集列表，按名称排序去重。`inspect pipeline` 也提供这个字段。预检停在 `post-parse`，若 `pre-render` 修改了 Div 绑定，以最终报告为准。

`parsers` 按调用开始顺序记录解析器，每项以解析器名称为键，含 `source`、`status`、`elapsed_seconds` 和 `report`。普通 Markdown 联合读取只记录一次 `composable-markdown`，`report.sources` 是该次组装的输入数。单独调用的子解析器另列一项，父调用耗时已包含子调用。展开稿回放记录 `markdown`。

`hooks` 按阶段分组。每个数组元素只含一个名称，重复项按实际执行顺序分别计时。仅记录实际执行的队列项。

`renderers` 按文档顺序保存一组调用树。入口渲染器位于根节点，展开得到的部件与手写 Div 使用相同的子节点结构。每个节点都以渲染器名称为唯一的键，同名调用各占一项。

- `children` 按出现顺序记录显式绑定了 `renderer` 的 Div。嵌套绑定归入最近的已绑定祖先，没有已绑定祖先时归入入口节点。普通容器和用于展开的 `composable-markdown` 不单独占节点。没有子节点时省略 `children`。
- 通过 `source`、树中位置和 `section_id` 定位渲染器调用。Div 节点还带有 `div_id`，未指定标识符时为空字符串。
- `exports` 记录当前 Renderer 通过 `ctx.section.export` 提交的 JSON 对象，未写入时为 `{}`。嵌套和重复调用各自记录。Layout 读取同一节内全部写入者的汇总结果。请避免将敏感数据放入输出。
- `report` 只保存本次调用写入的数据。`elapsed_seconds` 记录本次渲染耗时，不含子节点调用和 `ctx.defer()` 延后执行的工作。

下面的报告节选中，两个 `callout` 依次执行，最后执行部件的 `markdown` 渲染器。

```json
{
  "parsers": [
    {"markdown": {"source": "intro.md", "elapsed_seconds": 0.02, "status": "completed", "report": {}}}
  ],
  "hooks": {
    "post-parse": [
      {"normalize": {"elapsed_seconds": 0.12, "status": "completed", "report": {}}},
      {"expand-macros": {"elapsed_seconds": 0.35, "status": "completed", "report": {"expanded": 3}}},
      {"normalize": {"elapsed_seconds": 0.08, "status": "completed", "report": {}}}
    ]
  },
  "renderers": [
    {
      "markdown": {
        "source": "intro.md",
        "elapsed_seconds": 0.03,
        "status": "completed",
        "section_role": "container",
        "section_id": null,
        "exports": {},
        "report": {},
        "children": [
          {"callout": {"source": "intro.md", "div_id": "tip", "section_role": "leaf", "section_id": 0, "elapsed_seconds": 0.01, "status": "completed", "exports": {}, "report": {"kind": "tip"}}},
          {"callout": {"source": "intro.md", "div_id": "", "section_role": "leaf", "section_id": 1, "elapsed_seconds": 0.02, "status": "completed", "exports": {}, "report": {"kind": "note"}}}
        ]
      }
    }
  ]
}
```

旧报告可能没有 `exports`。读取所有调用的脚本需要递归遍历 `children`。下面的生成器按实际执行顺序返回名称和记录，也能读取旧版的平铺数组。示例中的 `data` 是解析后的构建报告。

```python
def renderer_calls(nodes):
    for node in nodes:
        name, record = next(iter(node.items()))
        yield from renderer_calls(record.get("children", ()))
        yield name, record


for name, record in renderer_calls(data["renderers"]):
    print(name, record["source"], record["report"])
```

`layouts` 按声明顺序列出实际执行的 Layout 绑定。每个绑定一项，以 Layout 名称为键。同名的两处声明分别计时，嵌套绑定各自记录覆盖的节。下面的两个绑定共执行了五次。

```json
{
  "layouts": [
    {"label": {"source": "book.md", "sections": [1, 2, 3], "elapsed_seconds": 0.004, "report": {}}},
    {"label": {"source": "parts/notes.md", "sections": [2, 3], "section_ids": {"3": 2}, "elapsed_seconds": 0.002, "report": {"2": {"labels": 3}}}}
  ]
}
```

- `source` 与 Renderer 使用相同的相对路径规则，基准是入口目录。`elapsed_seconds` 累加该绑定的各次调用耗时。
- `sections` 是按调用顺序排列的 Word 物理节序号，从 0 开始。长度就是调用次数，首项对应 `ctx.is_first`。原先读取每条 `section_index` 的脚本可遍历此数组。
- `section_ids` 只记录逻辑节与物理节编号不同的项。键是物理节序号的十进制字符串，值是逻辑 `section_id`，无所属逻辑节时为 `null`。缺少对应键时沿用物理节序号。上例第二个绑定的物理节 2 和 3 都对应逻辑节 2。
- `report` 只保留有内容的 `ctx.report`，键同样是物理节序号字符串。所有调用都没有写入时为 `{}`。同名字段不会相互覆盖。
- 成功时省略 `status`。排版失败会中止发布，`engine.trace.layouts` 中失败的绑定保留 `status: "failed"`、`failed_section`、`error` 和截至失败时的节序号、耗时与报告。
- `typeast inspect pipeline 入口.md --json` 仍提供预检绑定的 `scope_index` 和 `writes`。预检时尚未生成 Word 物理节，未执行的绑定不会进入构建报告。

每次扩展调用可以[写入独立的日志和报告](src/typeast/README.zh-CN.md#注册生命周期接入点)。插件统计写入对应调用的 `report`。组合解析器耗时包含加载子模板和联合读取。Word 分页重试计入所属步骤的耗时。发布后动作失败时，该步的 `status` 为 `failed`，`error` 记录原因。

## 独立验收和清理

```text
typeast verify output/layout.docx
typeast clean --config workspace.yml
```

`verify` 将现有 DOCX 路径和三个预定产物路径（`*-word.docx`、`*-word-check.json`、`*-word.pdf`）交给 `workspace.yml` 中配置的 `validator`。验收规则和写入行为由该回调决定。需要每次发布后自动验收时，可注册 `post-publish` 动作并在队列中启用。

`clean` 清理 `output-dir` 下的 DOCX、`.build.json`、`*-word.pdf` 和 `*-word-check.json`，包括预览及中间稿目录。对 `export-pdf` 生成的普通 PDF，只有同名构建报告记录了成功导出并指向该文件时才会清理。清理结束时从最深层开始删除空子目录，保留输出根目录。含有 `.gitkeep` 或其他文件的目录、目录链接和 `.typeast-verify-*` 验收暂存目录会保留。命令显示的数量只统计删除的文件。

清理和发布共用工作区根目录下的 `.typeast/locks/outputs.lock`，按输出路径锁定不同字节。遇到正在发布的成品时，命令会警告并跳过关联的 DOCX、报告和验收产物。锁文件保留供后续进程复用，输出路径增加不会增加锁文件数量。命令会保留无法删除的 DOCX 所对应的构建报告，并报告清理失败的路径。

旧版使用按路径命名的独立锁文件，与新版不互斥。升级时先结束该工作区的旧版发布和清理进程，再统一切换版本。此后可移除 `.typeast/locks/` 中旧版生成的 64 位十六进制文件名加 `.lock` 后缀的空文件。保留 `outputs.lock`。

成功时退出码为 `0`，检查、构建或验收错误通常返回 `1`，命令用法或参数错误返回 `2`。

## 底层接口

`python -m typeast.engine 入口.md -o 文件.docx` 是独立的底层导出工具。它和工作区命令都通过 `pypandoc` 定位 Pandoc，可直接使用包依赖附带的二进制文件，无需修改 `PATH`。`-o 文件.md` 会生成展开稿，`--extension` 可加载文件式扩展。工作区的 `typeast render` 则使用 `workspace.yml` 的插件和输出配置，并执行 `post-render`。[底层导出与展开稿](src/typeast/README.zh-CN.md#展开稿)

### 分节与分页检查

`typeast inspect renderers 名称` 显示默认的 `section` 与 `page_break`。`typeast inspect pipeline 入口.md --json` 中的 `bindings` 列出实际 Div 的生效值，包括 `render-disable-section` 覆盖后的结果。`.build.json` 的 `renderers` 树保留每次 `ctx.section.export` 的写入结果。Layout 通过 `ctx.exports` 读取本节汇总数据。详见[分节与分页](src/typeast/docs/layout.zh-CN.md#renderer-分节与分页)。

`bindings` 和构建报告中的 Renderer 节点使用 `section_role` 区分 `explicit`、`inherited`、`leaf` 和 `container`。`section_id` 从 0 开始，相同编号的调用向同一逻辑节写入，无所属节时为 `null`。预检和写出共用隐式 Markdown 部件的规划。原生 Word 分节、容器前后的独立文字及修改 AST 的 `pre-render` 钩子可能影响最终物理节编号。物理节请查看 `layouts` 中的 `sections`，再按需查阅 `section_ids`。
