# Lifecycle Hooks, Styles & Packaging

This guide covers all extension decorators, context objects, `StyleSet` dependency management, parameter validation, resource helpers, and packaging bilingual help inside your plugin wheel.

All nine callback contexts expose `ctx.meta`. Read shared fields with `ctx.meta.get("title")`, private defaults with `ctx.meta.param("key")` and inherited values with `ctx.meta.inject("key", default=None)`. See [Metadata and CLI options](./metadata-and-cli) for `CliOption` declarations, input providers and nested rendering.

## Registration basics

Import decorators and context types directly from `typeast`, and register handlers in a single atomic batch inside `Plugin.install(engine)`:

```python
engine.register(
    my_parser,
    my_alias,
    my_renderer,
    my_layout,
    my_hook,
)
```

- Handlers can be functions, bound methods on a plugin instance (to share constructor options), or no-argument renderer classes implementing `render(ctx)`.
- Registration is transactional: if any item in a `engine.register(...)` call has a duplicate name or conflicting style key, nothing in that batch is registered.
- Give extension names, `ctx.state` keys, and `StyleSet` names a stable plugin prefix (e.g. `acme.body`, `acme-check`).
- Keep plugin imports, constructors, and pre-parse/post-parse hooks fast and side-effect free—`typeast inspect` and `typeast check` invoke them.

## Parsers & template aliases

```python
from typeast import parser, template_alias
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)


chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

- `ParserContext` provides `ctx.template`, `ctx.profile`, `ctx.log`, `ctx.report`, `ctx.load_template(source, relative_to=...)`, and `ctx.parse(child)`.
- Child parsers inherit the current template’s `provide`. In a custom parser, `ctx.parse(child, providers=(outer, inner))` adds enclosing maps from outermost to innermost. The child’s own `provide` applies last. Each occurrence has its own scope.
- Return a valid Pandoc JSON dictionary (`pandoc-api-version`, `meta`, `blocks`). Call `typeast.engine.parse_markdown(text, base_dir)` to parse ordinary Markdown.
- `template_alias(name, parser=..., renderer=...)` lets templates select a parser and renderer together with `renderer: chapters`. A conflicting explicit `parser:` declaration fails preflight.

### Parser metadata {#parser-metadata}

Return Pandoc metadata nodes in `meta`. Return an empty mapping when the parser finds no metadata. The following parser supplies a fallback title.

```python
from typeast import parser
from typeast.engine import parse_markdown

@parser("report")
def report(ctx):
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "Field report"})
    return doc
```

The resolved template takes precedence over parser metadata. Missing map keys are filled recursively. An explicit scalar, list, or `null` wins as a whole. A composed child's fields stay on that child. The entry supplies the final document metadata.

AST hooks see ordinary Python values in `ctx.ast["meta"]`. Subsequent extensions read a snapshot through `ctx.meta`. For example, an emphasized title reads as plain text. Typeast retains the original `MetaInlines` and `MetaBlocks` for unchanged values when emitting Pandoc JSON, including for DOCX. Editing or deleting a field in an AST hook changes the output.

Reserve the returned `meta` for document content. Keep Typeast controls such as `build`, `profiles`, `include`, `params`, `provide`, `docx` and handler selection on the template. Returning those keys in Pandoc metadata raises `frozen_entry_config`. Only a source hook may switch the loaded template's parser or renderer.

## Lifecycle hook stages

Decorators use underscores (`@pre_parse`), while YAML `build` queues use hyphens (`build.pre-parse`). Every hook receives one positional `ctx` argument:

| Decorator | YAML queue | Context & contract | Commands |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext` (`template`, `log`, `report`) → return same or new `Template` | `check`, `inspect pipeline`, `render`, `publish` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext` (`ast`, `resource_base`, `log`, `report`, `advance`) → edit assembled AST in place | `check`, `inspect pipeline`, `render`, `publish` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext` (`ast`, `resource_base`, `log`, `report`, `advance`) → prepare AST/resources in place | `render`, `publish` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext` (`data`, `log`, `report`) → return DOCX `bytes` | `render`, `publish` |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → return DOCX `bytes`, edit `ctx.document` in place, or return a Word layout callback | `publish` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext` (`workspace`, `profile`, `docx`, `build_report`, `log`, `report`) → return `None` or `PostPublishResult` | `publish` |

