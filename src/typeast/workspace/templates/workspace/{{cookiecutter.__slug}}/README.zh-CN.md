# {{ cookiecutter.__slug }}

[English](README.md) · **简体中文**

{% if cookiecutter.starter == 'plugin' -%}
这是一个可复用的 Typeast 插件包。它提供三条阅读规则。在 [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) 中修改提示样式，在 [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) 中注册扩展。测试使用临时原稿。
{% else -%}
在 [manuscript/chapters](manuscript/chapters/) 编写章节，在 [main.md](manuscript/main.md) 中安排顺序，在 [defaults.yml](manuscript/defaults.yml) 中调整共享样式。示例无需桌面 Word。

每次构建选择一条命令即可。`parse` 执行至 `post-parse` 并校验来源参数，默认不写出文件。`render` 在 `post-render` 后写出中间 DOCX。`publish` 执行至 `post-publish`，发布最终 DOCX 和报告。每条命令都包含前面的阶段。默认中间稿路径 `output/intermediate/main.docx` 必须尚不存在。要保留已有草稿，可用 `-o` 指定新路径。
{% endif %}
{% if cookiecutter.starter != 'manuscript' -%}
`transform::reading-note` 添加标签，`write::note-body` 缩进正文段落，`layout::reading-header` 设置 `.reading-page` 的页眉。阅读预设会为入口添加这个类名。

运行 `typeast inspect renderer transform::reading-note --json` 查看选择器和命令行选项。只有一种类型使用该名称时，可以简写为 `typeast inspect renderer reading-note`。脚本请读取始终带类型的 `detail.identifier`。
{% endif %}
## 开始使用

请使用 Python 3.10+ 和 `{{ cookiecutter._typeast_requirement }}`。在已有 Python 项目中运行 `init .` 会保留原有依赖，请核对版本。选择一种环境，在项目根目录运行对应命令。

脚本可为 `init`、`parse` 或 `inspect` 添加 `--json`。即使命令失败，也可以从 stdout 读取单个 JSON 对象。退出码为 `2` 且诊断码为 `invalid_arguments` 时，先修正命令行参数。

{% if cookiecutter.starter == 'plugin' %}在使用该插件的工作区运行 `typeast parse entry.md -o output/main.ast.json --json`，将 `entry.md` 替换为实际入口。{% else %}如需查看组装后的 AST，运行 `uv run typeast parse manuscript/main.md -o output/main.ast.json --json`。{% endif %}`-o` 将标准 Pandoc JSON 写入新文件。再次导出时请更换路径。`--json` 将诊断和路径写到标准输出。

{% if cookiecutter.starter == 'plugin' %}在使用插件的工作区运行 `typeast inspect pipeline entry.md --json`，将 `entry.md` 换成实际入口。{% else %}用 `uv run typeast inspect pipeline manuscript/main.md --json` 检查计划。{% endif %}通过 `coverage.executed` 和 `coverage.planned` 区分已完成与仅规划的步骤。`warnings` 中的预览冲突可能随 Transform 改变。加上 `--final` 可以执行 AST 回调并核实冲突，仍不生成 DOCX。检查失败时请一起核对 `diagnostics` 中的所有错误。

### uv（推荐）

```sh
{% if cookiecutter.starter != 'manuscript' -%}
uv run typeast inspect renderer transform::reading-note
uv run python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
uv run typeast parse manuscript/main.md
uv run typeast render manuscript/main.md
uv run typeast publish manuscript/main.md
{% endif -%}
```

提交 `uv.lock` 后，其他机器可用 `uv sync --locked` 复现环境。

### Conda 或 venv + pip

沿用已激活的环境。在新环境中，{% if cookiecutter.starter == 'manuscript' %}用 `python -m pip install --pre "{{ cookiecutter._typeast_requirement }}"` 安装 Typeast。{% else %}使用默认打包配置时，可用 `python -m pip install -e .` 安装项目及依赖。{% endif %}

```sh
{% if cookiecutter.starter != 'manuscript' -%}
typeast inspect renderer transform::reading-note
python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
typeast parse manuscript/main.md
typeast render manuscript/main.md
typeast publish manuscript/main.md
{% endif -%}
```

### Poetry 2

```sh
poetry install --no-root
{% if cookiecutter.starter != 'manuscript' -%}
poetry run typeast inspect renderer transform::reading-note
poetry run python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
poetry run typeast parse manuscript/main.md
poetry run typeast render manuscript/main.md
poetry run typeast publish manuscript/main.md
{% endif -%}
```

