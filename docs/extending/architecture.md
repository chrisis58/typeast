# Rendering pipeline and architecture

Typeast takes **Markdown** through a **Pandoc abstract syntax tree (AST)** to an editable **DOCX**. Authors can use ordinary Markdown and annotate a few nodes with IDs and classes. Plugins provide the rules that act on those nodes.

## Five-stage pipeline

![A parser converts Markdown to a Pandoc AST. Transform, Write and Layout rules produce a DOCX. Optional hooks surround parsing and rendering.](/images/pipeline.svg)

The unboxed symbols represent data. Solid borders mark the pipeline stages. The dashed boxes group [lifecycle hooks](./lifecycle-and-hooks) by input. Rule selectors determine where each callback runs. The entry’s `build` settings schedule hooks.

[One build lifecycle](../contributing/design-principles#single-build-lifecycle) serves all three commands. Select the last phase you need. Each invocation runs the earlier phases once with the same configuration and diagnostics.

| Stage | Work | Stopping point |
| --- | --- | --- |
| **INIT** | The [host workspace](../contributing/design-principles#workspace-inputs) opens the input using its [providers](./metadata-and-cli#input-providers), defaulting to `filesystem`. It locates the entry, checks Pandoc and loads rendering extensions using host code and the selected configuration. | All three commands continue. |
| **LOAD** | Merge workspace defaults, YAML includes, front matter, profile and overrides. Resolve output settings and check queue names and phases. | All three commands continue. |
| **PARSE** | Run `pre-parse`, parse the entry and its children, then run `post-parse` on the combined tree. Check AST structure and source parameters. | `typeast parse` stops before rule matching. It writes a [Pandoc JSON file](../reference/cli#parse-output) only with `-o`. |
| **RENDER** | Run `pre-render`, check changed parameters, execute Transform and deferred callbacks. Match Write and Layout on the final AST. Pandoc processes citations and generates the DOCX. Apply styles, run Write, establish sections, run Layout, then `post-render`. | `typeast render` writes an intermediate DOCX. |
| **PUBLISH** | Run `pre-publish`, publish the DOCX and report under the output lock, then run `post-publish` with real paths. | `typeast publish` completes publication. |

`inspect pipeline` reuses steps through `post-parse` to preview rule matches (with potential conflicts reported as warnings), while [`--final`](../reference/cli#inspection-diagnostics) continues through AST callbacks and plans Write and Layout. Both execute user callbacks without writing a DOCX; use `typeast inspect --json` to list registered extensions without parsing.

The template loader reads opening YAML directly; the [built-in parser](/builtins/composable-markdown) handles Markdown, HTML blocks, and `.compose` links; Pandoc converts the final AST to DOCX.

## Choose an extension point

Use [Choosing a plugin extension point](/extending/extension-points) to match a task to an interface. Follow [one figure through the pipeline](./lifecycle-and-hooks#choosing-an-extension) to see how reference labels, image conversion and pagination work together.

See the [decorator reference](../reference/python-api#decorators) for signatures and [the plugin tutorial](./plugin-tutorial) for a complete implementation.

::: details Read the extension point guide for your installed version offline
Run this command in the Python environment where you installed Typeast to read the bundled guide.

```sh
python -c "from importlib.resources import files; print(files('typeast').joinpath('docs', 'extension-points.md').read_text(encoding='utf-8'))"
```
:::

## Make a reading card {#reading-card}

Run this example in an empty directory with Typeast installed. It writes `card.md` and `card.docx`.

```python
from pathlib import Path
from docx.shared import RGBColor
from typeast import LayoutTarget, RenderEngine, render_docx, renderer

@renderer.transform(":root")
def add_label(ctx):
    label = {"t": "Para", "c": [{"t": "Str", "c": "This week"}]}
    ctx.node["blocks"].insert(0, {"t": "Div", "c": [["", ["label"], []], [label]]})

@renderer.write("Div.label > Para")
def color_label(ctx):
    for run in ctx.native.runs:
        run.bold = True
        run.font.color.rgb = RGBColor.from_string("174B67")

@renderer.layout(":root", writes=LayoutTarget.HEADER)
def club(ctx):
    ctx.section.header.paragraphs[0].text = "Book club"

source = Path("card.md")
source.write_text("**Dune**", encoding="utf-8")
engine = RenderEngine(add_label, color_label, club)
Path("card.docx").write_bytes(render_docx(source, engine=engine))
```

Pandoc reads the book title as a paragraph containing strong text. The first rule inserts a label. The second rule sees that **new** paragraph in the final AST and styles its native Word runs. The last rule writes the header. The title keeps its original bold formatting.

For a shared workspace, move the functions into a [plugin](./plugin-tutorial) and register them in `install(engine)`. See [Renderer](./renderer) for scope, precedence and duplicate matches.

## Parser output {#parser-output}

The [Composable Markdown parser](/builtins/composable-markdown) resolves `.compose` links, rejects cycles and reads Markdown sources together. Cross-file notes and link definitions work in that joint read. Children using other parsers contribute their own subtrees.

```python
from typeast import RenderEngine

tree = RenderEngine().parse("card.md")
print(tree["blocks"])
```

`RenderEngine.parse()` returns the tree before `post-parse`. For workspace defaults and local plugins use [`WorkspaceEngine.parse()`](../reference/python-api#workspace-parse). [`typeast.workspace.parse()`](../reference/python-api#parsed-tree) runs the entire PARSE phase and returns the live tree with source scopes. The CLI encodes this tree for Pandoc only when requested.

### From PARSE to RENDER {#parse-to-render}

The workspace passes a [`ParsedDocument`](../reference/python-api#restore-parse) from PARSE to RENDER, carrying the finished `post-parse` AST, source scopes, and a frozen LOAD plan (`typeast.plan`). Resuming from a saved JSON snapshot skips LOAD, parsing, and `post-parse`, then runs the same `pre-render → Transform → Writer → post-render` path in the host workspace. See [cross-phase data](../contributing/design-principles#phase-data).

### Choose a DOCX API

- **`typeast.render_docx(path)`** — standalone validated DOCX bytes (skips workspace `post-render` hooks).
- **`typeast.workspace.render_bytes(source)`** — workspace DOCX bytes through `post-render` (accepts a path or `ParsedDocument`; skips publication queues).
- **`typeast.workspace.render(source)`** — writes a new intermediate DOCX through `post-render` (accepts a path or `ParsedDocument`). Only `publish` runs publication hooks and writes `.build.json`.

## Choose a pipeline {#package-architecture}

- **Use a project’s settings.** Build with the `typeast.workspace` functions or `WorkspaceEngine` to use workspace defaults and the plugins declared in `pyproject.toml`.
- **Use standard extensions in a Python script.** Create a `RenderEngine` and add your own rules, as in the [reading card](#reading-card).
- **Choose every extension yourself.** Register just the parser and rules you need on a `RenderPipeline`. For example, test a custom transform with only the Markdown parser and that transform installed.

See the [public imports](../reference/python-api#public-imports) and [pipeline examples](../reference/python-api#pipeline-defaults) in the Python API reference.