### Entry configuration and hook edits

At load time Typeast selects the profile, output options and hook queues. `pre-parse` can return a new `Template` with a different body, parser, renderer or content parameters. Use the `Template.parser` and `Template.renderer` attributes for structural choices. Parsers and AST hooks can edit content metadata, including `provide` and `docx`.

Keep the remaining `build` values intact when replacing metadata. Changing them, adding consumed queues, or restoring `profiles` or `include` in an extension raises `frozen_entry_config`. The error identifies the callback and field. Put these choices in the entry or a profile before building.

### Validation at extension boundaries {#ast-validation}

Typeast checks each parser result, the document after every `post-parse` and `pre-render` hook, and each renderer's block list before passing it to the next consumer. Use a Pandoc API version array, a metadata mapping and a list of tagged blocks. Keep attribute triples, link targets and nested block lists intact. Pandoc handles the remaining document semantics.

Edit `ctx.ast` in place and return `None` from AST hooks. A failure stops the current build. A [structured diagnostic](../reference/cli#extension-diagnostics) identifies the innermost failing extension, source and field, even when a parser calls another parser. In Python, catch `typeast.engine.DiagnosticError` and call `error.as_dict()` to read the same fields.

Layout declarations run `writes`, `validate` and `style_keys` inside the layout's own boundary. If a hook adds a layout and a declaration callback fails, the diagnostic names the layout. Parameter checks use the `parameter-check` stage. Opening and closing an input provider use `input`. Nested calls keep the innermost diagnostic.

### Deferred edits and checks {#deferred-rendering}

Use `ctx.defer(callback)` for work that depends on the whole document, such as resolving references across chapters. Register a zero-argument callback during a renderer invocation. Children render before their parents. Once every renderer has returned, callbacks run in registration order. They can finish existing nodes in place. Registering another callback at that point raises an error.

An exception stops the queue immediately. The diagnostic includes `stage="defer"`, the registering renderer's name and its source. After the queue finishes, Typeast checks the final AST and image targets once before returning Pandoc JSON or generating DOCX. If several renderer invocations contributed edits, a final validation failure identifies the field and entry with `extension` set to `null`. The [execution trace](../reference/build-report) shows which renderers registered callbacks.

### Editing top-level bindings in AST hooks

`ctx.ast["blocks"]` contains Pandoc blocks including Div bindings and `.typeast-params` blocks. Use `edit_bindings` to inspect or edit top-level bindings during `post-parse` or `pre-render`.

The implicit `Plugin.prepare_markdown(parts, engine)` callback has been removed. Move the transformation into a named `@post_parse` hook, register it in `install` and select it in the source entry or `defaults.yml`. For example, a plugin can normalize labels on top-level note bindings.

```python
from typeast import edit_bindings, post_parse


@post_parse("trim-labels")
def trim_labels(ctx):
    with edit_bindings(ctx) as bindings:
        for renderer_name, params, blocks in bindings:
            if renderer_name == "reading-note" and isinstance(params.get("label"), str):
                params["label"] = params["label"].strip()


class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(trim_labels)
```

```yaml
build:
  post-parse: [trim-labels]
```

To try it in a `combined` workspace, put the following Div at the top level of the entry. The quoted YAML value preserves the spaces for the hook. Markdown export preserves the spaces. When you render the entry, `post-parse` trims the label to `Check`.

````md
::: {renderer="reading-note"}

```{.yaml .typeast-params}
label: "  Check  "
```

Text
:::
````

Normal context exit writes changes back. Edit deeply nested Div bindings directly via `ctx.ast["blocks"]`, and avoid mutating the same field through both views in one step.

## Style sets & automatic registration

Define styles with `StyleSpec` and group them into a named `StyleSet`:

```python
from typeast import StyleSet, StyleSpec, renderer

BODY = StyleSpec(
    "Example Body",
    kind="paragraph",
    display_name="Sample body",
    options={"size-pt": 12, "line-spacing-pt": 20},
)
BODY_STYLES = StyleSet("example.body", styles=(BODY,))


@renderer("example", styles=(BODY_STYLES,))
def render_example(ctx):
    return [BODY.wrap(ctx.blocks)]
```

Rules:

- **Automatic dependency collection**: Registering `render_example` automatically registers `BODY_STYLES` and activates it whenever `example` (or an alias targeting it) is retained after expansion.
- **Global scope**: Passing `BODY_STYLES` directly to `engine.register(BODY_STYLES)` activates it globally across the entire document.
- **Shared instances**: Import the exact same `StyleSet` / `StyleSpec` object across modules; distinct objects with colliding set names or Word style keys fail registration.
- **Explicit YAML override activation**: Any explicit entry `docx.styles.<key>` or header style selection automatically activates all registered style sets containing that key, even if the owning renderer never runs.
- **Runtime lookup**: Inside renderers and layouts, read resolved styles via `ctx.styles[key]` and display names via `ctx.styles.display_name(key)` (accepts a key string or `StyleSpec`).
- **Precedence**: Python `StyleSpec` defaults < workspace `defaults` < entry `include`s < entry `docx.styles`.

## Parameter validation & resource helpers

### Custom parameter validators

Register a cross-entry parameter validator in `install(engine)`:

```python
def validate_params(name, params, path, *, renderers):
    if params.get("strict") and "my-bibliography" not in renderers:
        raise ValueError(f"{path}: strict mode requires my-bibliography")


engine.register_parameter_check(validate_params)
```

- `renderers` contains all renderer names retained in the entry during entry validation (empty when validating an isolated binding or removed intermediate template).
- Raise `ValueError` for conflicts. Apply the same validation rules to working trees and Git snapshots.

### Assets & Pandoc image targets

```python
from typeast import image_target, resource_path

LOGO = resource_path(__file__, "assets/logo.png")
user_file = resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [image_target(LOGO), ""]]}
```

- Resolve packaged plugin assets against `__file__` and author-supplied files against `ctx.path`.
- `expand()` and AST hooks keep local image paths relative to the entry. Before renderer dispatch, Typeast resolves local images in the body to encoded absolute paths, preserving queries and fragments. This applies to every renderer. Remote URLs and data URIs stay unchanged.
- Any Pandoc `Image` node constructed by a renderer must encode its absolute local path with `image_target(path)`.

## Extension metadata & packaged bilingual help

All decorators (`@parser`, `@renderer`, `@layout`, `template_alias`, and all six hook decorators) accept optional `summary` and `docs` arguments:

```python
@renderer(
    "callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def render_callout(ctx):
    ...
```

- `summary`: Single-line summary shown in `typeast inspect` tables (defaults to the first line of the callback docstring).
- `docs`: Package resource reference (`importable_package::relative/path.md`) read on demand via `importlib.resources` when a user runs `typeast inspect <category> <name>`.
- **Bilingual help**: Place English in `docs/callout.md` and Simplified Chinese in `docs/callout.zh-CN.md`. Users query Chinese with `--lang zh-CN` (falls back to the declared resource if untranslated).
- **Package data**: Include Markdown and asset files in `pyproject.toml`:

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "assets/*"]
```

Always test your built wheel (`uv build --wheel`) in a separate virtual environment and run `typeast inspect renderers <name> --json` to verify `detail.documentation`—editable installs can mask missing package data!
