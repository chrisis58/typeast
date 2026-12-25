# Typeast rendering engine

**English** · [简体中文](README.zh-CN.md) · [Full Documentation Site](https://chrisis58.github.io/typeast/)

Typeast uses Python 3.10+ and Pandoc to parse Markdown, expand templates, process citations, and write editable Word (`.docx`) documents via `python-docx>=1.1`.

- [`RenderPipeline`](engine/pipeline.py) registers only the extensions you pass explicitly.
- [`RenderEngine`](engine/__init__.py) pre-registers `RENDER_EXTENSIONS` (`markdown`, `composable-markdown`, `page-layout`, `blank-compact`, `svg-rasterize`) for standalone use.
- [`typeast.workspace`](workspace/__init__.py) adds `WORKSPACE_EXTENSIONS` (`git-review`, `word-update`, `close-output`, `export-pdf`, `open-output`), `workspace.yml` loading, plugins, output locking, build reports, and CLI commands.

Import extension decorators and context types directly from `typeast`. For full topic guides and complete configuration tables, see the [Documentation Site](https://chrisis58.github.io/typeast/) (sources in [`docs/`](../../docs/)).

## Rendering pipeline

**Solid borders** mark the five built-in stages of publication. **Dashed borders** mark hook queues. Each queue runs only the steps selected in the entry's effective `build` settings.

![Typeast stages, hook queues and the stopping points for check, render and publish](docs/pipeline.svg)

| Stage | Processing | Command boundary |
| --- | --- | --- |
| **INIT** | Read `workspace.yml`, locate entry, verify Pandoc, register built-ins, and invoke plugin `install(engine)` methods. | Validates references after registration |
| **LOAD** | Merge workspace `defaults`, YAML `include`s, entry front matter, and `--profile`. Resolve aliases, output path, and effective queues. | `parser: composable-markdown` selects composition + `markdown` renderer |
| **PARSE** | Run `pre-parse`, invoke the selected `@parser` (with recursive child assembly), and run `post-parse` on the assembled Pandoc AST. | `check` and `inspect pipeline` stop after workspace AST preparation |
| **RENDER** | Run `pre-render`, resolve active `StyleSet`s, render bottom-up (`@renderer`), run `ctx.defer()`, invoke Pandoc to package DOCX, apply styles & physical sections, run `@layout`, and finish with `post-render`. | `render` writes the intermediate DOCX |
| **PUBLISH** | Run `pre-publish` (Git diff, Word field/layout automation), write DOCX + `.build.json` under the output lock, and run `post-publish` with actual paths. | `publish` completes full publication |

See [Architecture](../../docs/extending/architecture.md) for details on cross-file references, anchor deduplication, and package layering.

## Expanded Markdown

`python -m typeast.engine entry.md -o expanded.md` writes a self-contained Markdown file where every assembled part is an explicit `::: {renderer="..."}` Div carrying a leading `{.yaml .typeast-params}` block, `typeast.context.source`, preserved `provide` scopes, and layout bindings.

Replay skips already-consumed source and AST queues (`pre-parse`, `post-parse`, `pre-render`) and reads `typeast.expanded` to verify the profile. See [Expanded Markdown & Replay](../../docs/extending/architecture.md#expanded-markdown-replay) and [Markdown content](docs/markdown.md).

## Resource references

Use `::` to separate a resource from a member across configuration and extensions:

- YAML selective subtree import: `include: identity.yml::profile.codes`
- Plugin factory: `factory: example.plugin::Plugin`
- Standalone validator: `validator: example.word::verify`
- Packaged extension help: `docs="example::docs/note.md"`

See [Workspace & Configuration](../../docs/guide/workspace-and-config.md) for precedence, YAML `include`, and `provide`/`ctx.inject`.

## Build settings

Only the **entry's** effective `build` mapping controls hook queues (`pre-parse`, `post-parse`, `pre-render`, `post-render`, `pre-publish`, `pre-publish-append`, `post-publish`), `output-subdir`, `output-filename`, and `read-only`. Define named overrides under `profiles` and select them with `--profile NAME`.

- Full configuration guide: [Workspace & Configuration](../../docs/guide/workspace-and-config.md)
- Complete DOCX & style property tables: [DOCX Configuration & Styles](../../docs/reference/docx-options.md)

### Post-publication actions

Declare `@post_publish("name", requires_word=False)` and enable it via `build.post-publish` (built-ins: [`export-pdf`](docs/export-pdf.md), [`open-output`](docs/output.md)). Callbacks receive `PostPublishContext` with actual `ctx.docx` and `ctx.build_report` paths and may return `PostPublishResult(message, outputs=())` or `None`.

### Standalone verification

Configure `validator: module::callable` in `workspace.yml` and run `typeast verify path/to/file.docx`. The callback receives `(source, output, report, pdf)` for `*-word.docx`, `*-word-check.json`, and `*-word.pdf`.

## Extension metadata and packaged help

All extension decorators accept optional `summary` (single-line catalog text) and `docs` (`importable_package::relative/path.md`) loaded on demand via `importlib.resources`. Place Simplified Chinese translations beside the English file using `.zh-CN.md` (e.g. `callout.zh-CN.md`) and include them in `[tool.setuptools.package-data]`.

Built-in packaged help topics live in [`docs/`](docs/):

- [markdown.md](docs/markdown.md) · [compose.md](docs/compose.md) · [layout.md](docs/layout.md)
- [blank-compact.md](docs/blank-compact.md) · [svg-rasterize.md](docs/svg-rasterize.md) · [git-review.md](docs/git-review.md)
- [word-update.md](docs/word-update.md) · [export-pdf.md](docs/export-pdf.md) · [output.md](docs/output.md)

## Register lifecycle hooks

Register parsers (`@parser`), template aliases (`template_alias`), renderers (`@renderer`), layouts (`@layout`), `StyleSet`s, and all six hook stages (`@pre_parse`, `@post_parse`, `@pre_render`, `@post_render`, `@pre_publish`, `@post_publish`) atomically with `engine.register(*handlers)`.

- Use `with edit_bindings(ctx) as bindings:` inside `post-parse` / `pre-render` to inspect or update top-level bindings.
- Share values downward with `provide` / `ctx.inject(key, default=...)`; keep per-render mutable state in `ctx.state`; export section data from renderers to layouts via `ctx.section.export(...)` → `ctx.exports`.
- Log via `ctx.log` (`logging.Logger`) and write JSON-serializable statistics to `ctx.report`.

See [Lifecycle Hooks, Styles & Packaging](../../docs/extending/lifecycle-and-hooks.md) and the [Extension Guide](../../EXTENDING.md).

## Register postprocessors

- `@post_render(name)` receives `PostRenderContext(data, log, report)` and returns DOCX `bytes` (runs for both `render` and `publish`).
- `@pre_publish(name, requires_word=False, layout=False, read_only=False)` receives `PrePublishContext` (including `ctx.entry_metadata`, `ctx.destination`, `ctx.writers`, and `ctx.document` for ordinary Word hooks).
- Set `requires_word=True, layout=True` to return an iterative Word pagination callback accepting `(saved_bytes, document)` and returning `None`, `AppliedWordLayout(data)`, or replacement `bytes`.

See [Postprocessing & Word Automation](../../docs/extending/word-and-postprocess.md) and [Python API Reference](../../docs/reference/python-api.md).
