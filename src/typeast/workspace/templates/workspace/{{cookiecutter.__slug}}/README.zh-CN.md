# {{ cookiecutter.__slug }}

[English](README.md) · **简体中文**

编辑 [manuscript/chapters](manuscript/chapters/) 中的章节，在 [manuscript/main.md](manuscript/main.md) 中调整章节顺序。[pyproject.toml](pyproject.toml) 的 `[tool.typeast]` 已配置默认入口 `entry = "manuscript/main.md"`。重命名入口时请同步更新 `entry`。

## 首次构建

在工作区根目录使用 Python 3.10+。示例无需桌面 Word。

### uv（推荐）

```sh
{% if cookiecutter.starter == 'renderer' -%}
uv run typeast inspect renderers reading-note
{% endif -%}
uv run typeast check
uv run typeast publish
```

首次执行 `uv run` 时会自动安装当前项目及其依赖。使用 uv 时，请将 `uv.lock` 纳入版本控制，其他机器可用 `uv sync --locked` 复现环境。如果使用未发布的 Typeast 源码，先运行 `uv add --editable ../typeast`，按实际位置调整源码路径。

### Conda 或 venv + pip

沿用运行 `typeast init .` 时的环境。克隆已有工作区时，选择一种环境即可，跳过初始化。

- **Conda** — 运行 `conda create -n {{ cookiecutter.__slug }} python=3.12 pip` 和 `conda activate {{ cookiecutter.__slug }}`。
- **venv** — 运行 `python -m venv .venv`，在 PowerShell 中用 `.\.venv\Scripts\Activate.ps1` 激活，在 Bash 或 Zsh 中用 `source .venv/bin/activate` 激活。

```sh
python -m pip install -e .
typeast check
typeast publish
```

{% if cookiecutter.starter == 'markdown' -%}
如果已安装 Typeast，可以直接发布内置 Markdown 示例，等到启用本地插件或运行测试时再安装当前项目。

{% endif -%}
### Poetry 2

直接使用现有的 `pyproject.toml`。Poetry 负责安装依赖，再通过 setuptools 以可编辑方式安装本地插件。

```sh
poetry install --no-root
poetry run python -m pip install --no-deps -e .
poetry run typeast check
poetry run typeast publish
```

{% if cookiecutter.starter == 'markdown' -%}
仅使用内置 Markdown 示例时，可以跳过第二条安装本地插件的命令。

{% endif -%}
后续示例中的 `uv run` 在 Poetry 环境中替换为 `poetry run`，在已激活的 Conda 或 venv 环境中省略。

打开 `output/main.docx` 查看成品。配套的 `output/main.build.json` 记录了构建过程，分享前请检查其中的本地路径。

## 添加章节

在 `manuscript/chapters/` 下新建章节文件（例如 `manuscript/chapters/results.md`，普通 Markdown 无需写 frontmatter），在 [manuscript/main.md](manuscript/main.md) 中加入独立成段的 `[结果](chapters/results.md){.compose}`，与前后内容用空行隔开，然后重新发布。也可以用 `uv run typeast publish manuscript/chapters/results.md` 单独构建章节。共享样式在 [manuscript/defaults.yml](manuscript/defaults.yml) 中调整。

## 自定义插件与命令

{% if cookiecutter.starter == 'markdown' -%}
当前示例仅使用内置 Markdown 渲染器。启用本地插件时，按上文安装当前项目，取消 [pyproject.toml](pyproject.toml) 中 `[[tool.typeast.plugins]]` 和 `factory` 两行的注释，再把下面的提示段加入 [next-steps.md](manuscript/chapters/next-steps.md)。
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
