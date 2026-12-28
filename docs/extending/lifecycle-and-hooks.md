# Lifecycle Hooks, Styles & Packaging

This guide covers extension registration, parsers and section ownership, all six hook stages, boundary validation, `StyleSet` dependency management, and packaging bilingual help inside your plugin wheel.

Every callback context exposes `ctx.meta` (`get`, `param`, `inject`). See [Metadata & CLI Options](./metadata-and-cli) for `CliOption` flags, input providers, and nested rendering.

## Registration basics

Import decorators and context types from top-level `typeast`, and register everything in one atomic batch inside `Plugin.install(engine)`:

```python
engine.register(
    my_parser,
    my_alias,
    my_renderer,
    my_layout,
    my_hook,
)
```

- Handlers may be functions, bound plugin methods (sharing constructor options), or no-argument renderer classes implementing `render(ctx)`.
- Registration is transactional: any duplicate name or colliding style key rolls back the entire batch.
- Prefix extension names, `ctx.state` keys, and `StyleSet` names with your plugin namespace (e.g. `acme.body`, `acme-check`).
- Keep imports, plugin constructors, and `pre-parse` / `post-parse` hooks fast and side-effect free—`typeast inspect` and `typeast check` invoke them.

## Parsers, template aliases & renderer sections

```python
from typeast import parser, template_alias
from typeast.builtins import assemble


@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)


chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

- **`ParserContext`** exposes `ctx.template`, `ctx.profile`, `ctx.log`, `ctx.report`, `ctx.load_template(source, relative_to=...)`, and `ctx.parse(child, providers=...)`. Return a valid Pandoc JSON dictionary (use `typeast.engine.parse_markdown(text, base_dir)` for Markdown).
- **`template_alias(name, parser=..., renderer=...)`** lets templates pick a parser and renderer together with `renderer: chapters` (conflicting explicit `parser:` fails preflight).
- **Renderer section ownership**: `@renderer("chapter", section=True, page_break="all")` owns a logical Word section covering all descendants (`page_break` accepts `"before"`, `"after"`, `"all"`, or `"none"`). Uncovered leaves receive continuous sections; ordinary containers have `ctx.section is None`. Embedded instances can pass `render-disable-section=true` to opt out of explicit section isolation and implicit breaks; consecutive breaks merge automatically.

### Parser metadata {#parser-metadata}

Parsers can return Pandoc metadata nodes in `meta` to supply fallback content fields (such as a default title):

```python
from typeast import parser
from typeast.engine import parse_markdown


@parser("report")
def report(ctx):
    doc = parse_markdown(ctx.template.body, ctx.template.path.parent)
    doc["meta"].setdefault("title", {"t": "MetaString", "c": "Field report"})
    return doc
```

- Resolved template fields take precedence; parser metadata fills only missing keys recursively (an explicit `null` blocks fallback). Unchanged `MetaInlines` / `MetaBlocks` stay rich when emitting Pandoc JSON or DOCX, while AST hooks and `ctx.meta` read ordinary Python values.
- Keep Typeast control keys (`build`, `profiles`, `include`, `params`, `provide`, `docx`, handler selectors) on the template—returning them in parser `meta` raises `frozen_entry_config`.

## Lifecycle hook stages

Decorators use underscores (`@pre_parse`), while YAML `build` queues use hyphens (`build.pre-parse`). Every hook receives one positional `ctx` argument:

| Decorator | YAML queue | Context & contract | Commands |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext` (`template`, `log`, `report`) → return same or new `Template` | `check`, `inspect pipeline`, `render`, `publish` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext` (`ast`, `resource_base`, `log`, `report`, `advance`) → edit AST in place | `check`, `inspect pipeline`, `render`, `publish` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext` (`ast`, `resource_base`, `log`, `report`, `advance`) → prepare AST/resources in place | `render`, `publish` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext` (`data`, `log`, `report`) → return DOCX `bytes` | `render`, `publish` |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → return DOCX `bytes`, edit `ctx.document`, or return Word layout callback | `publish` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext` (`workspace`, `profile`, `docx`, `build_report`, `log`, `report`) → return `None` or `PostPublishResult` | `publish` |

### Frozen entry configuration

Typeast resolves profiles, output paths, and hook queues at load time. `@pre_parse` may return a new `Template` (using `Template.parser` / `Template.renderer` for handler switches), and parsers/AST hooks may edit content metadata including `provide` and `docx`. Mutating reserved `build` settings, adding consumed queues, or restoring `profiles`/`include` raises `frozen_entry_config` pointing to the offending callback and field.

