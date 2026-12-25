# Rendering Pipeline & Architecture

Typeast processes a manuscript through five built-in stages and six configurable hook queues. Understanding this flow helps you choose the right extension point and predict what `check`, `render`, and `publish` execute.

## Five-stage pipeline

**Solid borders** mark the five built-in stages of publication. **Dashed borders** mark hook queues. Each queue runs only the steps selected in the entry's effective `build` settings.

![Typeast stages, hook queues and the stopping points for check, render and publish](/images/pipeline.svg)

| Stage | Processing | Command boundary |
| --- | --- | --- |
| **INIT** | Read `workspace.yml`, locate the entry, and check Pandoc. Register built-ins, then invoke each plugin's `install(engine)` to register parsers, renderers, aliases, layouts, styles, and hooks. | Validates references after registration |
| **LOAD** | Merge workspace `defaults`, YAML `include`s, entry front matter, and the selected `--profile`. Resolve template aliases, output settings, and effective queues. | `parser: composable-markdown` selects the composition parser and `markdown` renderer |
| **PARSE** | Pass the entry `Template` through `pre-parse`, invoke the selected `@parser` (which may recursively parse children), and run `post-parse` hooks on the assembled Pandoc AST. | `typeast check` and `typeast inspect pipeline` stop after workspace AST preparation |
| **RENDER** | Run `pre-render` hooks (e.g. `svg-rasterize`). Resolve active style sets. Dispatch `@renderer` callbacks bottom-up (children before parents), then run `ctx.defer()` callbacks. Track section boundaries, invoke Pandoc (Citeproc, resource embedding, DOCX packaging), apply styles & physical sections, run `@layout` callbacks, and finish with `post-render`. | `typeast render` writes the intermediate DOCX |
| **PUBLISH** | Pass intermediate DOCX bytes through `pre-publish` (e.g. `git-review`, `word-update`, custom Word pagination). Write the DOCX and `.build.json` under the workspace output lock, then execute `post-publish` hooks with actual output paths. | `typeast publish` completes full publication; intermediate bytes stay in memory unless `--keep-intermediate` is set |

## Choose an extension point

| Goal | Interface | Where to enable it |
| --- | --- | --- |
| Parse custom input or select child files dynamically | `@parser` | Template `parser` (or `template_alias`) |
| Convert a template body or Div into Pandoc blocks | `@renderer` | Template or Div `renderer` |
| Define reusable Word paragraph, character, or table styles | `StyleSpec` & `StyleSet` | Renderer/layout `styles` or global `engine.register(...)` |
| Customize Word headers, footers, or section properties | `@layout` | Template or enclosing Div `layout` |
| Inspect or transform source, AST, DOCX bytes, or Word sessions | Stage hook decorators (`@pre_parse` … `@post_publish`) | Entry `build` queues |
| Verify an existing DOCX independently | Workspace `validator` | `workspace.yml` and `typeast verify` |

## Expanded Markdown & replay

You can expand any single-file or multi-file manuscript into a single self-contained Markdown file using the low-level CLI:

```sh
python -m typeast.engine entry.md -o expanded.md
```

An expanded file:

- Converts every assembled part into an explicit `::: {renderer="..."}` Div with a leading `{.yaml .typeast-params}` block containing effective parameters, `typeast.context.source`, and preserved `provide` scopes.
- Retains layout bindings, `docx` settings, and `part-style-defaults` markers so replay activates only the retained renderers' and layouts' style sets.
- Marks itself with `typeast.expanded` and records the profile used during expansion.

### Replay semantics

When you later render or publish an expanded Markdown file:

- Omit `--profile` or pass the exact same profile recorded in `typeast.expanded`.
- Replay uses the `markdown` parser, skips already-consumed source and AST queues, and ignores `parser`, `renderer`, `provide`, `pre-parse`, `post-parse`, and `pre-render` from workspace defaults.
- Declaring explicit nonempty source or AST queues on an expanded file raises `replay_queue_conflict`.
- Publication queues (`post-render`, `pre-publish`, `post-publish`) still follow effective entry settings.
- Regenerate the expanded file from the original entry whenever you change source steps or profiles.

## Package architecture

- **`typeast.engine`**: Standalone core (`RenderPipeline`, `RenderEngine`, `render_docx`, AST/DOCX writers, metadata helpers). Has zero workspace dependencies.
- **`typeast.workspace`**: Configuration loading, plugin factory execution, output locking, build reporting, Git diff support, Windows Word COM session management, and CLI.
- **`typeast.builtins`**: Built-in parsers, renderers, layouts, and hooks, registered via the exact same public `engine.register(...)` API available to third-party plugins.
