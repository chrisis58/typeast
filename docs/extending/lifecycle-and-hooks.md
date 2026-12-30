# Lifecycle Hooks, Styles & Packaging

This guide covers registration, parsers, lifecycle hooks, styles and help resources. See [Renderer](./renderer) for Transform, Write and Layout.

Every callback context exposes `ctx.meta` (`get`, `param`, `inject`). See [Metadata & CLI Options](./metadata-and-cli) for CLI flags, providers and nested scopes.

## Registration basics

Load the plugin through `[[tool.typeast.plugins]]`. Use `from typeast import hook, renderer` for lifecycle callbacks and selector rules. Register the decorated functions together in `Plugin.install(engine)`. The [decorator reference](../reference/python-api#decorators) lists each entry point.

```python
engine.register(my_parser, my_transform, my_write, my_layout, my_hook)
```

- Decorate a function or a bound method. Use the plugin constructor for shared settings.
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

- Set `parser: chapter-list` in the entry. `ParserContext` provides `template`, `profile`, `log`, `report`, `load_template(source, relative_to=...)` and `parse(child, providers=...)`. Return a Pandoc JSON document.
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
| `@hook.pre_parse(name)` | `build.pre-parse` | `PreParseContext` (`template`, `log`, `report`) → return same or new `Template` | `parse`, `inspect pipeline`, `render`, `publish` |
| `@hook.post_parse(name)` | `build.post-parse` | `PostParseContext` (`ast`, `resource_base`, `sources`, `select`, `log`, `report`, `advance`) → edit AST in place | `parse`, `inspect pipeline`, `render`, `publish` |
| `@hook.pre_render(name)` | `build.pre-render` | `PreRenderContext` (`ast`, `resource_base`, `sources`, `select`, `log`, `report`, `advance`) → prepare AST/resources in place | `inspect pipeline --final`, `render`, `publish` |
| `@hook.post_render(name)` | `build.post-render` | `PostRenderContext` (`data`, `log`, `report`) → return DOCX `bytes` | `render`, `publish` |
| `@hook.pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → return DOCX `bytes`, edit `ctx.document`, or return Word layout callback | `publish` |
| `@hook.post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext` (`workspace`, `profile`, `docx`, `build_report`, `log`, `report`) → return `None` or `PostPublishResult` | `publish` |

The entry controls the queues. `pre-parse` runs on the entry before composition. The parser can load each child with its own metadata and parser, but the child’s queues do not run. `post-parse` and `pre-render` receive the assembled document. Repeating a hook name can invoke it more than once. See [queue merging and skips](../guide/workspace-and-config#build-profiles).

### Frozen entry configuration

LOAD freezes the profile, output settings and hook queues. A `pre-parse` hook can return a new `Template` and set `Template.parser`. AST hooks can edit the title, body and other document fields. Keep the remaining `build` values intact, including the contents of queue lists. Do not put `profiles`, `include`, `parser` or `renderer` back into the entry parameters. Once a parser starts, it must preserve `Template.path` and `Template.parser`. Violations raise `frozen_entry_config`. The same check applies when [saving or rendering a parsed document](../reference/python-api#restore-parse).

### Source metadata in AST hooks {#phase-example}

Use `ctx.select("Div.note")` to select nodes in the whole tree. Use `ctx.sources` for per-occurrence source data in `post-parse` or `pre-render`.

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

Register both functions and queue each at its declared stage. `ctx.report` is reserved for reporting. Only use values in document metadata that you are willing to share with Pandoc. See the [phase data principle](../guide/what-is-typeast#phase-data).

### Validation at extension boundaries {#ast-validation}

Typeast checks the parser result, the AST after each AST hook, Transform replacements and the final document after deferred work.

- AST hooks must mutate `ctx.ast` in place and return `None`.
- Keep the Pandoc API version array, metadata mapping, tagged block lists, attribute triples, and link targets structurally valid.
- [Structured diagnostics](../reference/cli#extension-diagnostics) identify the failing stage and extension. When available, they also include the source path and field.

### Deferred edits and checks {#deferred-rendering}

In a Transform rule, schedule a zero-argument callback with `ctx.defer(callback)` for cross-chapter references. Callbacks run in registration order after traversal and before final AST validation and Write matching.

- Registering a new callback inside a deferred callback is an error.
- A callback still runs after its node is replaced. Its captured `ctx.local` belongs to the original node. See [node lifetime](./renderer#node-lifetime) for moves, copies and removal.
- A failure reports `stage="defer"` and the registering rule. The registration path is the fallback when the callback supplies no location. See `engine.trace.rules` and the [build report](../reference/build-report).

#### Where a deferred error came from {#rule-origin}

Typeast adds the matched rule, selector, node and source path to errors in Transform, Write and Layout. A deferred callback inherits the Transform match that registered it. The engine keeps the [execution details](../reference/build-report#rule-origin) even if the node is later removed.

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

## Style sets & automatic registration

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

### Assets & Pandoc image targets

```python
from typeast import toolkit

LOGO = toolkit.resource_path(__file__, "assets/logo.png")
user_file = toolkit.resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [toolkit.image_target(LOGO), ""]]}
```

- Resolve packaged plugin assets against `__file__` and author files against `ctx.path`.
- Before Transform, Typeast resolves local body images to encoded absolute paths. Queries, fragments, remote URLs and data URIs are preserved.
- Use `toolkit.image_target(path)` for local images created by a rule.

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

Build and install the wheel in an isolated environment. Check `detail.documentation` in `typeast inspect renderer transform::callout --json` to catch missing package data.
