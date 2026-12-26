{% if cookiecutter.language == 'zh-CN' -%}
# 原稿写作约定（`manuscript/`）

- `manuscript/` 顶层只保留 `AGENTS.md`、默认入口 `main.md`（更名时同步更新 `pyproject.toml` 中的 `entry`）与共享配置 `defaults.yml`，各章节与配套资源归类放在子目录中（如 `chapters/`，按需可扩展 `figures/`、`appendices/` 等）。
- 新增章节请在 `manuscript/chapters/` 下新建 `.md` 文件，并在 `manuscript/main.md` 对应位置加入独立成段的 `[结果](chapters/results.md){.compose}`，前后留空行。图片和附件路径相对于所在章节文件。
- 保留作者的事实、引用、语气与未提交修改；不要替作者虚构内容。
- 共享页面设置与样式放在 `manuscript/defaults.yml`，整篇文档的构建队列由入口文件控制；常规排版优先使用 Markdown 语法和样式配置。
{% else -%}
# Manuscript authoring guidelines (`manuscript/`)

- Keep the root of `manuscript/` clean with only `AGENTS.md`, the default entry `main.md` (update `entry` in `pyproject.toml` if you rename it), and shared `defaults.yml`; organize chapters and assets in subdirectories such as `chapters/` (and optionally `figures/`, `appendices/`, etc.).
- Create new chapters as `.md` files under `manuscript/chapters/` and insert `[Results](chapters/results.md){.compose}` in `manuscript/main.md` as a separate paragraph with blank lines around it. Resolve images and attachments relative to their declaring chapter.
- Preserve the author's facts, citations, wording, and unrelated edits; never fabricate content.
- Keep shared page settings and styles in `manuscript/defaults.yml` and build queues on the entry file. Prefer standard Markdown and style settings for routine formatting.
{% endif -%}