### Editing top-level bindings in AST hooks

Use `edit_bindings(ctx)` inside `@post_parse` or `@pre_render` to inspect or normalize top-level Div bindings cleanly:

```python
from typeast import edit_bindings, post_parse


@post_parse("trim-labels")
def trim_labels(ctx):
    with edit_bindings(ctx) as bindings:
        for renderer_name, params, blocks in bindings:
            if renderer_name == "reading-note" and isinstance(params.get("label"), str):
                params["label"] = params["label"].strip()
```

Changes write back on normal context exit. For deeply nested Div bindings, edit `ctx.ast["blocks"]` directly (avoid mutating the same field through both views in one step).

### Validation at extension boundaries {#ast-validation}

Typeast validates every parser document, post-hook AST (`post-parse` and `pre-render`), and renderer block list before handing data to the next consumer:

- AST hooks must mutate `ctx.ast` in place and return `None`.
- Keep the Pandoc API version array, metadata mapping, tagged block lists, attribute triples, and link targets structurally valid.
- Any boundary violation stops the build with a [structured diagnostic](../reference/cli#extension-diagnostics) naming the innermost `stage`, `extension`, `path`, and `field` (including `layout` declaration callbacks `writes`/`validate`/`style_keys`, `parameter-check`, and `input` providers). In Python, catch `typeast.DiagnosticError` and call `error.as_dict()`.

### Deferred edits and checks {#deferred-rendering}

For cross-chapter work that needs the full rendered tree, register a zero-argument callback with `ctx.defer(callback)` during a renderer call. After all renderers return (bottom-up), Typeast executes deferred callbacks in registration order to finish nodes in place, then validates the final AST and image targets once.

- Registering a new callback inside a deferred callback is an error.
- Exceptions report `stage="defer"` with the registering renderer and source; execution counts and errors are recorded in the [build report](../reference/build-report) and `engine.trace.renderers`.

## Style sets & automatic registration

Define Word styles with `StyleSpec` and group them into a named `StyleSet`:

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

- **Automatic activation**: Registering `render_example` registers `BODY_STYLES` and activates it whenever `example` (or an alias) is used; pass `engine.register(BODY_STYLES)` directly for global scope.
- **Explicit YAML activation**: Overriding `docx.styles.<key>` or choosing a header style in YAML activates all registered style sets containing that key automatically.
- **Shared instances & lookup**: Reuse the same `StyleSet`/`StyleSpec` objects across modules (duplicate names/keys fail registration). Read resolved styles via `ctx.styles[key]` and display names via `ctx.styles.display_name(key)`.
- **Precedence**: Python `StyleSpec` defaults < workspace `defaults` < entry `include`s < entry `docx.styles`.

## Parameter validation & resource helpers

### Custom parameter validators

```python
def validate_params(name, params, path, *, renderers):
    if params.get("strict") and "my-bibliography" not in renderers:
        raise ValueError(f"{path}: strict mode requires my-bibliography")


engine.register_parameter_check(validate_params)
```

`renderers` lists all renderer names retained in the entry (empty when checking isolated bindings). Raise `ValueError` for conflicts.

### Assets & Pandoc image targets

```python
from typeast import image_target, resource_path

LOGO = resource_path(__file__, "assets/logo.png")
user_file = resource_path(ctx.path, value)
pandoc_image = {"t": "Image", "c": [["", [], []], [], [image_target(LOGO), ""]]}
```

- Resolve packaged plugin assets against `__file__` and author files against `ctx.path`.
- Before renderer dispatch, Typeast automatically resolves local body image paths to encoded absolute paths (preserving queries, fragments, remote URLs, and data URIs).
- Encode any local path in a renderer-constructed Pandoc `Image` node with `image_target(path)`.

## Extension metadata & packaged bilingual help

All decorators accept optional `summary` (shown in `typeast inspect` tables) and `docs` (`importable_package::relative/path.md`, loaded lazily on named lookup):

```python
@renderer(
    "callout",
    summary="Format a note as a styled callout.",
    docs="my_plugin::docs/callout.md",
)
def render_callout(ctx):
    ...
```

- **Bilingual help**: Place English in `docs/callout.md` and Simplified Chinese in `docs/callout.zh-CN.md` (queried via `--lang zh-CN`, falling back to English if untranslated).
- **Package data**: Include docs, presets, and assets in `pyproject.toml`:

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md", "presets/**/*.yml", "assets/*"]
```

Always build a wheel (`uv build --wheel`), install it in a clean environment, and check `typeast inspect renderers <name> --json` (`detail.documentation`)—editable installs can mask missing package data.
