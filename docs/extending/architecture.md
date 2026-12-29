# Rendering pipeline and architecture

Typeast takes **Markdown** through a **Pandoc abstract syntax tree (AST)** to an editable **DOCX**. Authors can use ordinary Markdown and annotate a few nodes with IDs and classes. Plugins provide the rules that act on those nodes.

## Five-stage pipeline

![A parser converts Markdown to a Pandoc AST. Transform, Write and Layout rules produce a DOCX. Optional hooks surround parsing and rendering.](/images/pipeline.svg)

The unboxed symbols represent data. Solid borders mark the pipeline stages. The dashed boxes group [lifecycle hooks](./lifecycle-and-hooks) by input. Rule selectors determine where each callback runs. The entry’s `build` settings schedule hooks.

[One build lifecycle](../guide/what-is-typeast#single-build-lifecycle) serves all three commands. Select the last phase you need. Each invocation runs the earlier phases once with the same configuration and diagnostics.

| Stage | Work | Stopping point |
| --- | --- | --- |
| **INIT** | Read `[tool.typeast]`, locate the entry, check Pandoc and load built-ins followed by the declared plugins in order. | All three commands continue. |
| **LOAD** | Merge workspace defaults, YAML includes, front matter, profile and overrides. Resolve output settings and check queue names and phases. | All three commands continue. |
| **PARSE** | Run `pre-parse`, parse the entry and its children, then run `post-parse` on the combined tree. Check AST structure and source parameters. | `typeast parse` stops before rule matching. It writes a [Pandoc JSON file](../reference/cli#parse-output) only with `-o`. |
| **RENDER** | Run `pre-render`, check changed parameters, execute Transform and deferred callbacks. Match Write and Layout on the final AST. Pandoc processes citations and generates the DOCX. Apply styles, run Write, establish sections, run Layout, then `post-render`. | `typeast render` writes an intermediate DOCX. |
| **PUBLISH** | Run `pre-publish`, publish the DOCX and report under the output lock, then run `post-publish` with real paths. | `typeast publish` completes publication. |

`inspect pipeline` reuses the steps through `post-parse`, then previews rule matches. [`--final`](../reference/cli#inspection-diagnostics) continues through the AST callbacks and plans Write and Layout. Both modes record completed steps in `coverage.executed` and leave DOCX work in `coverage.planned`. Only a preview can treat a potential selection conflict as a warning. Inspection collects independent findings until the next step would require invalid input. A build selects rules on the tree it actually uses and stops on its first error.

The template loader recognizes opening YAML directly. The [built-in parser](/builtins/composable-markdown) handles the Markdown dialect, HTML conversion and joint parsing of multiple files. A workspace checks Pandoc availability at INIT and uses Pandoc to write DOCX.

## Choose an extension point

| Task | API |
| --- | --- |
| Read another source format | `@parser` returns a Pandoc document. |
| Count headings, insert blocks or attach a style | `@renderer.transform` works on a matched AST node. |
| Format a native Word table or paragraph range | `@renderer.write` receives selected DOCX objects after conversion. |
| Give a chapter its own section | Use [`.section`](/builtins/section) or call `ctx.section.mark()` in Transform. The Writer creates the breaks after Write. |
| Set running headers, page numbers or margins | `@renderer.layout` receives a physical Word section. |
| Run a document-wide pass, review changes or export a PDF | Choose a [hook](./lifecycle-and-hooks) at the appropriate boundary. |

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

The workspace hands a [`ParsedDocument`](../reference/python-api#restore-parse) to RENDER. Its editable tree contains the finished `post-parse` changes. It retains the entry, input identity, native metadata and per-occurrence declarations. LOAD freezes a separate plan with the profile, pending queues, output settings and explicit Renderer override keys. The normal build reuses the live scope index without encoding JSON.

The snapshot keeps `typeast.plan` separate from `pandoc`. Both serialization and rendering check the visible entry settings against the plan and require a distinct object for each content node. This catches shared subtrees before JSON can turn them into independent copies.

When Python supplies a saved result, INIT loads the host configuration and extensions. RENDER works on a private copy. It rebuilds the index, checks source declarations, binds the pending hooks and follows the same `pre-render`, Transform, deferred callback, Writer, Write, Layout and `post-render` path. It skips LOAD, the parser and the completed hooks. See [cross-phase data](../guide/what-is-typeast#phase-data).

## Package architecture {#package-architecture}

Choose the [public import path](../reference/python-api#public-imports) for your task. The package that implements a class can change without affecting your plugin.

- `typeast` exports the common API. The stateless [`toolkit`](../reference/python-api#toolkit) groups metadata, text and resource helpers. Standalone APIs choose defaults at the point of use. `RenderEngine()` registers the built-in parser, rules and rendering hooks.
- `typeast.engine` implements the core pipeline, selector dispatch, section planning and DOCX conversion. It has no imports from the root API, the built-in extensions or the workspace.
- `typeast.builtins` supplies concrete extensions through the same registration mechanism as plugins. A custom pipeline may use just `composable_markdown`.
- `typeast.workspace` adds plugin discovery, input providers, publication hooks, reports and output locking. It loads the default extensions when you create a `WorkspaceEngine`. Parsing a plain Markdown entry with `typeast.workspace.parse()` leaves the DOCX Writer unloaded.

For a fast query, pass an existing tree to `read_source(source, tree)`. A standalone `RenderPipeline` with a custom parser can also call `parse()` without loading the default extensions. Passing this pipeline to `render_docx(..., engine=pipeline)` adds DOCX conversion while preserving your registrations.
