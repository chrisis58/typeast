# {{ cookiecutter.__slug }}

[English](README.md) · **简体中文**

编辑 [pages](pages/) 中的两章内容，按[入口清单](pages/report.md)的顺序生成一份可编辑的 Word 文档。示例无需桌面 Word。

## 首次构建

请激活已安装 Typeast 的 Python 3.10+ 虚拟环境。若尚未安装，可从本地 Typeast 仓库安装，或在已有 Git 的环境中运行 `python -m pip install "git+https://github.com/chrisis58/typeast.git"`。以下命令在本工作区根目录执行。

```sh
{% if cookiecutter.starter == 'renderer' -%}
python -m pip install -e ./plugin
typeast inspect renderers reading-note
{% endif -%}
typeast check pages/report.md
typeast publish pages/report.md
```

打开 `output/report.docx` 查看成品。配套的 `output/report.build.json` 记录了构建过程，可能含有本地路径。这两个文件均由构建器生成。

## 添加章节

将 [templates/chapter.md](templates/chapter.md) 复制为 `pages/results.md`，填写标题和正文。在 [report.md](pages/report.md) 的清单中另起一行写入 `- [结果](results.md)`，然后重新发布。也可以用 `typeast publish pages/results.md` 单独构建章节。共享样式在 [defaults.yml](defaults.yml) 中修改。

## 自定义渲染器

{% if cookiecutter.starter == 'markdown' -%}
当前示例只用内置 Markdown 渲染器。试用本地插件时，运行 `python -m pip install -e ./plugin`，取消 [workspace.yml](workspace.yml) 中 `# plugins:` 和 `#   - factory:` 两行的注释。再把下面的提示段加入 [next-steps.md](pages/next-steps.md)。
{% else -%}
[后续计划](pages/next-steps.md) 已使用本地插件。可以尝试修改提示标题或块内的 Markdown。
{% endif %}
```markdown
::: {renderer="reading-note" label="会前准备"}
请选出**一段引文**与大家分享。
:::
```

在 [renderers.py](plugin/src/{{ cookiecutter.__module }}/renderers.py) 中调整标题样式。新增渲染器时，用 `@renderer` 声明唯一名称，在 [__init__.py](plugin/src/{{ cookiecutter.__module }}/__init__.py) 中导入函数并传给 `engine.register`。可以在章节的 YAML 文件头中写 `renderer: your-name`，也可以在 Div 上写 `renderer="your-name"`。

运行 `typeast inspect renderers reading-note`，然后重新构建。使用可编辑安装后，修改 Python 源码会在下次运行时生效。解析器、Hook 和布局扩展见[扩展开发指南](https://github.com/chrisis58/typeast/blob/main/EXTENDING.zh-CN.md)。
