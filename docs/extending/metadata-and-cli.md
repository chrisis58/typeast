# Metadata & CLI Options

Every parser, renderer, layout, and lifecycle hook receives a read-only `Metadata` view at `ctx.meta`. Choose the right bucket based on who owns the value:

| What the extension needs | Where the author writes it | How the extension reads it |
| --- | --- | --- |
| Document content shared by extensions | `title` | `ctx.meta.get("title")` |
| Private setting for one extension | `params.renderer.reading-note.label` | `ctx.meta.param("label", "Note")` |
| Setting inherited from an enclosing scope | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## Declare a typed CLI flag (`CliOption`)

Attach `cli={...}` to any `@parser`, `@renderer`, `@layout`, or hook decorator to expose ergonomic long flags that write straight into that extension's `params` namespace:

```python
from typeast import CliOption, renderer


@renderer(
    "reading-note",
    cli={"--note-label": CliOption("label", metavar="TEXT", help="Default note label")},
)
def render_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    return [heading, *ctx.blocks]
```

Register `render_note` via `engine.register(render_note)` inside `Plugin.install(engine)`. Each `CliOption` maps one long flag to a relative key under `params.<kind>.<name>`:

```markdown
---
title: Reading log
params:
  renderer:
    reading-note:
      label: Review
provide:
  reading:
    label: Notes
---

::: {renderer="reading-note"}
Summarize the argument.
:::

::: {renderer="reading-note" label="Question"}
Which assumptions changed?
:::
```

With this entry, the first note displays **Review** by default—or **Discussion** with either command below—while the second always displays **Question**. Removing the private `params` entry falls back to the inherited **Notes**:

```sh
typeast publish manuscript/main.md --note-label Discussion
typeast publish manuscript/main.md --set params.renderer.reading-note.label=Discussion
typeast inspect renderers reading-note --json
```

From Python, pass the same structure in `overrides`:

```python
from typeast.workspace import publish

publish(
    "manuscript/main.md",
    overrides={"params": {"renderer": {"reading-note": {"label": "Discussion"}}}},
)
```

## Resolution rules

### Namespaces & precedence

- **Four namespaces**: `params.parser.NAME`, `params.renderer.NAME`, `params.layout.NAME`, and `params.hook.NAME`. A parser and renderer sharing a name (like `markdown`) stay independent; all six hook stages share one namespace; template aliases use their resolved target names.
- **Merge order**: Entry config follows [workspace precedence](../guide/workspace-and-config#configuration-precedence). Repeated `--set` and extension flags apply in command-line order (last leaf wins; omitted flags write nothing).
- **Local bindings**: On a child template or Div, direct local attributes override entry defaults for that instance; an explicit local `params.<kind>.<name>` overrides the local shorthand. Put non-string types in a leading [`.typeast-params` block](../builtins/markdown).

### Reading `ctx.meta`

- `ctx.meta` is a read-only snapshot of ordinary fields (`ctx.meta["author"]["name"]`), excluding control keys (`build`, `docx`, `profiles`, `params`, `provide`). Whole-document hooks see the entry; edit `ctx.template` in `@pre_parse` or `ctx.ast` in AST hooks to propagate changes downstream.
- `param(key, default=None)` and `inject(key, *, default)` accept dotted paths, fall back only on missing keys, and preserve explicit `null`, `false`, `0`, and `""`. Injected mappings are read-only and lists become tuples.

### Validation & hook scheduling

- **Strict override checks**: Explicit `--set` or Python `overrides` must target a registered extension (e.g. a typo like `params.renderer.markdwon` fails early with `unknown_renderer`). If an overridden renderer/layout is still unbound after `pre-render`, Typeast logs a warning and continues. Shared YAML presets may safely retain defaults for extensions absent from the current workspace.
- **Flags never schedule hooks**: Passing an option for an unscheduled hook fails before parsing; use `--skip-hook NAME` to remove a hook for one run.

### Types & flag conflicts

`CliOption` supports `str` (default, preserving leading zeros like `"0123456"`), `int`, `float`, and `bool` (explicit `true`/`false`), plus `choices=(...)` and dotted keys like `CliOption("style.weight", type=int, choices=(400, 700))`.

- Always validate domain constraints inside the extension as well, since YAML and Python callers bypass CLI conversion.
- Flag names must be globally unique across all extensions and core options. Discover active flags via `typeast publish --help --config pyproject.toml` or `typeast inspect <category> <name> --json`.

## Document input providers (`@input_provider`)

Input selection (`--input PROVIDER:SELECTOR`) is decoupled from publication hooks. For example, the built-in `git` input provider lets you inspect, check, render, or compare any commit—independently of [`git-review`](../builtins/git-review):

```sh
typeast inspect inputs
typeast check manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

Register a custom context manager with `@input_provider` to support additional content sources (e.g. archived editions):

```python
from contextlib import contextmanager
from typeast import BuildInput, input_provider, pre_publish


@input_provider("edition")
@contextmanager
def edition(original: BuildInput, selector: str):
    if selector != "approved":
        raise ValueError("Unknown edition")
    root = original.root / "editions" / selector
    yield original.relocate(root, provider="edition", identity=selector)


@pre_publish("measure-edition", read_only=True)
def measure_edition(ctx):
    previous = ctx.render_bytes(input="edition:approved", profile=ctx.profile)
    ctx.report["previous_bytes"] = len(previous)
    return ctx.data

# In Plugin.install(engine):
# engine.register(edition, measure_edition)
```

Key guarantees:

- The relocated tree supplies content, config, and plugin options, while plugin code and publication paths always resolve against the trusted host workspace (`ctx.input.original`).
- During `pre-publish`, `ctx.render_bytes(...)` runs an isolated render through `post-render` (inheriting overrides and skipped hooks, writing no files or reports, never re-entering publication). Pass a [profile selector](../reference/python-api#workspace-expansion) if the other revision may define different profile names.
