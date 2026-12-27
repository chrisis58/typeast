# Metadata and CLI options

These APIs were introduced during development of `0.2.0a4`. Run the examples with a Typeast build that includes them.

Every parser, renderer, layout and lifecycle hook receives a `Metadata` view at `ctx.meta`. Choose a field by who owns its meaning.

| What the extension needs | Where the author writes it | How to read it |
| --- | --- | --- |
| A title shared by several extensions | `title` | `ctx.meta.get("title")` |
| A label specific to one renderer | `params.renderer.reading-note.label` | `ctx.meta.param("label", "Note")` |
| A theme inherited from an enclosing template | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## Declare a flag

In a `combined` starter, open `src/` and find the renderer in `renderers.py`. This simplified version inserts an ordinary paragraph. The starter also applies a Word style.

```python
from typeast import CliOption, renderer

@renderer("reading-note", cli={
    "--note-label": CliOption("label", metavar="TEXT", help="Default note label"),
})
def render_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    return [heading, *ctx.blocks]
```

Register the function with `engine.register(render_note)` inside `Plugin.install(engine)`. The engine derives the destination from the decorator kind and name. The option key is relative to that destination. Each declaration maps one long option to a single value.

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

With this entry, the first note displays **Review** by default and **Discussion** with either command below. The second always displays **Question**. Removing the private option lets the renderer use the inherited **Notes**.

```sh
typeast publish manuscript/main.md --note-label Discussion
typeast publish manuscript/main.md --set params.renderer.reading-note.label=Discussion
typeast inspect renderers reading-note --json
```

The same build from Python uses a regular mapping.

```python
from typeast.workspace import publish

publish("manuscript/main.md", overrides={
    "params": {"renderer": {"reading-note": {"label": "Discussion"}}},
})
```

## Resolution rules

- The four namespaces are `params.parser.NAME`, `params.renderer.NAME`, `params.layout.NAME` and `params.hook.NAME`. A parser and renderer named `markdown` have independent options. All hook stages share one registry. A template alias uses its resolved parser and renderer names.
- Entry values follow the [workspace merge order](../guide/workspace-and-config). A selected profile overlays the entry, then run overrides apply. Repeated `--set` and declared flags are merged in command-line order. The last assignment to a leaf wins. An omitted flag contributes nothing.
- At a child template or Div, direct local fields override entry defaults for that occurrence. An explicit local `params.<kind>.<name>` overrides the local shorthand. Put typed values in a leading [`.typeast-params` block](../builtins/markdown). Use `provide` when the intention is to pass values down the tree.
- `ctx.meta` is a read-only snapshot of ordinary fields at the current node. Read a nested field with `ctx.meta["author"]["name"]`. Control fields such as `build`, `docx`, `profiles`, `params` and `provide` are excluded. Whole-document hooks see the entry. Edit `ctx.template` in a source hook and `ctx.ast` in an AST hook to affect later stages.
- `param(key, default=None)` and `inject(key, *, default)` accept dotted paths. Missing keys use the fallback. Explicit `null`, `false`, zero and empty values survive. Field and parameter reads return independent values. Injected mappings are read-only and lists become tuples. The same source can inherit different values through different composition paths.
- Explicit `--set` and Python `overrides` values must name a registered extension in the specified category. Typeast checks this before the first source hook. For example, `--set params.renderer.markdwon.label=Note` reports `unknown_renderer` at `params.renderer.markdwon`. A registered renderer or layout can receive defaults before its binding exists. If an explicit override still has no binding after `pre-render`, the build logs a warning and continues. Shared YAML presets and front matter may also hold defaults for extensions absent from the current workspace. All sources must follow the namespace structure.

- A hook option never schedules its owner. An explicit override for an unscheduled hook fails before parsing. Inactive defaults may remain in a shared YAML file. Use `--skip-hook NAME` to remove a hook for one run, including appended publication steps.

### Types and conflicts

The `cli=` argument works on `@parser`, `@renderer`, `@layout` and all six hook decorators. Use `CliOption("style.weight", type=int, choices=(400, 700))` for a nested integer. Supported types are `str` (default), `int`, `float` and `bool`. Booleans take an explicit `true` or `false`. Strings such as `0123456` stay strings. `--set` parses YAML, so quote strings that resemble numbers or booleans inside its value.

A CLI declaration only converts its own flag. Validate domain constraints in the extension for values supplied through YAML or Python as well. Flags are unique across the registry. A duplicate flag or a conflict with a core option prevents registration. Use `typeast publish --help --config pyproject.toml` and `typeast inspect hooks git-review --json` to discover the mappings.

## Select content independently of publication

The built-in `git` input provider opens a revision. The [Git review hook](../builtins/git-review) declares `--diff-base` and `--diff-deletions`. A revision can also be checked or rendered without scheduling review.

```sh
typeast inspect inputs
typeast check manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

For another input source, register a context manager. This example expects a second content tree under `editions/approved/` with the same relative paths for the entry and TOML file.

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

# In Plugin.install(engine)
# engine.register(edition, measure_edition)
```

The selected tree supplies content, its configuration and plugin options. Every factory and local import path must already be enabled on the host. Typeast resolves plugin code and publication paths against the original workspace. Temporary inputs stay open for the duration of the operation.

During `pre-publish`, `ctx.input` describes the active input and `ctx.input.original` describes the host. `ctx.render_bytes` starts an isolated render through `post-render` with the same run overrides and skipped hooks. It writes no files or report and never re-enters publication. Pass a [profile selector](../reference/python-api) to choose a profile using the other entry’s names. `ctx.state` is shared only by repeated invocations of the same pre-publish hook in this build.
