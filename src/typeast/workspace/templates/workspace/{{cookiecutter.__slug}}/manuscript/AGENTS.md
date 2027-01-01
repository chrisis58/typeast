{% if cookiecutter.language == 'zh-CN' -%}
# 原稿写作约定（`manuscript/`）

- `manuscript/` 顶层保留 `AGENTS.md`、入口模板 `main.md` 和共享配置 `defaults.yml`。章节放在 `chapters/`，按需创建 `figures/` 和 `appendices/`。
- 在工作区根目录运行 `typeast parse manuscript/main.md --json`，解析全文并校验参数。需要核对渲染时，用 `typeast render manuscript/main.md` 写到未占用的路径。正式发布可直接运行 `typeast publish manuscript/main.md`。
- 交给脚本处理时，可用 `typeast publish manuscript/main.md --quiet --json`。即使失败也要检查 `outputs` 和 `warnings`。若出现 `output_renamed`，请核对新生成的带编号 DOCX 及其配套报告，保留原文件。
- 模板的 `build.read-only` 为 `false`，重新发布可能覆盖手工编辑的文件。请把要保留的副本另存到 `output/` 之外。若需在同一次发布中保留中间稿，运行 `typeast publish manuscript/main.md --keep-intermediate`。
- 检查组合后的 ID 和引用文字时，可运行 `typeast parse manuscript/main.md -o output/main.ast.json --json`。标准 Pandoc JSON 写入新文件，诊断留在标准输出。图片的相对路径以入口目录为基准，绝对路径仍指向原文件。
- 在 `manuscript/chapters/` 下新增章节后，在 `manuscript/main.md` 中插入独立成段的 `[结果](chapters/results.md){.compose}`，前后留空行。图片和附件路径相对于所在章节文件。
- 保留作者的事实、引用、语气与未提交修改。不要虚构内容。
- 标题等正文信息写在顶层。扩展专用默认值写在 `params.<类别>.<名称>` 下，局部 Div 参数只影响当前实例。用 `provide` 为子树提供共享值。
- 在 `defaults.yml` 中用 `include` 引入已启用包中的 YAML。显式列表会整体替换先前的列表，用 `typeast inspect pipeline manuscript/main.md` 核对最终队列。
- 合并单元格可用完整的 HTML `<table>`。用 `typeast inspect parsers composable-markdown --lang zh-CN` 查看图表、脚注和相对路径的处理规则。
- 原稿使用语义 class。用 `typeast inspect pipeline manuscript/main.md --explain Table --json` 预览表格规则。有冲突警告时加 `--final` 核实，失败时逐项查看 `diagnostics`。用 `typeast inspect renderer write::table-header` 查看内置表头规则。
- 共享页面设置与样式放在 `manuscript/defaults.yml`，整篇文档的构建队列由入口文件控制；常规排版优先使用 Markdown 语法和样式配置。
{% else -%}
# Manuscript authoring guidelines (`manuscript/`)

- Keep `AGENTS.md`, the entry template `main.md` and shared settings in `defaults.yml` at the root of `manuscript/`. Store chapters in `chapters/` and add `figures/` or `appendices/` as needed.
- From the workspace root, run `typeast parse manuscript/main.md --json` to parse the full document and validate parameters. To inspect a draft, use `typeast render manuscript/main.md` with an unused path. For publication, run `typeast publish manuscript/main.md` directly.
- For scripts, run `typeast publish manuscript/main.md --quiet --json`. Check `outputs` and `warnings` even on failure. When `output_renamed` appears, review the numbered DOCX and its matching report. Leave the previous document in place.
- The starter sets `build.read-only` to `false`. Publishing again can overwrite manual edits. Keep long-lived copies outside `output/`. To retain the intermediate DOCX in the same run, use `typeast publish manuscript/main.md --keep-intermediate`.
- To check composed IDs and reference labels, run `typeast parse manuscript/main.md -o output/main.ast.json --json`. The new file holds standard Pandoc JSON. Diagnostics go to stdout. Read relative image targets from the entry directory. Absolute targets still point to the original files.
- Create new chapters as `.md` files under `manuscript/chapters/` and insert `[Results](chapters/results.md){.compose}` in `manuscript/main.md` as a separate paragraph with blank lines around it. Resolve images and attachments relative to their declaring chapter.
- Preserve the author's facts, citations, wording, and unrelated edits. Never fabricate content.
- Keep fields such as `title` at the top level. Put extension defaults under `params.<kind>.<name>`, override a single instance on its Div and use `provide` to share values with descendants.
- In `defaults.yml`, use `include` to share YAML from enabled packages. An explicit list replaces the earlier list. Check the final queues with `typeast inspect pipeline manuscript/main.md`.
- For merged cells, use a complete HTML `<table>`. See `typeast inspect parsers composable-markdown` for figures, tables, notes and relative paths.
- Use semantic classes. Preview table rules with `typeast inspect pipeline manuscript/main.md --explain Table --json`. Add `--final` to confirm a warning and read every item in `diagnostics` on failure. For built-in header behavior, run `typeast inspect renderer write::table-header`.
- Keep shared page settings and styles in `manuscript/defaults.yml` and build queues on the entry file. Prefer standard Markdown and style settings for routine formatting.
{% endif -%}
