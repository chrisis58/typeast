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

# Run once in an empty project directory
workspace_dir = init_workspace(".")
source = workspace_dir / "manuscript/main.md"
config = workspace_dir / "pyproject.toml"

# Preflight validation
check(source)

# Pipeline plan without rendering
plan = inspect_pipeline(source)

# Catalog / packaged help inspection
detail = inspect_extensions("renderers", name="markdown", lang="zh-CN", config=config)

# Render post-render DOCX bytes in memory (no files or build report written)
docx_bytes = render_bytes(source)

# Full publication with synchronous progress callback
output_path = publish(
    source,
    progress=lambda message: print(message),
)
```

### Key functions

`init_workspace(".")` creates a workspace in the current directory or in `output_dir` and returns its path. Document operations require a `source` such as `workspace_dir / "manuscript/main.md"`. Use `config` to select a TOML file. `inspect_extensions` queries the registry without a template.

- **`init_workspace(project_slug=None, *, output_dir=".", starter=None, lang=None, no_input=None, overwrite=False)`** — initializes a workspace from the bundled Cookiecutter starter and returns its resolved `Path`. With `"."` it appends `[tool.typeast]` to an existing `pyproject.toml`, preserving prior settings. An existing Typeast table raises an error even with `overwrite=True`. Choose `"manuscript"` (default), `"plugin"` or `"combined"` for `starter`. A standalone plugin has no manuscript. Use `inspect_extensions` to check registration.
- **`publish(source, *, config=None, profile=None, overrides=None, output=None, progress=None, ...)`** — runs the complete publication pipeline, writes the DOCX and `.build.json`, runs `post-publish` hooks, and returns the actual output `Path`.
- **`render(source, *, config=None, profile=None, overrides=None, output=None, progress=None)`** — runs through `post-render` and writes an intermediate DOCX to an unused path.
- **`render_bytes(source, *, config=None, profile=None, overrides=None, progress=None, historical=False)`** — returns post-render DOCX `bytes` in memory without writing files or reports. `historical=True` enables fallback to historical defaults for Git baseline comparison.
- **`check(source, *, config=None, profile=None, overrides=None)`** — runs through `post-parse`, validates bindings and returns the entry path.
- **`inspect_pipeline(source, *, config=None, profile=None, overrides=None, ...)`** — returns the structured pipeline plan dictionary.
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, lang="en")`** — queries registered extension metadata and packaged help.

### Expand an entry with workspace settings {#workspace-expansion}

Run this example at the workspace root with a `draft` profile and an unused `manuscript/expanded.md` path. The directory passed to `expanded_markdown` determines the base for relative resource paths.

```python
from pathlib import Path

from typeast import expanded_markdown
from typeast.workspace import WorkspaceEngine, inspect_pipeline

source = Path("manuscript/main.md").resolve()
target = source.with_name("expanded.md")
engine = WorkspaceEngine(Path.cwd(), source)
options = {"build": {"read-only": False}, "title": "Review copy"}
data = expanded_markdown(source, target.parent, engine=engine, profile="draft", overrides=options)
with target.open("xb") as stream:
    stream.write(data)

assert engine.effective_profile == "draft"
plan = inspect_pipeline(source, profile="draft", overrides=options)
assert plan["profile"] == "draft"
assert plan["output_read_only"] is False
```

Pass nested dictionaries to `overrides`. The API uses the same [precedence](../guide/workspace-and-config#entry-overrides) as `--set`. `profile=` takes priority over `build.profile`. `engine.build_profile` supplies the engine's requested name when `profile=` is omitted. `engine.effective_profile` reports the current selection or `None`.

`RenderEngine.expand()`, `RenderEngine.render()`, `render_docx()` and `expanded_markdown()` also accept `profile=` and `overrides=`. Options apply to one call. Expansion stops after the parser. The [exported Markdown](../extending/architecture#parser-output) is ordinary source and stores no profile selection.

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

- **`RenderEngine(progress=None)`** — pre-registers `RENDER_EXTENSIONS` (`markdown`, `page-layout`, `blank-compact`, `svg-rasterize`).
- **`RenderPipeline(...)`** (`from typeast.engine.pipeline import RenderPipeline`) — minimal pipeline with zero pre-registered extensions.
- **`render_docx(source, *, engine=None, output_dir=None)`** — renders DOCX bytes and rebases local attachment links relative to `output_dir` (defaults to the entry directory).
- **`engine.trace`** — in-memory trace exposing `.parsers`, `.hooks`, `.renderers`, and `.layouts` after a render (including partial failure traces on exceptions).
- **`engine.active_style_sets`** — set of active style set names after resolution.
- **`engine.source_parameters(template, tree)`** — extracts `(source_path, parameters)` pairs for the entry and bindings in order without running hooks or renderers.

## Extension decorators & types (`typeast`)

Import extension building blocks directly from top-level `typeast`:

- **Decorators**: `parser`, `renderer`, `layout`, `pre_parse`, `post_parse`, `pre_render`, `post_render`, `pre_publish`, `post_publish`
- **Aliases & styles**: `template_alias`, `StyleSpec`, `StyleSet`, `LayoutTarget`
- **Contexts, results & events**: `Template`, `ParserContext`, `RendererContext`, `RendererResult`, `LayoutContext`, `PreParseContext`, `PostParseContext`, `PreRenderContext`, `PostRenderContext`, `PrePublishContext`, `PostPublishContext`, `PostPublishResult`, `ProgressEvent`
- **Helpers**: `edit_bindings`, `expanded_markdown`, `plain`, `resource_path`, `image_target`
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

`publish`, `render`, `render_bytes` and `RenderEngine` accept a synchronous `progress` callback. A function such as `messages.append` receives only strings. Each extension can use `ctx.log`, a standard `logging.Logger` that forwards formatted messages without changing the root logger.

To collect structured events as well, implement `on_progress_event` on the callable. This works independently of the CLI display.

```python
import sys

from typeast import ProgressEvent
from typeast.workspace import publish


class BuildLog:
    def __call__(self, message: str):
        print(message, file=sys.stderr)

    def on_progress_event(self, event: ProgressEvent):
        if event.kind == "hook" and event.status == "completed":
            print(event.queue, event.name, event.elapsed, file=sys.stderr)


publish("manuscript/main.md", progress=BuildLog())
```

Each `ProgressEvent` has a `kind` and `name`. A workspace build emits `stage` transitions, a `profile` event for a named selection, `template` loads, `hook` calls, `work` counts, `warning` messages and `output` paths as applicable. Hook events include `queue` and `status` (`running`, `completed` or `failed`). The final event for each hook includes `elapsed` in seconds.

In a `post-parse` or `pre-render` hook, call `ctx.advance("Figures", current, total, path=path)` to report a known amount of work. Use the number of completed items for `current`, starting at zero and ending at `total`. The optional `path` identifies the item being processed.
