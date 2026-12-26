# Rendering Pipeline & Architecture

Typeast parses **Markdown** into a **Pandoc abstract syntax tree (AST)**, then renders the tree as a **DOCX**. Follow the blue heading, green paragraph, and purple list across the top row to see how each changes.

## Five-stage pipeline

![A parser converts Markdown into a Pandoc AST. Renderers, styles, and layouts turn the AST into a DOCX. Hooks can process the source, AST, DOCX, or published files.](/images/pipeline.svg)

Unboxed symbols represent data. **Solid borders** mark the pipeline stages, and green text names the extension APIs. The four **dashed boxes** group [six hook queues](./lifecycle-and-hooks#lifecycle-hook-stages) by the data they process. Each queue runs only the steps selected in the entry's effective `build` settings.

- **AST hooks** share the assembled tree. `check` and `inspect pipeline` stop after `post-parse` and workspace AST preparation, before `pre-render`.
- **DOCX hooks** work on the rendered document. `render` writes the draft after `post-render`. Only `publish` continues to `pre-publish`.

| Stage | Processing | Command boundary |
| --- | --- | --- |
| **INIT** | Read `[tool.typeast]`, locate the entry, and check Pandoc. Register built-ins, then invoke each plugin's `install(engine)` to register parsers, renderers, aliases, layouts, styles, and hooks. | Validates references after registration |
| **LOAD** | Merge workspace `defaults`, YAML `include`s, entry front matter, and the selected `--profile`. Resolve template aliases, output settings, and effective queues. | Both single files and compositions default to the `markdown` parser and renderer |
| **PARSE** | Pass the entry `Template` through `pre-parse`, invoke the selected `@parser` (which can parse child templates with `ctx.parse(child)`), and run `post-parse` hooks on the assembled Pandoc AST. | `typeast check` and `typeast inspect pipeline` stop after workspace AST preparation |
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
| Verify an existing DOCX independently | Workspace `validator` | `[tool.typeast]` and `typeast verify` |

## A custom renderer with a built-in layout {#reading-card}

![Markdown to Pandoc AST to DOCX. The renderer adds a label and the layout adds a header. Hooks can run before and after parsing and rendering.](/images/markdown-to-docx.svg)

The orange dots mark four optional [hook points](./lifecycle-and-hooks#lifecycle-hook-stages) before and after parsing and rendering. This example runs without hooks. To check that the book title is bold, you could add a hook after parsing.

Build a reading card from one Markdown file. The `renderer` starter provides a local plugin that adds a label above the book title. Typeast registers this renderer, the built-in parser, and the built-in layout through the same `engine.register(...)` method.

Start in a new directory called `book-club`. Its name determines the plugin package name used below.

```sh
mkdir book-club
cd book-club
uvx typeast init . --starter renderer
```

With Conda, venv or Poetry, choose your environment in [Quick Start](../guide/getting-started), add `--starter renderer` to `init .`, then [install the local plugin](../guide/getting-started#local-plugins). Replace `uv run` below with `poetry run` for Poetry or omit it in an active Conda or venv environment.

Create `manuscript/chapters/card.md`. The diagram shows only the Markdown body. The parser defaults to `markdown`. In the YAML front matter, select the plugin’s `reading-note` renderer and `page-layout` for the running header.

```md
---
renderer: reading-note
label: This week
layout: page-layout
header:
  text: Book club
---

**Dune**
```

Inspect the pipeline, then publish the card.

```sh
uv run typeast inspect pipeline manuscript/chapters/card.md
uv run typeast publish manuscript/chapters/card.md
```

Open `output/chapters/card.docx`. The header reads “Book club” and the label “This week” appears above **Dune**.

### How the card takes shape

The built-in parser declared with `@parser("markdown", ...)` uses Pandoc to parse the body. The `Para` block contains a `Strong` node for the book title. In the expanded AST, `meta` carries the selected `renderer` and `layout` along with `label` and `header`.

Read the two rows in the rendering box from top to bottom.

1. The workspace plugin declares `render_note` with `@renderer("reading-note", ...)`. It reads `ctx.params["label"]` and inserts a paragraph styled as `Reading Note Label` before the original blocks in `ctx.blocks`.
2. Once Pandoc creates the DOCX, the built-in function decorated with `@layout("page-layout", ...)` writes `header.text` to the Word section’s header.

To see what each extension controls, change only `renderer: reading-note` to `renderer: markdown` and publish again. The label disappears, while the title stays bold and the header remains. Restore `reading-note` and remove `layout` and `header` to keep the label without the header.

To customize the label, edit `render_note` in `src/typeast_book_club_plugin/renderers.py`. The plugin registers it with `engine.register(render_note)` in the adjacent `__init__.py`.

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
