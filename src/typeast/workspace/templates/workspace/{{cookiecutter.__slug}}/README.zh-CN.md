# {{ cookiecutter.__slug }}

[English](README.md) · **简体中文**

编辑 [manuscript/chapters](manuscript/chapters/) 中的章节，按推荐主入口 [manuscript/main.md](manuscript/main.md) 的组合链接顺序生成一份可编辑的 Word 文档（也可自由重命名或新增入口文件）。示例无需桌面 Word。

## 首次构建

在工作区根目录使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.10+。如果工作区由未发布的源码生成，先运行 `uv add --editable ../typeast`，将路径换成对应的源码目录。

```sh
uv sync
{% if cookiecutter.starter == 'renderer' -%}
uv run typeast inspect renderers reading-note
{% endif -%}
uv run typeast check manuscript/main.md
uv run typeast publish manuscript/main.md
```

在 [pyproject.toml](pyproject.toml) 的 `[tool.typeast]` 中设置工作区路径和插件，在 [manuscript/defaults.yml](manuscript/defaults.yml) 中维护共享样式和构建配置。

将 `uv.lock` 与 `pyproject.toml` 一同提交。其他机器可用 `uv sync --locked` 复现环境。

打开 `output/main.docx` 查看成品。配套的 `output/main.build.json` 记录了构建过程，可能含有本地路径。这两个文件均由构建器生成。

## 添加章节

在 `manuscript/chapters/` 下新建章节文件（例如 `manuscript/chapters/results.md`，普通 Markdown 无需写 frontmatter），在 [manuscript/main.md](manuscript/main.md) 中加入独立成段的 `[结果](chapters/results.md){.compose}`，与前后内容用空行隔开，然后重新发布。也可以用 `uv run typeast publish manuscript/chapters/results.md` 单独构建章节。共享样式在 [manuscript/defaults.yml](manuscript/defaults.yml) 中调整。

## 自定义插件与命令

{% if cookiecutter.starter == 'markdown' -%}
当前示例仅使用内置 Markdown 渲染器。启用本地插件时，在根目录运行 `uv sync`，取消 [pyproject.toml](pyproject.toml) 中 `[[tool.typeast.plugins]]` 和 `factory` 两行的注释，再把下面的提示段加入 [next-steps.md](manuscript/chapters/next-steps.md)。
{% else -%}
[后续计划](manuscript/chapters/next-steps.md) 已使用本地插件。可以尝试修改提示标题或块内的 Markdown。
{% endif %}
```markdown
::: {renderer="reading-note" label="会前准备"}
请选出**一段引文**与大家分享。
:::
```

在 [renderers.py](src/{{ cookiecutter.__module }}/renderers.py) 中调整样式，新增扩展在 [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) 中通过 `engine.register(...)` 注册。如需为工作区增加自定义命令，可在根目录 [pyproject.toml](pyproject.toml) 的 `[project.scripts]` 中声明。

运行 `uv run python -m unittest discover -s tests -v` 执行 [tests/test_plugin.py](tests/test_plugin.py) 中的隔离插件测试。更多解析器、Hook 与布局说明见 [Typeast 文档站](https://chrisis58.github.io/typeast/zh-CN/) 与[插件开发实战](https://chrisis58.github.io/typeast/zh-CN/extending/plugin-tutorial)。
