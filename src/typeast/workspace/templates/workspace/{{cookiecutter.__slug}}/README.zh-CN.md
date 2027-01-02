# {{ cookiecutter.__slug }}

[English](README.md) · **简体中文**

{% if cookiecutter.starter == 'plugin' -%}
这是一个 Typeast 插件包，内置三条阅读规则：`transform::reading-note`（添加标签）、`write::note-body`（直接子段落左缩进 12 磅）和 `layout::reading-header`（设置 `.reading-page` 页眉）。在 [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) 中修改样式，在 [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) 中注册扩展。
{% else -%}
在 [manuscript/chapters](manuscript/chapters/) 编写章节，在 [main.md](manuscript/main.md) 编排顺序，在 [defaults.yml](manuscript/defaults.yml) 维护共享样式。无需桌面 Word。

- **`parse`**：执行至 `post-parse` 并校验参数（默认不写文件）。
- **`render`**：将中间 DOCX 写到未占用的路径（默认 `output/intermediate/main.docx`）。
- **`publish`**：发布成品 DOCX 与 `.build.json` 报告。
{% if cookiecutter.starter == 'combined' %}
工作区已通过[阅读预设](src/{{ cookiecutter.__module }}/presets/reading.yml)启用本地规则 `transform::reading-note`、`write::note-body`（缩进 12 磅）和 `layout::reading-header`。
{% endif -%}
{% endif %}
## 开始使用

需要 Python 3.10+ 和 `{{ cookiecutter._typeast_requirement }}`。以下命令均在项目根目录执行。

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

在新环境中，{% if cookiecutter.starter == 'manuscript' %}运行 `python -m pip install --pre "{{ cookiecutter._typeast_requirement }}"` 安装 Typeast。{% else %}运行 `python -m pip install -e .` 安装项目与依赖。{% endif %}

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

下文命令在 Poetry 环境中将 `uv run` 替换为 `poetry run`，在已激活的 Conda / venv 环境中省略 `uv run`。

## 检查与排障

- **导出 Pandoc JSON**：{% if cookiecutter.starter == 'plugin' %}在使用插件的工作区运行 `typeast parse entry.md -o output/main.ast.json --json`{% else %}`uv run typeast parse manuscript/main.md -o output/main.ast.json --json`{% endif %} 将标准 Pandoc JSON 写入新文件，诊断输出到 stdout。关闭输入时出错也可能已导出文件，重试前请核对 `output`。
- **预览构建计划**：{% if cookiecutter.starter == 'plugin' %}`typeast inspect pipeline entry.md --json`{% else %}`uv run typeast inspect pipeline manuscript/main.md --json`{% endif %} 查看 `coverage.executed` / `coverage.planned`、`warnings` 和 `diagnostics`；加 `--final` 在转换后的 AST 上核实预览冲突。
- `init`、`parse`、`inspect`、`render` 和 `publish` 加 `--json` 后向 stdout 写出单个 UTF-8 JSON 对象。参数错误时退出码为 `2`，诊断码为 `invalid_arguments`。
- 即使 `render` 或 `publish` 失败，也请检查 `stage`、`outputs`、`warnings` 和 `diagnostics`。遇到 `output_renamed` 时，按 `outputs` 打开带编号的 DOCX 和配套报告。报告更新失败时，`status` 可能仍为 `running`。
{% if cookiecutter.starter != 'plugin' %}
> `uv run typeast clean` 会清空 `output/` 内的全部文件（含手工修改）。清理前先用 `uv run typeast clean --dry-run` 预览。

## 成品与章节

- 打开 `output/main.docx`，在 `output/main.build.json` 中核对 `schema_version`（版本 3）、`status`、`warnings` 和 `hooks`。从 `renderer.transform`、`renderer.write`、`renderer.layout` 的调用记录中取完整标识，在 `renderer.definitions` 查找定义。需长期保留的副本请移至 `output/` 外。加 `--keep-intermediate` 可同时保留发布前中间稿。
- **添加章节**：新建 `manuscript/chapters/results.md`，在 [main.md](manuscript/main.md) 中独立成段添加 `[结果](chapters/results.md){.compose}`，或运行 `uv run typeast publish manuscript/chapters/results.md` 单独发布。
- **Git 审阅（可选）**：{% if cookiecutter.starter == 'combined' %}在 `manuscript/defaults.yml` 的 `include` 列表中同时保留 `{{ cookiecutter.__module }}::presets/reading.yml` 与 `typeast::presets/review.yml`{% else %}在 `manuscript/defaults.yml` 中加入 `include: typeast::presets/review.yml`{% endif %}，运行 `uv run typeast publish manuscript/main.md --profile review -o output/review.docx` 生成批注审阅稿。
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## 插件开发要点

- **公开导入**：从 `typeast` 导入 `renderer`、`hook`、`toolkit` 和 `read_source`；Markdown 辅助函数（如 `parse_markdown`）从 `typeast.builtins` 导入；`parse`、`ParsedDocument`、`render_bytes` 和 `publish` 从 `typeast.workspace` 导入。
- **规则与 Hook**：用 `@renderer.transform`、`@renderer.write`、`@renderer.layout` 声明规则并在 `Plugin.install(engine)` 注册；整篇文档回调用 `@hook.post_render` 声明并在 `build.post-render` 调度；用 `toolkit.text(..., nonempty=True)` 校验标签。
- **AST 查询与跨进程恢复**：用 `tree = parse(source)` 和 `read_source(source, tree)` 查询作用域与参数；需跨进程渲染时保存 `tree.to_json()`，再通过 `ParsedDocument.from_json(...)` 与 `render_bytes(...)` 恢复。
- 快照记录本地资源指纹。`post-parse` 中尽量保留图片的相对引用，用 `ctx.resource_base` 定位文件。插件可在 `pre-render` 按需重新生成临时图片，待 Writer 嵌入后再清理。
- **测试**：运行 `uv run python -m unittest discover -s tests -v`（见 [test_plugin.py](tests/test_plugin.py)）。
{% endif -%}
{% if cookiecutter.starter == 'combined' %}
## 本地定制

[后续计划](manuscript/chapters/next-steps.md) 已使用 `reading-note`。可在 `manuscript/defaults.yml`（`params.transform.reading-note.label`）、命令行（`--note-label "本次讨论"`）或单个 Div 上覆盖标签。
{% elif cookiecutter.starter == 'plugin' %}
## 在其他工作区中使用

用 `uv build --wheel` 打包（确认包含[阅读预设](src/{{ cookiecutter.__module }}/presets/reading.yml)），在目标环境安装 wheel 后于 `pyproject.toml` 中声明：

```toml
[[tool.typeast.plugins]]
factory = "{{ cookiecutter.__module }}::Plugin"
```

在入口 frontmatter 中引入 `{{ cookiecutter.__module }}::presets/reading.yml`，需要时可用 `--note-label "本次讨论"` 临时覆盖默认值。
{% endif %}
详细的 AI Agent 协作约定见 [AGENTS.md](AGENTS.md)，完整文档见 [Typeast 在线文档](https://chrisis58.github.io/typeast/zh-CN/)。
