# Python API Reference

Typeast exposes clean programmatic APIs for workspace automation, in-memory rendering, standalone engine reuse, extension authoring, and metadata conversion.

## Workspace API (`typeast.workspace`)

```python
from typeast.workspace import (
    check,
    init_workspace,
    inspect_extensions,
    inspect_pipeline,
    publish,
    render,
    render_bytes,
)

# Scaffold a new workspace programmatically
workspace_dir = init_workspace("book-club", output_dir=".", starter="renderer", lang="zh-CN")

# Preflight validation
check("manuscript/main.md", profile="draft")

# Pipeline plan without rendering
plan = inspect_pipeline("manuscript/main.md", profile="draft")

# Catalog / packaged help inspection
detail = inspect_extensions("renderers", name="markdown", lang="zh-CN")

# Render post-render DOCX bytes in memory (no files or build report written)
docx_bytes = render_bytes("manuscript/main.md", profile="draft")

# Full publication with synchronous progress callback
output_path = publish(
    "manuscript/main.md",
    profile="interactive",
    progress=lambda message: print(message),
)
```

### Key functions

- **`init_workspace(project_slug=None, *, output_dir=".", starter=None, lang=None, no_input=None, overwrite=False)`** — creates a new standalone workspace from the bundled Cookiecutter starter and returns its resolved `Path`.
- **`publish(source, *, config=None, profile=None, output=None, progress=None, ...)`** — runs the complete publication pipeline, writes the DOCX and `.build.json`, runs `post-publish` hooks, and returns the actual output `Path`.
- **`render(source, *, config=None, profile=None, output=None, progress=None)`** — runs through `post-render` and writes an intermediate DOCX to an unused path.
- **`render_bytes(source, *, config=None, profile=None, progress=None, historical=False)`** — returns post-render DOCX `bytes` in memory without writing files or reports. `historical=True` enables fallback to historical defaults for Git baseline comparison.
- **`check(source, *, config=None, profile=None)`** — runs workspace preflight through `post-parse` and workspace AST preparation.
- **`inspect_pipeline(source, *, config=None, profile=None, ...)`** — returns the structured pipeline plan dictionary.
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, lang="en")`** — queries registered extension metadata and packaged help.

## Standalone Engine API (`typeast` & `typeast.engine`)

```python
from pathlib import Path
from typeast import RenderEngine, render_docx

engine = RenderEngine(progress=print)
engine.load_extensions("extensions")

output = Path("example.docx")
output.write_bytes(
    render_docx("note.md", engine=engine, output_dir=output.parent)
)
```

- **`RenderEngine(progress=None)`** — pre-registers `RENDER_EXTENSIONS` (`markdown`, `composable-markdown`, `page-layout`, `blank-compact`, `svg-rasterize`).
- **`RenderPipeline(...)`** (`from typeast.engine.pipeline import RenderPipeline`) — minimal pipeline with zero pre-registered extensions.
- **`render_docx(source, *, engine=None, output_dir=None)`** — renders DOCX bytes and rebases local attachment links relative to `output_dir` (defaults to the entry directory).
- **`engine.trace`** — in-memory trace exposing `.parsers`, `.hooks`, `.renderers`, and `.layouts` after a render (including partial failure traces on exceptions).
- **`engine.active_style_sets`** — set of active style set names after resolution.
- **`engine.source_parameters(template, tree)`** — extracts `(source_path, parameters)` pairs for the entry and bindings in order without running hooks or renderers.

## Extension decorators & types (`typeast`)

Import extension building blocks directly from top-level `typeast`:

- **Decorators**: `parser`, `renderer`, `layout`, `pre_parse`, `post_parse`, `pre_render`, `post_render`, `pre_publish`, `post_publish`
- **Aliases & styles**: `template_alias`, `StyleSpec`, `StyleSet`, `LayoutTarget`
- **Contexts & results**: `Template`, `ParserContext`, `RendererContext`, `RendererResult`, `LayoutContext`, `PreParseContext`, `PostParseContext`, `PreRenderContext`, `PostRenderContext`, `PrePublishContext`, `PostPublishContext`, `PostPublishResult`
- **Helpers**: `edit_bindings`, `resource_path`, `image_target`
- **Composition helper** (`typeast.builtins`): `assemble(ctx, children)`
- **Word layout helper** (`typeast.workspace.word`): `AppliedWordLayout(data)`
- **DOCX XML diff helper** (`typeast.builtins.hooks.docx_diff`): `compare_docx(baseline_bytes, target_bytes, base_label="baseline", deletions="comments")`

## Metadata helpers (`typeast.engine.metadata`)

```python
from typeast.engine.metadata import (
    LegacyConfigurationError,
    from_meta,
    merge_metadata,
    metadata_bool,
    metadata_list,
    metadata_mapping,
    metadata_text,
    to_meta,
)
```

- `merge_metadata` merges nested YAML parameter mappings following Typeast's recursive dict / replace scalar-or-list rules.
- `to_meta` and `from_meta` convert between native Python values and Pandoc JSON metadata structures (note: numbers become text at the Pandoc JSON boundary of `RenderEngine.render()` and `expand()`).
- `metadata_mapping`, `metadata_list`, `metadata_bool`, and `metadata_text` validate expected types and report the supplied field name on error.
- `LegacyConfigurationError` allows plugins to flag removed fields gracefully during automatic historical Git review baselines.

## Progress callbacks & logging

Both `publish(..., progress=callback)` and `RenderEngine(progress=callback)` accept a synchronous `callback(message: str)`. Every extension context provides a standard-library `logging.Logger` via `ctx.log` (e.g. `ctx.log.info("Processed %d items", count)`) that forwards formatted messages through the progress callback without modifying Python's root logger.
