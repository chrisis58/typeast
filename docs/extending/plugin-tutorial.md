# Build a Plugin (Tutorial)

Build a complete Typeast 0.2 plugin from scratch that turns Markdown notes into Word paragraphs with bold blue titles, checks that at least two notes exist before publishing, and then adds custom multi-file assembly with a running header.

You only need Python 3.10+ and Typeast installed—every step below runs without Microsoft Word.

::: tip Prefer a pre-generated starter?
Run `uvx typeast init . --starter plugin` in a new directory for a standalone package and tests. Choose `--starter combined` to include a sample manuscript. With Conda, venv or Poetry, add the corresponding option to `init .` in [Quick Start](../guide/getting-started). The tutorial below builds a separate example from scratch.
:::

## Part 1: Minimal plugin

Create an empty `note-demo` directory outside the Typeast repository (save all files as UTF-8):

```text
note-demo/
├── pyproject.toml
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       ├── handlers.py
│       └── presets/
│           └── digest.yml
└── manuscript/
    ├── main.md
    └── chapters/
        └── checklist.md
```

### 1. Declare the package

Use this `pyproject.toml` for a new project. In an existing project, keep its packaging settings and add any missing dependencies with your package manager. Step 4 loads `demo_notes` directly via `path = "src"`.

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "typeast-demo-notes"
version = "0.1.0"
readme = {text = "A Typeast plugin for rendering reading notes and checking publication requirements.", content-type = "text/markdown"}
requires-python = ">=3.10"
dependencies = ["typeast>=0.2.0a4.dev0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
demo_notes = ["presets/**/*.yml", "presets/**/*.yaml"]
```

### 2. Render notes in Word

Save as `src/demo_notes/handlers.py`. The renderer defines a reusable `StyleSet`, prepends a styled title, and preserves inline emphasis, links, and nested blocks in the body:

```python
from typeast import CliOption, StyleSet, StyleSpec, renderer

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer("guide-note", styles=(NOTE_STYLES,), summary="Add a title to each note.",
          cli={"--guide-label": CliOption("label", help="Default note label")})
def render_note(ctx):
    fallback = ctx.meta.inject("guide.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: guide-note requires a nonempty text label")
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.report["body_blocks"] = len(ctx.blocks)
    return [TITLE.wrap([title]), *ctx.blocks]
```

Key concepts here:

- `ctx.blocks` holds the node's Pandoc AST blocks (inner renderers run first and pass their results upward).
- `TITLE.wrap([title])` wraps the title paragraph in a Pandoc Div naming the Word style.
- `styles=(NOTE_STYLES,)` activates the style set automatically whenever `guide-note` is used.
- `ctx.meta.param("label", fallback)` reads `params.renderer.guide-note.label` or a local label. `ctx.meta.inject("guide.label", default="Note")` supplies the shared fallback. Use `ctx.meta.get("title")` for a document field. See [metadata and CLI options](./metadata-and-cli).

### 3. Register the renderer and publication check

Save as `src/demo_notes/__init__.py`. Typeast invokes `Plugin(root, options)` with the configuration directory and the `options` mapping from `[tool.typeast.plugins.options]`:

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

A `read_only=True` hook must return identical bytes—return `ctx.data` directly because re-saving a DOCX can alter ZIP/XML bytes.

### 4. Configure the workspace and sample entry

Append these settings to the same `pyproject.toml` at the workspace root.

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"

[[tool.typeast.plugins]]
factory = "demo_notes::Plugin"
path = "src"

[tool.typeast.plugins.options]
minimum = 2
```

Save as `manuscript/chapters/checklist.md`:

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

Run these commands in `note-demo`. With Poetry, install dependencies using `poetry install --no-root` and replace `uv run` with `poetry run` below. Omit `uv run` in an active Conda or venv environment with the dependencies installed.

```sh
uv run typeast inspect renderers guide-note
uv run typeast inspect styles guide.notes
uv run typeast inspect hooks guide-check
uv run typeast inspect pipeline manuscript/chapters/checklist.md --json
uv run typeast check manuscript/chapters/checklist.md
uv run typeast publish manuscript/chapters/checklist.md
```

- `output/chapters/checklist.docx` contains the bold blue titles “Reading tip” and “Before delivery”.
- `output/chapters/checklist.build.json` records `guide-check` under `hooks.pre-publish` with `{"count": 2, "minimum": 2}`.
- `uv run typeast publish manuscript/chapters/checklist.md --profile draft` skips `guide-check` and writes `output/preview/chapters/checklist.docx`.

For a preview, run `uv run typeast render manuscript/chapters/checklist.md -o trial.docx` with an unused output path. This loads the workspace plugin and runs through `post-render`. The `guide-check` hook runs at `pre-publish`, so the preview skips it.

### 6. Automated regression check

Save as `verify_demo.py` and run `uv run python verify_demo.py` to test both success and failure cases in temporary directories:

```python
import json
from pathlib import Path
from shutil import copytree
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

    copytree("src/demo_notes", root / "src/demo_notes")
    (root / "pyproject.toml").write_text(
        '[tool.typeast]\n[[tool.typeast.plugins]]\nfactory = "demo_notes::Plugin"\npath = "src"\n',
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

---

## Part 2: Composition & running headers

Now combine an introduction and the checklist into a digest with a dynamic running header passed from a renderer to a native Word layout:

1. A `@parser` selects files and calls `typeast.builtins.assemble`.
2. A `@renderer(..., section=True)` owns a logical section and exports `guide-title`.
3. A `@layout(..., writes=LayoutTarget.HEADER_CONTENT)` reads `ctx.exports["guide-title"]` and writes the Word section header.

Append to `src/demo_notes/handlers.py`:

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
    title = ctx.meta.get("short-title")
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

Update `install` in `src/demo_notes/__init__.py`:

```python
    def install(self, engine):
        from .handlers import apply_header, parse_digest, render_intro, render_page
        engine.register(
            render_note, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

Create `manuscript/chapters/intro.md`:

```markdown
---
renderer: guide-intro
---

This issue covers checks to run before publication.
```

::: warning One write per export key per section
The built-in `markdown` renderer exports `header-title`. Because `guide-page` owns one shared section covering both `intro.md` and `checklist.md`, `intro.md` uses `guide-intro` so only `checklist.md` exports `header-title`. Give parts separate logical sections if each needs its own header title.
:::

### Ship a YAML preset {#ship-a-preset}

Save the shared layout, publication queue and draft settings in `src/demo_notes/presets/digest.yml`. The `package-data` rule in step 1 includes this file in the plugin wheel.

```yaml
layout: guide-header
build:
  pre-publish: [guide-check]
profiles:
  draft:
    build:
      pre-publish: []
      output-subdir: preview
```

Use the Python package name `demo_notes` in the entry. The same include works locally and from a wheel. In another workspace, install the wheel and enable `demo_notes::Plugin` without `path = "src"`. To take just the queue, [select the subtree](../guide/workspace-and-config#package-presets) with `demo_notes::presets/digest.yml::build`.

Create `manuscript/main.md`:

```markdown
---
include: demo_notes::presets/digest.yml
parser: guide-digest
renderer: guide-page
short-title: Editorial digest
---
```

Inspect and publish:

```sh
uv run typeast inspect parsers guide-digest
uv run typeast inspect layouts guide-header
uv run typeast inspect pipeline manuscript/main.md --json
uv run typeast publish manuscript/main.md
```

## Where to store data in extensions

| Need | Interface | Scope |
| --- | --- | --- |
| Current note label or local option | `ctx.meta.param("label")` | Single template or Div binding |
| Shared defaults for a subtree | `provide` & `ctx.meta.inject("guide.label", default=...)` | Current binding and descendants, isolated from siblings |
| Mutable counters or cross-part lookup tables | `ctx.state` | Single render pass (prefix keys with plugin name) |
| Validation after all parts finish rendering | `ctx.defer(callback)` | Zero-argument callback run at end of rendering |
| Passing section data from renderer to layout | `ctx.section.export(...)` → `ctx.exports` | One write per key per logical section |
| Per-call metrics and progress logs | `ctx.report` & `ctx.log` | Build report and stderr progress callbacks |

## Troubleshooting

| Symptom | First checks |
| --- | --- |
| `plugin_load_error` | Check `path = "src"`, `src/demo_notes/__init__.py` and the `::` separator in `factory`. Run `uv run typeast inspect renderers` to see what the workspace loads. |
| Listed hook never runs | Inspect `queues` with `uv run typeast inspect pipeline ... --profile ...`. Confirm the hook is declared on the entry (not only on a child) and not cleared by a profile. |
| `check` passes but `publish` fails | Run `uv run typeast render manuscript/chapters/checklist.md -o preview.docx` to an unused path to separate rendering errors from `pre-publish` steps. |
| `layout_conflict` or `missing_section` | Check declared `writes`, parent/child `section=True` ownership, and guard reusable containers with `if ctx.section is not None`. |
| Missing help after wheel install | Check `[tool.setuptools.package-data]`, `docs="pkg::path.md"` syntax, and inspect the archive with `python -m zipfile -l file.whl`. |