后续命令在 Poetry 环境中将 `uv run` 换成 `poetry run`，在 Conda 或 venv 环境中省略 `uv run`。
{% if cookiecutter.starter != 'plugin' %}
> `uv run typeast clean` 会清空 `output/`，包括在 Word 中手工修改过的文件。需要保留的副本请另存到目录外。先用 `uv run typeast clean --dry-run` 预览清理范围。

## 添加章节

打开 `output/main.docx` 查看成品。`output/main.build.json` 中的 `renderer.transform`、`renderer.write` 和 `renderer.layout` 分阶段记录实际调用。读取报告前先核对格式版本 `schema_version`。`typeast_version` 记录构建时使用的引擎版本。

新增 `manuscript/chapters/results.md` 后，在 [main.md](manuscript/main.md) 中加入独立成段的 `[结果](chapters/results.md){.compose}`。也可以用 `uv run typeast publish manuscript/chapters/results.md` 单独发布这一章。
{% endif -%}
{% if cookiecutter.starter == 'manuscript' %}
## 可选的审阅配置

在 `manuscript/defaults.yml` 中加入 `include: typeast::presets/review.yml` 即可引入 `review` 配置。用 `uv run typeast inspect pipeline manuscript/main.md --profile review` 查看队列。默认构建沿用原有队列。
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## Python 导入路径

用 `from typeast import hook, renderer, toolkit` 导入装饰器和辅助工具。示例用 `@renderer.transform` 添加标签，用 `@renderer.write` 设置段落缩进，用 `@renderer.layout` 配置页眉。要处理整份 DOCX，用 `@hook.post_render` 声明回调。

在 `Plugin.install(engine)` 中向宿主传入的管线注册装饰后的函数。规则由选择器匹配触发。同一阶段内的 `name` 必须唯一，需要相互覆盖的规则使用相同的 `key`。要执行已注册的 Hook，还需在入口或默认配置的 `build.post-render` 里列出它的名称。

提示块规则通过 `ctx.meta.param("label", fallback)` 读取生效的标签，再用 `toolkit.text(..., nonempty=True)` 校验。标签可用文本或数字。空白字符串和布尔值会触发包含 `reading-note.label` 的错误。要提取 Pandoc 节点的文本，使用 `toolkit.plain(node)`。

读取 Markdown 片段时用 `from typeast.builtins import parse_markdown`。调用 Pandoc 处理其他格式时用 `from typeast import pandoc`。[插件测试](tests/test_plugin.py) 用 `from typeast.workspace import publish` 发布临时工作区中的文稿。

要检查 `post-parse` 后的内存 AST，从 `typeast.workspace` 导入 `parse`，用 `tree = parse(source)` 取得结果。再从 `typeast` 导入 `read_source`，使用 `read_source(source, tree)` 查询来源和局部参数。
{% endif -%}
{% if cookiecutter.starter == 'combined' %}
## 修改本地插件

[后续计划](manuscript/chapters/next-steps.md) 使用了 `reading-note`。在 [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) 中修改样式，在 [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) 注册扩展。`path = "src"` 让 Typeast 直接加载本地插件。包内请使用相对导入。

`manuscript/defaults.yml` 通过 `include: {{ cookiecutter.__module }}::presets/reading.yml` 加载[阅读预设](src/{{ cookiecutter.__module }}/presets/reading.yml)。在同一份默认配置中设置 `params.transform.reading-note.label` 即可覆盖预设。运行 `uv run typeast publish manuscript/main.md --note-label "本次讨论"` 可临时更改。单个 Div 的 `label` 优先级更高。两者都未设置时，转换规则读取 `provide.reading.label`，最后使用内置标签。
{% elif cookiecutter.starter == 'plugin' %}
## 在其他工作区中使用

`path = "src"` 供本地开发使用。用 `uv build --wheel` 构建插件包。如果在已有项目中初始化，请先确认构建后端会将[阅读预设](src/{{ cookiecutter.__module }}/presets/reading.yml) 作为包数据分发。在目标工作区的 Python 环境中安装 wheel，再把以下声明加入其 `pyproject.toml`。

```toml
[[tool.typeast.plugins]]
factory = "{{ cookiecutter.__module }}::Plugin"
```

在入口 frontmatter 中用 Python 包名引用预设。可以用 `--note-label "本次讨论"` 临时覆盖 `params.transform.reading-note.label`。若 Div 显式声明了 `label`，则优先使用局部值。

```markdown
---
include: {{ cookiecutter.__module }}::presets/reading.yml
---

::: {.reading-note}
请选出**一段引文**与大家分享。
:::
```
{% endif %}
[Typeast 文档](https://chrisis58.github.io/typeast/zh-CN/)
