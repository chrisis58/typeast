# Lifecycle Hooks, Styles & Packaging

This guide covers registration, parsers, lifecycle hooks, styles and help resources. See [Renderer](./renderer) for Transform, Write and Layout.

Every callback context exposes `ctx.meta` (`get`, `param`, `inject`). See [Metadata & CLI Options](./metadata-and-cli) for CLI flags, providers and nested scopes.

## Three steps for one figure {#choosing-an-extension}

Place `flow.svg` in an `assets/` directory beside the entry. This example refers to the figure by number and asks Word to keep the explanation and figure on the same page when possible.

```markdown
---
lang: en
build:
  post-parse: [numbered-references]
  pre-render: [svg-rasterize]
---

::: keep-together

See [](#flow) for the data flow.

![Data flow](assets/flow.svg){#flow}

:::
```

1. **Determine the content during parsing.** [`numbered-references`](/builtins/numbered-references) fills in “Figure 1” during `post-parse`. The document returned by `typeast.workspace.parse()` contains the label and the original SVG path.
2. **Prepare resources for this render.** [`svg-rasterize`](/builtins/svg-rasterize) reads the current SVG during `pre-render` and replaces the image target in the working copy with PNG data. Resuming the same [full snapshot](../reference/python-api#restore-parse) preserves the label and regenerates the PNG.
3. **Let Renderer rules handle presentation.** [`write::keep-together`](/builtins/keep-together) matches `Div.keep-together` and sets pagination properties on the corresponding paragraphs after Pandoc writes the DOCX. The selector activates the rule without a hook queue entry.

For other tasks, see [Choosing a plugin extension point](/extending/extension-points).

## Registration basics

Load the plugin through `[[tool.typeast.plugins]]`. Use `from typeast import hook, renderer` for lifecycle callbacks and selector rules. Register the decorated functions together in `Plugin.install(engine)`. The [decorator reference](../reference/python-api#decorators) lists each entry point.

```python
engine.register(my_parser, my_transform, my_write, my_layout, my_hook)
```

- Decorate functions or methods in the class body. Register the function or the bound instance method. [Compiled callbacks](#compiled-plugins) use the same decorators.
- [Type annotations](../reference/python-api#extension-typing) are optional. Annotate the first callback argument with the context for its phase, such as `ParserContext` or `PostParseContext`. For a method this argument follows `self`.
- A registration error rolls back the batch. Give each rule a unique name within its stage across all plugins. Keep style keys unique.
- Prefix extension names, `ctx.state` keys, and `StyleSet` names with your plugin namespace (e.g. `acme.body`, `acme-check`).
- Keep imports and plugin constructors inexpensive. All three builds and `inspect pipeline` execute the configured `pre-parse` and `post-parse` hooks. Keep those hooks fast and avoid side effects.

## Parsers and document sections

The template loader reads opening YAML and passes the body to the selected parser as `ctx.template.body`. A custom parser can translate its own language directly into Pandoc JSON. Calling `RenderPipeline.parse()` this way needs no Pandoc process. To reuse the built-in Markdown dialect and conversion of `<img>`, `<figure>` and `<table>`, call `typeast.builtins.parse_markdown` explicitly. The core leaves HTML nodes returned by a parser intact.

```python
from typeast import ParserContext, parser
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx: ParserContext) -> dict[str, object]:
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)
```

- Set `parser: chapter-list` in the entry. `ParserContext` provides `template`, `profile`, `resources`, `log`, `report`, `load_template(source, relative_to=...)` and `parse(child, providers=...)`. Return a Pandoc JSON document.
- To return native tables or code blocks, use [`ctx.document(blocks=...)`](../reference/python-api#parser-document). This avoids parsing empty Markdown.
- To give a chapter its own section, add [`.section`](/builtins/section) or call `ctx.section.mark()` in a Transform. The Writer creates breaks before [Layout](/builtins/layout) formats the complete sections.

### Parser metadata {#parser-metadata}

Parsers can return Pandoc metadata nodes in `meta` to supply fallback content fields (such as a default title):

```python
from typeast import ParserContext, parser
from typeast.builtins import parse_markdown


@parser("report")
def report(ctx: ParserContext) -> dict[str, object]:
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "Field report"})
    return doc
```

- Resolved template fields take precedence; parser metadata fills only missing keys recursively (an explicit `null` blocks fallback). Unchanged `MetaInlines` / `MetaBlocks` stay rich when emitting Pandoc JSON or DOCX, while AST hooks and `ctx.meta` read ordinary Python values.
- Reserve `build`, `classes`, `docx`, `include`, `params`, `parser`, `profiles`, `provide` and `typeast` for Typeast. Returning any of them as top-level parser metadata raises `frozen_entry_config`. Set source options on the template.

## Lifecycle hook stages

Decorators use underscores (`@hook.pre_parse`), while YAML `build` queues use hyphens (`build.pre-parse`). Every hook receives one positional `ctx` argument:

| Decorator | YAML queue | Context & contract | Commands |
| --- | --- | --- | --- |
| `@hook.pre_parse(name)` | `build.pre-parse` | `PreParseContext` (`template`, `resources`, `log`, `report`) → return same or new `Template` | `parse`, `inspect pipeline`, `render`, `publish` |
| `@hook.post_parse(name)` | `build.post-parse` | `PostParseContext` (`ast`, `view`, `resource_base`, `resources`, `sources`, `select`, `log`, `report`, `advance`) → edit AST in place | `parse`, `inspect pipeline`, `render`, `publish` |
| `@hook.pre_render(name)` | `build.pre-render` | `PreRenderContext` (`ast`, `view`, `resource_base`, `sources`, `select`, `log`, `report`, `advance`) → prepare AST/resources in place | `inspect pipeline --final`, `render`, `publish` |
| `@hook.post_render(name)` | `build.post-render` | `PostRenderContext` (`data`, `log`, `report`) → return DOCX `bytes` | `render`, `publish` |
| `@hook.pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → return DOCX `bytes`, edit `ctx.document`, or return Word layout callback | `publish` |
| `@hook.post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext` (`workspace`, `profile`, `docx`, `build_report`, `log`, `report`) → return `None` or [`PostPublishResult`](./word-and-postprocess#post-publish-result) | `publish` |

The entry controls the queues. `pre-parse` runs on the entry before composition. The parser can load each child with its own metadata and parser, but the child’s queues do not run. `post-parse` and `pre-render` receive the assembled document. Repeating a hook name can invoke it more than once. See [queue merging and skips](../guide/workspace-and-config#build-profiles).

### Frozen entry configuration

LOAD freezes the profile, output settings and hook queues. A `pre-parse` hook can return a new `Template` and set `Template.parser`. AST hooks can edit the title, body and other document fields. Keep the remaining `build` values intact, including the contents of queue lists. Do not put `profiles`, `include`, `parser` or `renderer` back into the entry parameters. Once a parser starts, it must preserve `Template.path` and `Template.parser`. Violations raise `frozen_entry_config`. The same check applies when [saving or rendering a parsed document](../reference/python-api#restore-parse).

### Source metadata in AST hooks {#phase-example}

In `post-parse` and `pre-render`, `ctx.view` gives you a `SourceView` of the current document. `ctx.view.tree` is the same object as `ctx.ast`. The view reuses the current scopes and selectors without reading the source files or parsing parameters again.

- `ctx.view.select("Div.note")` returns `SourceMatch` objects in document order. Read the node, effective source file and visible fields through `hit.node`, `hit.path` and `hit.meta`. Use `hit.meta_for("hook", "notes")` for that hook’s options at the match. `hit.closest("Div.chapter")` searches the node itself and then its ancestors.
- `ctx.select("Div.note")` returns raw nodes. `ctx.sources` lists only the Divs inserted by composition, one per occurrence. You can edit them in place as shown below.

Query the view before moving nodes or editing parameters. Each callback gets a fresh view reflecting earlier edits, including `pre-render` after snapshot restore. Keep views and matches within the callback.

```python
from typeast import PostParseContext, hook


@hook.post_parse("trim-labels")
def trim_labels(ctx: PostParseContext) -> None:
    for source in ctx.sources:
        label = source.params.get("label")
        if isinstance(label, str):
            source.params["label"] = label.strip()
```

Each source is a Div with `source_path` and `params`. Preserve the original node to keep the association. Edit entry metadata through `ctx.ast["meta"]`.

To carry a decision from `post-parse` into `pre-render`, write a JSON-compatible value into the document. This example counts figures after composition and uses that count even when RENDER starts in another process.

```python
from typeast import hook

@hook.post_parse("count-figures")
def count_figures(ctx):
    ctx.ast["meta"]["figure_count"] = len(ctx.select("Figure"))

@hook.pre_render("report-figures")
def report_figures(ctx):
    ctx.log.info("Figures: %s", ctx.meta["figure_count"])
```

Register both functions and queue each at its declared stage. `ctx.report` is reserved for reporting. Only use values in document metadata that you are willing to share with Pandoc. See the [phase data principle](../contributing/design-principles#phase-data).

### Validation at extension boundaries {#ast-validation}

Use synchronous functions for plugin factories, `install(engine)`, parameter and layout checks, parsers, Renderer rules, hooks and `ctx.defer()`. A wrapper returning a coroutine or generator can leave its work undone. Typeast stops at the owning extension and reports the stage. Complete the work inside the callback. Interfaces that explicitly consume iterables, such as `writes=` and `style_keys=`, still accept generators. Input providers return synchronous context managers.

For [per-call statistics](../reference/build-report#report-values), use string keys and finite JSON values. Declare finite floating-point `CliOption.choices` and `StyleSpec` values so `inspect --json` can describe the extension.

Typeast checks the parser result, the AST after each AST hook, Transform replacements and the final document after deferred work.

- AST hooks must mutate `ctx.ast` in place and return `None`.
- Keep the Pandoc API version array, metadata mapping, tagged block lists, attribute triples, and link targets structurally valid.
- [Structured diagnostics](../reference/cli#extension-diagnostics) identify the failing stage and extension. When available, they also include the source path and field.

### Warn and continue {#callback-warnings}

A Parser, a Renderer rule or a lifecycle hook can call `ctx.warn()` if it can still produce a usable result. Here a Transform leaves the note’s original classes intact when it cannot apply the requested tone.

```python
from typeast import renderer

@renderer.transform("Div.note", name="note-tone")
def note_tone(ctx):
    tone = ctx.meta.param("tone", "info")
    if tone not in ("info", "caution"):
        ctx.warn("unknown_tone", "Using the document style", field="tone",
                 hint="Choose info or caution.")
        return
    ctx.node["c"][0][1].append(tone)
```

Use a stable code so scripts can recognize the issue across languages. Typeast supplies `stage`, `extension` and the default path. When the issue concerns another file, pass its path and, if known, `line` and `column`. A rule keeps its [match origin](../reference/build-report#rule-origin) even with a different path.

Use `ctx.log.warning(...)` for ordinary log messages and `ctx.report` for details of a particular invocation. Neither adds a structured warning. Raise `DiagnosticError` when the extension cannot continue. A later error leaves earlier warnings in the [CLI result](../reference/build-report#build-outputs).

### Deferred edits and checks {#deferred-rendering}

In a Transform rule, schedule a zero-argument callback with `ctx.defer(callback)` for cross-chapter references. Callbacks run in registration order after traversal and before final AST validation and Write matching.

- Registering a new callback inside a deferred callback is an error.
- A callback still runs after its node is replaced. Its captured `ctx.local` belongs to the original node. See [node lifetime](./renderer#node-lifetime) for moves, copies and removal.
- A failure reports `stage="defer"` and the registering rule. The registration path is the fallback when the callback supplies no location. See `engine.trace.rules` and the [build report](../reference/build-report).

#### Where a deferred error came from {#rule-origin}

Typeast adds the matched rule, selector, node and source path to warnings and errors in Transform, Write and Layout. A deferred callback inherits the Transform match that registered it. The engine keeps the [execution details](../reference/build-report#rule-origin) even if the node is later removed.

**One callback per match.** Suppose `book.md` declares `known: [alpha]` and composes a chapter with `[@missing]`. In this example, `engine.render("book.md")` reports the chapter and the `Cite` node that registered the check. The callback can raise an ordinary exception or a `DiagnosticError` with a specific code and field.

```python
from typeast import DiagnosticError, RenderEngine, renderer


@renderer.transform(":root")
def load_keys(ctx):
    ctx.state["known"] = set(ctx.meta.get("known", []))


@renderer.transform("Cite")
def check_references(ctx):
    keys = [item["citationId"] for item in ctx.node["c"][0]]
    known = ctx.state["known"]

    def finish():
        for key in keys:
            if key not in known:
                raise DiagnosticError("unknown_citation", f"Unknown citation {key}",
                                      field="citationId")

    ctx.defer(finish)


engine = RenderEngine(load_keys, check_references)
```

**One callback for the whole book.** A plugin that batches values decides how to retain their sources. Here `collect` saves `ctx.path` with each key. Passing `path=path` identifies the chapter containing the bad key. The diagnostic still records `stage="defer"` and the `:root` registration. Without that explicit path, it would point to `book.md`.

```python
from typeast import DiagnosticError, RenderEngine, renderer


@renderer.transform(":root")
def check_references(ctx):
    references = ctx.state["references"] = []
    known = set(ctx.meta.get("known", []))

    def finish():
        for key, path in references:
            if key not in known:
                raise DiagnosticError("unknown_citation", f"Unknown citation {key}",
                                      path=path, field="citationId")

    ctx.defer(finish)


@renderer.transform("Cite")
def collect(ctx):
    for item in ctx.node["c"][0]:
        ctx.state["references"].append((item["citationId"], ctx.path))


engine = RenderEngine(check_references, collect)
```

## Style sets & automatic registration {#style-sets}

Define Word styles with `StyleSpec` and group them into a named `StyleSet`:

```python
from typeast import StyleSet, StyleSpec, TransformContext, renderer

BODY = StyleSpec(
    "Example Body",
    kind="paragraph",
    display_name="Sample body",
    options={"size-pt": 12, "line-spacing-pt": 20},
)
BODY_STYLES = StyleSet("example.body", styles=(BODY,))


@renderer.transform("Div.example", when="leave", styles=(BODY_STYLES,))
def apply_body_style(ctx: TransformContext) -> None:
    blocks = ctx.node["c"][1]
    blocks[:] = [BODY.wrap(blocks[:])]
```

- Matching this rule activates `BODY_STYLES`. Register `engine.register(BODY_STYLES)` directly to make it global.
- Explicit keys in `docx.styles` and dependencies requested by a selected Layout via `style_keys` activate every registered set containing those keys. The built-in page rules request header styles this way.
- When sharing a `StyleSet` name or `StyleSpec` key, reuse the same object. A different object with that name or key fails registration. Read resolved definitions with `ctx.styles[key]` and names with `ctx.styles.display_name(key)`.
- Typeast merges the effective entry’s `docx.styles` over the Python defaults. This includes the selected profile and run-specific overrides. Inspect the plan’s `style_sets` to see which sets are active.

## Parameter validation & resource helpers

### Custom parameter validators {#parameter-checks}

```python
def validate_params(classes, params, path):
    if "review" in classes and not params.get("reviewer"):
        raise ValueError(f"{path} requires a reviewer")


engine.register_parameter_check(validate_params)
```

Each check receives a tuple of classes, its own copy of the effective fields and a source `Path`. Raise `DiagnosticError` for a specific code, field and hint. Other exceptions are reported at `stage="parameter-check"` with the callback name. Keep checks quick and free of side effects.

A check that belongs to a document-wide layout can use `engine.register_parameter_check(validate_options, root_layout=page_defaults)` after registering that Layout. The callback runs for each source only if the layout wins at `:root`. Replacing it with a higher-priority rule of the same key also replaces its parameter policy. The root selection depends only on registered selectors and requires no document traversal. For checks that depend on matching a particular Div, use the Layout's `validate=` callback.

Pass a `LoadedSource` to [`engine.validate_parameters(source)`](../reference/python-api#validate-parameters) to check configuration alone. To check an individual scope, pass `path` and `params` as two arguments.

All builds run the same parameter checks after `post-parse`, once for the entry and once for each composed source occurrence. If `pre-render` changes a source path or its parameters, or adds or replaces an occurrence, Typeast checks the affected occurrences before Transform. Ordinary Divs do not trigger source checks.

### Assets & Pandoc image targets {#resource-paths}

`toolkit.resource_path` takes the path of the **file** that declares an asset and resolves names from its parent. The `post-parse` and `pre-render` hooks work on the whole AST. Their `ctx.resource_base` is already the entry **directory**, so join the filename directly.

| Where the asset is declared | How to locate it |
| --- | --- |
| Current template in `pre-parse` or a Parser | `toolkit.resource_path(ctx.template.path, "plot.png")` |
| Entry directory in `post-parse` or `pre-render` | `ctx.resource_base / "figures/plot.png"` |
| Matched source in `post-parse` or `pre-render` | `toolkit.resource_path(hit.path, "plot.png")` |
| Matched node’s source in Transform, Write or Layout | `toolkit.resource_path(ctx.path, "plot.png")` |
| Plugin assets | `toolkit.resource_path(__file__, "assets/logo.png")` |

For example, register this hook and add `print-image` to `build.post-parse`. It looks for a print copy in the selected input and keeps the target relative in the AST. The same reference works when Git reopens the revision in another directory.

```python
from typeast import hook, nodes


@hook.post_parse("print-image")
def print_image(ctx):
    replacement = "figures/print.png"
    if (ctx.resource_base / replacement).is_file():
        for _, _, target in nodes(ctx.ast["blocks"], "Image"):
            if target[0] == "figures/preview.png":
                target[0] = replacement
```

Before Transform, Typeast resolves relative body image targets to encoded absolute paths and keeps queries and fragments. Remote URLs and data URIs pass through unchanged. For a local image created by a rule, encode its absolute path with `toolkit.image_target(path)`.

[Plugins manage temporary resources](../contributing/design-principles#temporary-resources). If a picture must be generated in `pre-render`, save the inputs needed to generate it and clean up after the Writer embeds it. Deleting the file when the hook returns leaves the Writer without a picture to read.

## Declare local files used by a plugin {#snapshot-dependencies}

Suppose `chapters/intro.md` declares `classes: [chapter]` and `data_file: values.csv`. This hook registers `chapters/values.csv` for the [parse snapshot](../reference/python-api#restore-parse) so the plugin can read it during RENDER. Register the hook and add `chapter-data` to the entry’s `build.post-parse` queue. The same selector also covers an entry or inline Div with the `chapter` class.

```python
from typeast import PostParseContext, hook


@hook.post_parse("chapter-data")
def chapter_data(ctx: PostParseContext) -> None:
    for hit in ctx.view.select("Div.chapter"):
        filename = hit.meta.get("data_file")
        if filename is not None:
            ctx.resources.add(filename, relative_to=hit.path, field="data_file")
```

`ctx.resources.add(path, *, relative_to=None, field="resources")` accepts a `str` or `Path`, including a local `file:` URI. Ordinary filenames keep literal `#` and `%` characters. Reserve colons for the `file:` scheme and Windows drives.

A remote URL, network share or empty string raises `invalid_resource`. The diagnostic includes the stage, extension, declaring file, field and a hint. Passing `relative_to=hit.path` and `field="data_file"` points the error at the chapter’s `data_file`. If `relative_to` itself is invalid, the diagnostic points to the callback’s source file. `field` only labels declaration errors and defaults to `resources`.

| Call site | Base for a relative path |
| --- | --- |
| `pre-parse` or a Parser | The current template’s directory. A Parser invoked by `ctx.parse(child)` uses the child’s directory. |
| `post-parse` | The entry directory, `ctx.resource_base`. |
| Explicit `relative_to` | The parent of the declaring **file**. A relative filename uses the callback’s default directory. |

Declaring a file performs no I/O. `typeast.workspace.parse()` fingerprints files after all `post-parse` hooks finish, reading each path once across declarations and AST references. Declarations live in `typeast.dependencies`, separate from the Pandoc AST. Ordinary builds, `inspect pipeline` and CLI `parse -o` skip fingerprinting.

Relative paths follow the workspace on restore. Files inside a temporary Git checkout use paths relative to that revision’s root. Other explicit absolute paths keep pointing to the original files. A failed check issues a warning. The plugin still handles missing inputs. RENDER callbacks cannot add declarations.

## Extension metadata & packaged bilingual help

All decorators accept optional `summary` (shown in `typeast inspect` tables) and `docs` (`importable_package::relative/path.md`, loaded lazily on named lookup):

```python
from typeast import renderer


@renderer.transform(
    "Div.callout", name="callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def format_callout(ctx):
    ...
```

- **Bilingual help**: Place English in `docs/callout.md` and Simplified Chinese in `docs/callout.zh-CN.md` (queried via `--lang zh-CN`, falling back to English if untranslated).
- **Package data**: Include docs, presets, and assets in `pyproject.toml`:

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "presets/**/*.yml", "assets/*"]
```

### Ship a compiled plugin offline {#compiled-plugins}

A wheel can contain Python source. To distribute the [tutorial plugin](./plugin-tutorial#ship-a-preset) without its source, compile the factory and handlers on the build machine. Typeast loads the installed module with the usual factory setting. The target machine needs the matching wheel and its runtime dependencies.

**On the build machine**

Start with a clean copy of the completed tutorial and a C compiler for the target Python. Under `src/demo_notes/` rename `__init__.py` to `plugin.pyx` and `handlers.py` to `handlers.pyx`. This leaves `demo_notes` as a namespace package. Keep `presets/digest.yml`. Set `requires = ["setuptools>=68", "Cython>=3,<4"]` in `[build-system]`. Set `include-package-data = false` under `[tool.setuptools]` and keep the explicit package data list for the preset and any offline help.

Save this as `setup.py` next to the project’s `pyproject.toml`. Keep the decorated functions as Python-visible `def` callbacks. `binding=True` lets them carry declaration attributes and bind to plugin instances.

```python
from Cython.Build import cythonize
from setuptools import Extension, setup

setup(
    ext_modules=cythonize(
        [
            Extension("demo_notes.plugin", ["src/demo_notes/plugin.pyx"]),
            Extension("demo_notes.handlers", ["src/demo_notes/handlers.pyx"]),
        ],
        compiler_directives={"language_level": 3, "binding": True},
        build_dir="build/cython",
    ),
)
```

From the project root, run `uv build --wheel --out-dir wheels` with an empty `wheels/` directory. Inspect the wheel with `python -m zipfile -l path/to/plugin.whl`. Expect the two extension modules (`.pyd` on Windows, `.so` on Linux) and the preset. Exclude `.py`, `.pyc`, `.pyx`, generated C files and debug symbols from the delivery. Distribute the wheel without the source archive. Compiled binaries can still be analyzed. Presets, documentation and strings can be read, so keep secrets out of the package.

**In the offline workspace**

Put the plugin, the tested Typeast version and all runtime dependency wheels in `wheelhouse/` for the target Python ABI, operating system and CPU architecture. In the tutorial workspace, replace the old factory and remove `path = "src"`. Keep the workspace settings, plugin options and `include: demo_notes::presets/digest.yml`.

```toml
[[tool.typeast.plugins]]
factory = "demo_notes.plugin::Plugin"
```

Activate a clean virtual environment and run these commands from the workspace root.

```sh
uv pip install --offline --no-index --find-links wheelhouse --only-binary :all: typeast-demo-notes==0.1.0
uv pip check
typeast inspect renderer transform::guide-note --json
typeast publish manuscript/main.md
```

### Verify the installed plugin {#test-plugin}

First test a small, fictional manuscript with `unittest` and `TemporaryDirectory()`. Set `path = "src"` as in the [plugin tutorial](./plugin-tutorial). Before distributing the plugin, test the installed package too.

1. Run `uv build --wheel` and install the wheel in a clean environment. In a separate workspace, keep the `factory` under `[[tool.typeast.plugins]]` and omit `path` so local source files cannot mask missing package data.
2. Run `typeast inspect renderer transform::callout --json`, then repeat with `--lang zh-CN`. Check that `detail.documentation` contains the English and Chinese text respectively. Missing translations fall back to English.
3. If the plugin ships a [YAML preset](./plugin-tutorial#ship-a-preset), reference a packaged file such as `include: my_plugin::presets/report.yml` and build a document that uses the preset and its assets.
4. If the plugin [declares resources](#snapshot-dependencies) during PARSE, save a [full snapshot](../reference/python-api#restore-parse) and resume rendering in a fresh process. Compare the result with a direct build to catch dependencies on state held in memory by the first process.
