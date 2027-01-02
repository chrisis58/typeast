# Build a Plugin (Tutorial)

Build a complete Typeast plugin from scratch that turns Markdown notes into Word paragraphs with bold blue titles, checks that at least two notes exist before publishing, and then adds custom multi-file assembly with a running header.

Use the [extension point guide](/extending/extension-points) to follow the example. Transform adds the title, Write indents the paragraph, Layout sets the header and `pre-publish` checks the note count.

You only need Python 3.10+ and Typeast installed—every step below runs without Microsoft Word.

::: tip Prefer a pre-generated starter?
Run `uvx typeast init . --starter plugin` in a new directory for a standalone package and tests. Choose `--starter combined` to include a sample manuscript. With Conda, venv or Poetry, add the corresponding option to `init .` in [Quick Start](../guide/getting-started). The tutorial below builds a separate example from scratch.
:::

## Part 1: Minimal plugin

Create an empty `note-demo` directory outside the Typeast checkout. The tree shows the finished project. Add each file when its step appears and save it as UTF-8.

```text
note-demo/
├── pyproject.toml
├── verify_demo.py
├── src/
│   └── demo_notes/
│       ├── __init__.py
│       ├── handlers.py
│       └── presets/
│           └── digest.yml
└── manuscript/
    ├── main.md
    └── chapters/
        ├── checklist.md
        └── intro.md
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
dependencies = ["typeast>=0.2.0a14.dev0,<0.3", "python-docx>=1.1,<2"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
demo_notes = ["presets/*.yml", "presets/*.yaml"]
```

### 2. Transform a note and style its body

Save this as `src/demo_notes/handlers.py`. The first rule inserts a title and declares its style. The second rule indents direct child paragraphs. Inline emphasis, links and nested content stay intact.

```python
from typeast import CliOption, StyleSet, StyleSpec, renderer, toolkit

TITLE = StyleSpec(
    "Guide Note Title",
    kind="paragraph",
    options={"bold": True, "font-color": "205493", "keep-with-next": True},
)
NOTE_STYLES = StyleSet("guide.notes", (TITLE,))


@renderer.transform("Div.guide-note", name="guide-note", when="leave", styles=(NOTE_STYLES,),
                    summary="Add a title to each note.",
                    cli={"--guide-label": CliOption("label", help="Default note label")})
def render_note(ctx):
    fallback = ctx.meta.inject("guide.label", default="Note")
    label = toolkit.text(ctx.meta.param("label", fallback), "guide-note.label", nonempty=True)
    title = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    body = ctx.node["c"][1]
    ctx.report["body_blocks"] = len(body)
    body.insert(0, TITLE.wrap([title]))


@renderer.write("Div.guide-note > Para", name="guide-body")
def format_body(ctx):
    from docx.shared import Pt

    ctx.native.paragraph_format.left_indent = Pt(12)
```

`ctx.node["c"][1]` is the Div’s list of blocks. The title sits inside another Div, so `Div.guide-note > Para` only indents the body. See [Renderer](./renderer).

