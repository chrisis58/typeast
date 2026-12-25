{% if cookiecutter.language == 'zh-CN' -%}
# {{ cookiecutter.__slug }} 工作区协作约定

## 修改前

- 从工作区根目录运行命令。先读 `README.zh-CN.md`、`workspace.yml`、`defaults.yml` 和 `pages/report.md`，确认入口、样式和章节顺序。
- `pages/` 下的 Markdown 和引用资源是文稿来源。编辑前检查现有改动，保留作者的内容、事实、引用和未提交修改。
- `output/` 和 `.typeast/` 由构建器管理。直接修改源文件，避免手改 DOCX 或将报告里的本地路径提交到仓库。

## 写作和扩展

- 新建章节时将 `templates/chapter.md` 复制到 `pages/`，填写标题和正文，在 `pages/report.md` 按顺序增加一条相对链接。图片路径相对于所在章节。
- 通用样式放在 `defaults.yml`，整篇文档的构建队列由入口决定。普通排版优先用 Markdown 和样式配置。
{% if cookiecutter.starter == 'renderer' -%}
- 当前工作区启用了插件。首次运行前在已安装 Typeast 的环境中执行 `python -m pip install -e ./plugin`。参考 `pages/next-steps.md` 中的 `reading-note` 绑定。
{% else -%}
- 当前工作区只依赖内置渲染器。需要自定义渲染器时，运行 `python -m pip install -e ./plugin`，再取消 `workspace.yml` 中两行插件配置的注释。
{% endif -%}
- 在 `plugin/src/{{ cookiecutter.__module }}/renderers.py` 中新增 `@renderer` 函数，返回 Pandoc 块列表。在同目录的 `__init__.py` 中导入函数，用 `Plugin.install` 注册。保持 Typeast 引擎与本地扩展分离。

## 验证与交接

1. 运行 `typeast check pages/report.md`，检查组合清单、配置和绑定。
2. 插件启用后用 `typeast inspect renderers reading-note` 检查注册。新增渲染器时换成对应名称。
3. 运行 `typeast publish pages/report.md`，核对 `output/report.docx` 和 `output/report.build.json`。只做预检无法验证渲染结果。改动排版后检查受影响的段落、表格和分页。
4. 说明改了哪些源文件、运行了哪些检查及未验证项。未实际查看 Word 版式时明确说明。
{% else -%}
# {{ cookiecutter.__slug }} workspace guidelines

## Before editing

- Run commands from the workspace root. Read `README.md`, `workspace.yml`, `defaults.yml` and `pages/report.md` to identify the entry, shared styles and chapter order.
- Edit the Markdown and referenced assets in `pages/`. Review existing changes first. Preserve the author's facts, citations and unrelated work.
- Typeast manages `output/` and `.typeast/`. Make corrections in source files. Keep generated DOCX files and local paths from reports out of version control.

## Writing and extensions

- Copy `templates/chapter.md` into `pages/`, replace the heading and body, then add one relative link in `pages/report.md` at the intended position. Resolve images relative to their chapter.
- Put shared styles in `defaults.yml`. The entry controls build queues. Prefer ordinary Markdown and style settings for routine formatting.
{% if cookiecutter.starter == 'renderer' -%}
- The workspace plugin is enabled. Run `python -m pip install -e ./plugin` once in an environment with Typeast installed. See the `reading-note` binding in `pages/next-steps.md`.
{% else -%}
- This workspace uses built-ins only. To activate custom rendering, run `python -m pip install -e ./plugin` and uncomment both plugin configuration lines in `workspace.yml`.
{% endif -%}
- Add `@renderer` functions in `plugin/src/{{ cookiecutter.__module }}/renderers.py` and return Pandoc blocks. Import the functions in the sibling `__init__.py` and register them in `Plugin.install`. Keep project-specific behavior in the local plugin.

## Verification and handoff

1. Run `typeast check pages/report.md` to check composition, settings and bindings.
2. When the plugin is active, inspect registration with `typeast inspect renderers reading-note`. Substitute the new renderer name when adding one.
3. Run `typeast publish pages/report.md` and check `output/report.docx` and `output/report.build.json`. Preflight alone cannot verify renderer output. Review affected paragraphs, tables and pagination after layout edits.
4. Report changed sources, checks run and anything unverified. Say whether you inspected the layout in Word.
{% endif -%}
