# Extending Typeast

**English** · [简体中文](EXTENDING.zh-CN.md) · [Documentation Site](https://chrisis58.github.io/typeast/extending/plugin-tutorial)

Build a plugin for Typeast 0.2 that turns Markdown notes into Word paragraphs with bold blue titles. Before publishing, the plugin checks for at least two notes in the body. You only need Python and the Pandoc distribution installed with Typeast. The example runs without Word.

Start with the [minimal plugin](#minimal-plugin), then try [composition and running headers](#composition-and-running-headers). For reference, see [Lifecycle and return values](#lifecycle-and-return-values) and [Troubleshooting](#troubleshooting).

## Choose an extension point

| Goal | Interface | Where to enable it |
| --- | --- | --- |
| Parse input or select child files | `@parser` | Template `parser` |
| Convert the body or a Div into Pandoc blocks | `@renderer` | Template or Div `renderer` |
| Define Word paragraph, character or table styles | `StyleSpec` and `StyleSet` | Renderer or layout `styles` |
| Customize headers, footers or other section properties | `@layout` | Template or enclosing Div `layout` |
| Check or transform the whole document | Stage-specific hook decorator | Entry `build` queues |
| Validate an existing DOCX independently | Workspace `validator` | `workspace.yml` and `typeast verify`. See [Standalone verification](src/typeast/README.md#standalone-verification) |

Decorators declare handlers. `engine.register(...)` adds them to the current engine. Template bindings select the handlers for each part. To run a registered hook, include it in a `build` queue.

## Minimal plugin

To start with working files, run `typeast init book-club --starter renderer` (see [Start a new workspace](README.md#start-a-new-workspace)). The following tutorial builds a separate plugin from scratch.

Follow the [quick start](README.md#quick-start) to install Typeast. Keep the virtual environment active and create an empty `note-demo` directory outside the repository. All paths and commands below start in that directory. Save files as UTF-8.

```text
note-demo/
├── pyproject.toml
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       └── handlers.py
├── workspace.yml
└── manuscript/
    ├── main.md
    └── chapters/
        └── checklist.md
```

### 1. Declare the package

Save the following as `pyproject.toml`. Pip uses the distribution name `typeast-demo-notes`. Python and the workspace import `demo_notes`.

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "typeast-demo-notes"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["typeast>=0.2.0a0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]
```

### 2. Render notes in Word

Save this as `src/demo_notes/handlers.py`. The renderer inserts a title and preserves emphasis, links and other blocks in the body.

```python
from typeast import StyleSet, StyleSpec, renderer

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer("guide-note", styles=(NOTE_STYLES,), summary="Add a title to each note.")
def render_note(ctx):
    label = ctx.params.get("label", ctx.inject("guide.label", default="Note"))
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: guide-note requires a nonempty text label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [TITLE.wrap([title]), *ctx.blocks]
```

Pandoc represents a document as an abstract syntax tree (AST). `ctx.blocks` holds the current node's blocks. `Para` represents a paragraph and `Str` a string. Inner renderers run first and pass their results to the outer renderer. `TITLE.wrap([title])` wraps just the title in a Div that names the Word style. `styles=(NOTE_STYLES,)` activates the set when this renderer is used. To activate it globally, pass `NOTE_STYLES` directly to `engine.register`.

This code looks for a local `label`, then a shared `guide.label` and finally defaults to “Note”. `ctx.inject` requires an explicit `default`. `ctx.params` holds local parameters. Use `provide` to share values across a subtree or templates.

### 3. Register the renderer and publication check

Save this as `src/demo_notes/__init__.py`. The workspace calls `Plugin(root, options)` with the configuration directory and the options from the next step. Registering the bound method `self.check_notes` lets it read the plugin instance's settings.

```python
from io import BytesIO

from docx import Document
from typeast import pre_publish

from .handlers import TITLE, render_note


class Plugin:
    def __init__(self, root, options):
        minimum = options.get("minimum", 1)
        if type(minimum) is not int or minimum < 0:
            raise ValueError("minimum must be a nonnegative integer")
        self.minimum = minimum

    def install(self, engine):
        engine.register(render_note, self.check_notes)

    @pre_publish("guide-check", read_only=True, summary="Count note titles in the document body.")
    def check_notes(self, ctx):
        doc = Document(BytesIO(ctx.data))
        count = sum(p.style.name == TITLE.key for p in doc.paragraphs)
        ctx.report.update(count=count, minimum=self.minimum)
        if count < self.minimum:
            raise ValueError(f"Found {count} notes, expected at least {self.minimum}")
        return ctx.data
```

The check counts top-level body paragraphs by style display name. It assumes the default name and skips table cells, headers and footers. Adjust the match or traversal if you rename styles or put notes in tables. To count source bindings, inspect the AST after parsing.

A `read_only=True` hook must return identical bytes. Return `ctx.data` directly because saving a DOCX again may change its bytes. `build.read-only` controls the final file's read-only flag separately.

### 4. Configure the workspace

Save this as `workspace.yml`. In `demo_notes::Plugin` the left side names an importable module and the right side names a callable. The configuration travels with the workspace. The active Python environment supplies the module. Loading plugins executes Python code, so use trusted plugins only.

```yaml
source-root: manuscript
output-dir: output
plugins:
  - factory: demo_notes::Plugin
    options:
      minimum: 2
```

Save this as `manuscript/chapters/checklist.md`. The first note uses the shared label and the second overrides it locally. The `draft` profile clears the pre-publication queue and selects a separate output directory.

```markdown
---
provide:
  guide:
    label: Reading tip
build:
  pre-publish: [guide-check]
profiles:
  draft:
    build:
      pre-publish: []
      output-subdir: preview
---

# Publication checklist

::: {renderer="guide-note"}
Check the **title** and table of contents first.
:::

::: {renderer="guide-note" label="Before delivery"}
Check that attachment links open.
:::
```

### 5. Install and verify

Run these commands from `note-demo`. With an editable installation, rerun commands after editing Python files. Reinstall when changing the package structure or dependencies.

```powershell
python -m pip install -e .
typeast inspect renderers guide-note
typeast inspect styles guide.notes
typeast inspect hooks guide-check
typeast inspect pipeline manuscript/chapters/checklist.md --json
typeast check manuscript/chapters/checklist.md
typeast publish manuscript/chapters/checklist.md
```

Look for `guide-check` in `queues.pre-publish` in the pipeline output. `check` verifies bindings and queues before either `render_note` or `check_notes` runs. Once published, `output/chapters/checklist.docx` should contain the bold blue titles “Reading tip” and “Before delivery”. In `output/chapters/checklist.build.json`, find `guide-check` under `hooks.pre-publish`. Its `report` should include `count: 2` and `minimum: 2`.

Run `typeast publish manuscript/chapters/checklist.md --profile draft` to create `output/preview/chapters/checklist.docx`. Compare the reports to confirm that the draft skipped `guide-check`.

Save this as `verify_demo.py` and run `python verify_demo.py` to check success and failure in temporary directories while preserving the published document.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from typeast.workspace import publish

with TemporaryDirectory() as folder:
    root = Path(folder)
    entry = Path("manuscript/chapters/checklist.md")
    output = publish(entry, output=root / "report.docx")
    doc = Document(output)
    titles = [p.text for p in doc.paragraphs if p.style.name == "Guide Note Title"]
    assert titles == ["Reading tip", "Before delivery"]
    report = json.loads(output.with_suffix(".build.json").read_bytes())
    step = report["hooks"]["pre-publish"][0]["guide-check"]
    assert step["report"] == {"count": 2, "minimum": 2}

    (root / "workspace.yml").write_text(
        "source-root: .\nplugins: [{factory: 'demo_notes::Plugin'}]\n",
        encoding="utf-8",
    )
    empty = root / "empty.md"
    empty.write_text(
        "---\nbuild: {pre-publish: [guide-check]}\n---\nNo notes here.\n",
        encoding="utf-8",
    )
    previous = output.read_bytes()
    try:
        publish(empty, output=output)
    except ValueError as exc:
        assert "expected at least 1" in str(exc), exc
    else:
        raise AssertionError("Publishing without notes should fail")
    assert output.read_bytes() == previous
```

To test the renderer alone, create only `handlers.py` and `manuscript/chapters/checklist.md` from steps 2 and 4. Run the following command with Typeast installed. The low-level exporter loads decorated declarations from the file directly, bypassing workspace plugins and publication queues. Choose a new output path.

```powershell
python -m typeast.engine manuscript/chapters/checklist.md --extension src/demo_notes/handlers.py -o trial.docx
```

## Composition and running headers

Combine an introduction and a publication checklist into a digest with a short title in its header. For a hand-written list of links, use the [built-in composition parser](src/typeast/docs/compose.md). Here the plugin fixes the order and passes data between three extensions.

1. The parser selects files and calls `assemble`.
2. The renderer creates a logical section and exports the short title.
3. After DOCX generation, the layout reads that title and writes the corresponding Word section header.

Append this to `src/demo_notes/handlers.py`. `assemble` resolves paths relative to the entry template. This parser uses a fixed file list and ignores the entry body.

```python
from typeast import LayoutTarget, layout, parser
from typeast.builtins import assemble


@parser("guide-digest", summary="Assemble the introduction and checklist in order.")
def parse_digest(ctx):
    return assemble(ctx, ["chapters/intro.md", "chapters/checklist.md"])


@renderer("guide-intro", summary="Display the introduction as a block quote.")
def render_intro(ctx):
    return [{"t": "BlockQuote", "c": ctx.blocks}]


@renderer("guide-page", section=True, page_break="none")
def render_page(ctx):
    title = ctx.params.get("short-title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{ctx.path}: guide-page requires a valid short-title")
    ctx.section.export("guide-title", title.strip())
    return ctx.blocks


@layout("guide-header", writes=LayoutTarget.HEADER_CONTENT)
def apply_header(ctx):
    header = ctx.section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].text = ctx.exports["guide-title"]
```

Replace only the `install` method in `src/demo_notes/__init__.py`. Register the four new functions alongside the two original handlers.

```python
    def install(self, engine):
        from .handlers import apply_header, parse_digest, render_intro, render_page
        engine.register(
            render_note, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

Create `manuscript/chapters/intro.md`. Its renderer formats the introduction as a quotation.

```markdown
---
renderer: guide-intro
---

This issue covers checks to run before publication.
```

**Each export key can be written only once per section.** The built-in `markdown` renderer exports `header-title`, falling back to the filename if there is no heading. Here both templates share the section created by `guide-page`. Only `checklist.md` uses the built-in renderer. Omitting the introduction's `renderer` would cause both templates to export `header-title`, even though the header only reads `guide-title`. Give parts separate logical sections if each needs its own header.

Create `manuscript/main.md`.

```markdown
---
parser: guide-digest
renderer: guide-page
short-title: Editorial digest
layout: guide-header
build:
  pre-publish: [guide-check]
---
```

```powershell
typeast inspect parsers guide-digest
typeast inspect layouts guide-header
typeast inspect pipeline manuscript/main.md --json
typeast publish manuscript/main.md
```

In `output/main.docx` the introduction should precede “Publication checklist” and the header should read “Editorial digest”. In `output/main.build.json` check `guide-page` exports in the `renderers` tree and `guide-header` in `layouts`. Only the entry queues run. Enable `guide-check` in `main.md` or its inherited workspace defaults, even if `checklist.md` selects it.

### Where to store data

| Data | Interface | Scope |
| --- | --- | --- |
| Current note title | `ctx.params["label"]` | One template or Div binding |
| Default label for a group of notes | `provide` and `ctx.inject("guide.label", default=...)` | Current binding and descendants, isolated from siblings |
| Shared counters or reference tables | `ctx.state` | Current render. Prefix keys with the plugin name |
| References to validate once all parts exist | `ctx.defer(callback)` | Zero-argument function called at the end of rendering |
| Short title for a header | Renderer `ctx.section.export` and layout `ctx.exports` | One write per key in the logical section |
| Counts and timing notes | `ctx.report` and `ctx.log` | Per-call report and progress messages |

`section=True` gives `render_page` a writable logical section. `page_break="none"` disables implicit page breaks. Ordinary containers may have `ctx.section is None`. For layouts, `ctx.section` is a python-docx Word section and `ctx.exports` is a read-only snapshot. Overlapping layout write targets on the same section cause `layout_conflict`. See [Sections and layouts](src/typeast/docs/layout.md).

## Lifecycle and return values

Each hook receives a context object. Decorators use underscores and YAML queues use hyphens. The table follows a typical workspace build.

| Stage | Input and result | Commands |
| --- | --- | --- |
| `@pre_parse` → `build.pre-parse` | Read `ctx.template` and return the same or a new `Template`. A composition entry receives the list source | `check`, `render`, `publish` |
| `@parser` | Convert `ctx.template` to a complete Pandoc JSON document with `pandoc-api-version`, `meta` and `blocks` | All three |
| `@post_parse` → `build.post-parse` | Check or edit the assembled `ctx.ast` in place | All three |
| `@pre_render` → `build.pre-render` | Prepare the AST or resources in place before renderer dispatch | `render`, `publish` |
| `@renderer` | Return a list of Pandoc blocks from `ctx.blocks` | `render`, `publish` |
| `@layout` | Edit `ctx.section` in place for each covered physical section | `render`, `publish` |
| `@post_render` → `build.post-render` | Transform `ctx.data` and return DOCX bytes | `render`, `publish` |
| `@pre_publish` → `build.pre-publish` | Byte handlers return DOCX bytes and can inspect `ctx.entry_metadata`, `ctx.profile` and `ctx.destination` | `publish` |
| `@post_publish` → `build.post-publish` | Read actual paths `ctx.docx` and `ctx.build_report`. Return `None` or `PostPublishResult` | `publish` |

Each queue runs in YAML order, including repeated steps. Both `inspect pipeline` and `check` run through post-parse preflight. Schedule expensive work or external side effects during publication. Keep imports, plugin constructors and preflight safe to run during inspection.

- **Editing the AST.** `ctx.ast["blocks"]` includes bindings and parameter blocks. For top-level bindings, import `edit_bindings` from `typeast` and use `with edit_bindings(ctx) as bindings:` to iterate over `(renderer, params, blocks)`. Edit each field through one interface per step. See [Lifecycle hooks](src/typeast/README.md#register-lifecycle-hooks).
- **Using desktop Word.** A regular `@pre_publish(..., requires_word=True)` step can edit `ctx.document` in place and return `None`. For repeated pagination, also set `layout=True` and return a pagination callback. Native `@layout` section processing runs earlier. See [Postprocessors](src/typeast/README.md#register-postprocessors).
- **Creating other artifacts.** Use actual paths in `post-publish`. A busy destination may lead to a numbered filename. The DOCX survives a failed post-publication step.
- **Reporting diagnostics.** Prefer counts, field names and error locations. Write JSON-serializable values to `ctx.report`. Keep sensitive data out of both reports and section `exports`.

## Packaging and distribution

Split functions, bound methods and style sets across modules and register them in `install`. Plugins share an engine. Give extension names and style keys stable prefixes. A naming conflict rejects the entire registration batch.

Set `summary` for a short description in `typeast inspect`. Add `docs="demo_notes::docs/note.md"` to `@renderer` for full Markdown help. Create `src/demo_notes/docs/note.md` and add this to the plugin's `pyproject.toml`.

```toml
[tool.setuptools.package-data]
demo_notes = ["docs/*.md"]
```

For Simplified Chinese, place `note.zh-CN.md` in the same directory. The wildcard includes both files. Check the translation with `typeast inspect renderers guide-note --lang zh-CN`.

Resolve bundled assets with `resource_path(__file__, "assets/logo.png")` and template paths with `resource_path(ctx.path, value)`. Include images in package data. When constructing Pandoc `Image` nodes, encode absolute local paths with `image_target(path)`. Import both helpers from `typeast`.

Run `python -m pip wheel --no-deps . -w dist` at the plugin root. Install the wheel in a separate environment with Typeast. From the example workspace, check `detail.documentation` with `typeast inspect renderers guide-note --json` and run `python verify_demo.py`. This catches missing files that editable installs can hide.

## Troubleshooting

| Symptom | First checks |
| --- | --- |
| `plugin_load_error` | Run `python -c "from demo_notes import Plugin; print(Plugin)"`. Check the double colon in `factory`. Run in the workspace or pass `--config workspace.yml` |
| Listed hook never runs | Inspect `queues` with the same `--profile`. Check for a child-only declaration or an empty entry override |
| `check` succeeds but `publish` fails | Try `typeast render manuscript/chapters/checklist.md` with an unused intermediate path, then check pre-publication steps |
| Low `guide-check` count | Verify the `Guide Note Title` display name, paragraph nesting and earlier style edits |
| `layout_conflict` or `missing_section` | Check layout `writes`, parent and child section declarations and the exporting renderer's section ownership |
| Missing help after wheel installation | Check package data, the `docs` reference and diagnostics. Inspect the archive with `python -m zipfile -l file.whl` |

See [Workspace loading and publication](src/typeast/workspace/pipeline.py), [Extension declarations](src/typeast/engine/extensions.py) and [Built-ins](src/typeast/builtins/__init__.py). Runnable examples cover [parsers](tests/test_parsers.py), [style sets](tests/test_style_sets.py), [layouts](tests/test_layouts.py) and the [publication lifecycle](tests/test_publish_lifecycle.py).