- `when="leave"` processes children first.
- `TITLE.wrap([title])` wraps the title paragraph in a Pandoc Div naming the Word style.
- `styles=(NOTE_STYLES,)` activates the style set automatically whenever `guide-note` is used.
- [`toolkit.text`](../reference/python-api#toolkit) accepts strings and numbers. With `nonempty=True`, a blank label raises an error naming `guide-note.label`.
- `ctx.meta.param("label", fallback)` reads `params.transform.guide-note.label` or a local label. `ctx.meta.inject("guide.label", default="Note")` supplies the shared fallback. Use `ctx.meta.get("title")` for a document field. See [metadata and CLI options](./metadata-and-cli).

### 3. Register the rules and publication check

Save this as `src/demo_notes/__init__.py`. Use a relative import from `.handlers` so the rules load from the same package with both `path = "src"` and an installed wheel. Typeast passes the configuration directory and the `[tool.typeast.plugins.options]` mapping to `Plugin(root, options)`.

```python
from io import BytesIO

from docx import Document
from typeast import hook

from .handlers import TITLE, format_body, render_note


class Plugin:
    def __init__(self, root, options):
        minimum = options.get("minimum", 1)
        if type(minimum) is not int or minimum < 0:
            raise ValueError("minimum must be a nonnegative integer")
        self.minimum = minimum

    def install(self, engine):
        engine.register(render_note, format_body, self.check_notes)

    @hook.pre_publish("guide-check", read_only=True, summary="Count note titles in the document body.")
    def check_notes(self, ctx):
        doc = Document(BytesIO(ctx.data))
        count = sum(p.style.name == TITLE.key for p in doc.paragraphs)
        ctx.report.update(count=count, minimum=self.minimum)
        if count < self.minimum:
            raise ValueError(f"Found {count} notes, expected at least {self.minimum}")
        return ctx.data
```

`doc.paragraphs` counts only top-level body paragraphs here. Titles inside tables, headers or footers do not count. A `read_only=True` hook must return identical bytes. Return `ctx.data` directly because saving a DOCX again can alter the package.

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

::: guide-note
Check the **title** and table of contents first.
:::

::: {.guide-note label="Before delivery"}
Check that attachment links open.
:::
```

### 5. Install and verify

Run these commands in `note-demo`. With Poetry, install dependencies using `poetry install --no-root` and replace `uv run` with `poetry run` below. Omit `uv run` in an active Conda or venv environment with the dependencies installed.

```sh
uv run typeast inspect renderer transform::guide-note
uv run typeast inspect renderer write::guide-body
uv run typeast inspect styles guide.notes
uv run typeast inspect hooks guide-check
uv run typeast inspect pipeline manuscript/chapters/checklist.md --explain "Div.guide-note > Para" --json
uv run typeast parse manuscript/chapters/checklist.md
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

Combine an introduction and the checklist into a digest. A Transform rule exports the short title and a Layout rule writes it into the header.

1. A `@parser` selects files and calls `typeast.builtins.assemble`.
2. `@renderer.transform("Div.guide-page")` exports `guide-title` for the scope.
3. `@renderer.layout("Div.guide-page", ...)` reads `ctx.exports["guide-title"]` and sets the header.

Append to `src/demo_notes/handlers.py`:

```python
from typeast import LayoutTarget, parser, renderer
from typeast.builtins import assemble


@parser("guide-digest", summary="Assemble the introduction and checklist in order.")
def parse_digest(ctx):
    return assemble(ctx, ["chapters/intro.md", "chapters/checklist.md"])


@renderer.transform("Div.guide-intro", when="leave", summary="Display the introduction as a block quote.")
def render_intro(ctx):
    body = ctx.node["c"][1]
    body[:] = [{"t": "BlockQuote", "c": list(body)}]


@renderer.transform("Div.guide-page", name="guide-title")
def render_page(ctx):
    title = ctx.meta.get("short-title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{ctx.path}: guide-page requires a valid short-title")
    ctx.section.export("guide-title", title.strip())


@renderer.layout("Div.guide-page", name="guide-header", writes=LayoutTarget.HEADER_CONTENT)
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
            render_note, format_body, self.check_notes, parse_digest, render_intro, render_page, apply_header
        )
```

Create `manuscript/chapters/intro.md`:

```markdown
---
classes: [guide-intro]
---

This issue covers checks to run before publication.
```

::: warning One write per export key per section
The digest shares one section. Only `guide-title` exports this key. For independent chapter titles, give each chapter `classes: [chapter, section]` and export one title per chapter. See [Independent sections](/builtins/section).
:::

### Ship a YAML preset {#ship-a-preset}

Save the shared layout, publication queue and draft settings in `src/demo_notes/presets/digest.yml`. The `package-data` rule in step 1 includes this file in the plugin wheel.

```yaml
classes: [guide-page]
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
short-title: Editorial digest
---
```

Inspect the assembled entry and publish it. The resulting `output/main.docx` has an “Editorial digest” header and a quoted introduction. The shared preset schedules `guide-check` once for the whole document. The checklist’s own queue runs only when it is the entry.

```sh
uv run typeast inspect parsers guide-digest
uv run typeast inspect renderer layout::guide-header
uv run typeast inspect pipeline manuscript/main.md --json
uv run typeast publish manuscript/main.md
```

To deliver this plugin to an offline workspace without shipping the Python sources, see [Ship a compiled plugin offline](./lifecycle-and-hooks#compiled-plugins).

## Where to store data in extensions

| Need | Interface | Scope |
| --- | --- | --- |
| Current note label | `ctx.meta.param("label")` | One source or Div |
| Shared defaults | `provide` and `ctx.meta.inject("guide.label", default=...)` | This scope and its descendants |
| Mutable counters or cross-part lookup tables | `ctx.state` | Single render pass (prefix keys with plugin name) |
| Work before final AST validation | `ctx.defer(callback)` | A zero-argument callback after Transform traversal |
| Start a logical section | `ctx.section.mark(...)` | Call once in Transform on the root or a document-level Div. The Writer applies the breaks. |
| Transform to Layout | `ctx.section.export(...)` → `ctx.exports` | Each key can be exported once per logical section |
| Per-call metrics and progress logs | `ctx.report` & `ctx.log` | Build report and stderr progress callbacks |

## Troubleshooting

| Symptom | First checks |
| --- | --- |
| `plugin_load_error` | Verify `path = "src"`, the package imports and the `module::callable` factory. For syntax errors, open the reported Python file at `line` and `column`. |
| `plugin_init_error` | The import succeeded. Check the factory arguments, options and `install(engine)`. Use `typeast inspect renderer --json` to retry without building the document. |
| Listed hook never runs | Compare `uv run typeast inspect pipeline manuscript/main.md --json` with the same command using `--profile draft`. In this example `draft` clears `queues.pre-publish`. |
| `parse` passes but `publish` fails | Run `uv run typeast render manuscript/chapters/checklist.md -o preview.docx` to an unused path to separate rendering errors from `pre-publish` steps. |
| `rule_conflict` or `layout_conflict` | If it appears in `warnings`, [check with `--final`](../reference/cli#inspection-diagnostics) before editing. For an error, compare equal priorities under `match.key` or overlapping `writes` declarations on one scope chain. |
| Missing help after wheel install | Check `[tool.setuptools.package-data]`, `docs="pkg::path.md"` syntax, and inspect the archive with `python -m zipfile -l file.whl`. |
