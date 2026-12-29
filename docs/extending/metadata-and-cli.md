# Metadata & CLI Options

Every parser, rule and hook receives a read-only `Metadata` view at `ctx.meta`. Choose the location according to who owns the value.

| What the extension needs | Where the author writes it | How the extension reads it |
| --- | --- | --- |
| Document content shared by extensions | `title` | `ctx.meta.get("title")` |
| Private setting for one extension | `params.transform.reading-note.label` | `ctx.meta.param("label", "Note")` |
| Setting inherited from an enclosing scope | `provide.theme.ink` | `ctx.meta.inject("theme.ink", default="black")` |

## Declare a typed CLI flag (`CliOption`)

Supply `cli={...}` to a parser, Transform, Write, Layout or hook decorator. Each long option writes to the extension’s private `params` namespace.

```python
from typeast import CliOption, renderer


@renderer.transform(
    "Div.reading-note", name="reading-note", when="leave",
    cli={"--note-label": CliOption("label", metavar="TEXT", help="Default note label")},
)
def label_note(ctx):
    fallback = ctx.meta.inject("reading.label", default="Note")
    label = ctx.meta.param("label", fallback)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"{ctx.path}: expected a nonempty label")
    heading = {"t": "Para", "c": [{"t": "Str", "c": label.strip()}]}
    ctx.node["c"][1].insert(0, heading)
```

Register `label_note` via `engine.register(label_note)` inside `Plugin.install(engine)`. Each `CliOption` maps one long flag to a relative key under `params.<kind>.<name>`:

```markdown
---
title: Reading log
params:
  transform:
    reading-note:
      label: Review
provide:
  reading:
    label: Notes
---

::: {.reading-note}
Summarize the argument.
:::

::: {.reading-note label="Question"}
Which assumptions changed?
:::
```

With this entry, the first note displays **Review** by default—or **Discussion** with either command below—while the second always displays **Question**. Removing the private `params` entry falls back to the inherited **Notes**:

```sh
typeast publish manuscript/main.md --note-label Discussion
typeast publish manuscript/main.md --set params.transform.reading-note.label=Discussion
typeast inspect renderer transform::reading-note --json
```

From Python, pass the same structure in `overrides`:

```python
from typeast.workspace import publish

publish(
    "manuscript/main.md",
    overrides={"params": {"transform": {"reading-note": {"label": "Discussion"}}}},
)
```

## Resolution rules

### Namespaces & precedence {#rule-names}

- Use `params.parser.NAME`, `params.transform.NAME`, `params.write.NAME`, `params.layout.NAME` or `params.hook.NAME`. Each rule stage has its own namespace. The six hook stages share one.
- A rule defaults to its function name. Two plugins using the same `name` in one stage trigger `duplicate_rule` even with different CLI flags. Choose a distinct name such as `name="guide-note"`.
- `transform::reading-note` identifies the Renderer in queries and JSON. Keep `name="reading-note"` on the decorator and `params.transform.reading-note.label` in YAML and `--set`.
- **Merge order**: Entry config follows [workspace precedence](../guide/workspace-and-config#configuration-precedence). Repeated `--set` and extension flags apply in command-line order (last leaf wins; omitted flags write nothing).
- **Local overrides** apply to the current occurrence. Child metadata and Div attributes override entry defaults. Local `params.<kind>.<name>` takes precedence over shorthand. Use a leading [`.typeast-params` block](../builtins/composable-markdown) for typed values.

### Reading `ctx.meta`

- `ctx.meta` is a read-only snapshot of ordinary fields (`ctx.meta["author"]["name"]`), excluding control keys (`build`, `docx`, `profiles`, `params`, `provide`). Whole-document hooks see the entry; edit `ctx.template` in `@hook.pre_parse` or `ctx.ast` in AST hooks to propagate changes downstream.
- `param(key, default=None)` and `inject(key, *, default)` accept dotted paths, fall back only on missing keys, and preserve explicit `null`, `false`, `0`, and `""`. Injected mappings are read-only and lists become tuples.

### Validation & hook scheduling

- Explicit `--set` or Python `overrides` must target registered names. For example, `params.transform.missing.label` fails with `unknown_transform` if no such rule exists. An unmatched registered rule produces a warning for an explicit override. Shared YAML presets may include defaults for other workspaces.
- **Flags never schedule hooks**: Passing an option for an unscheduled hook fails before parsing; use `--skip-hook NAME` to remove a hook for one run.

### Types & flag conflicts

`CliOption` supports `str` (default, preserving leading zeros like `"0123456"`), `int`, `float`, and `bool` (explicit `true`/`false`), plus `choices=(...)` and dotted keys like `CliOption("style.weight", type=int, choices=(400, 700))`.

- Always validate domain constraints inside the extension as well, since YAML and Python callers bypass CLI conversion.
- Flag names must be globally unique across all extensions and core options. Discover active flags via `typeast publish --help --config pyproject.toml` or `typeast inspect <category> <name> --json`.

## Document input providers (`@input_provider`)

Input selection (`--input PROVIDER:SELECTOR`) is decoupled from publication hooks. For example, the built-in `git` input provider lets you inspect, parse, render, or compare any commit independently of [`git-review`](../builtins/git-review).

```sh
typeast inspect inputs
typeast parse manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

Register a custom context manager with `@input_provider` to support additional content sources (e.g. archived editions):

```python
from contextlib import contextmanager
from typeast import BuildInput, hook, input_provider


@input_provider("edition")
@contextmanager
def edition(original: BuildInput, selector: str):
    if selector != "approved":
        raise ValueError("Unknown edition")
    root = original.root / "editions" / selector
    yield original.relocate(root, provider="edition", identity=selector)


@hook.pre_publish("measure-edition", read_only=True)
def measure_edition(ctx):
    previous = ctx.render_bytes(input="edition:approved", profile=ctx.profile, role="reference")
    ctx.report["previous_bytes"] = len(previous)
    return ctx.data

# In Plugin.install(engine):
# engine.register(edition, measure_edition)
```

[Restoring a parsed document](../reference/python-api#restore-parse) reopens the provider using the original selector. When a name can move, pass a pinned `selector=` to `original.relocate(...)`. For example, Git resolves `HEAD` to a commit and supplies that commit as both `identity` and `selector`. The workspace checks the returned identity before rendering and raises `input_mismatch` if it changed. Selectors and identities may be saved in JSON. Use stable, non-secret identifiers.

Key guarantees:

- The relocated tree supplies content, config, and plugin options, while plugin code and publication paths always resolve against the trusted host workspace (`ctx.input.original`).
- During `pre-publish`, `ctx.render_bytes(...)` runs an isolated render through `post-render` (inheriting overrides and skipped hooks, writing no files or reports, never re-entering publication). Pass a [profile selector](../reference/python-api#workspace-parse) if the other revision may define different profile names.
- In `ctx.render_bytes(...)`, use the optional nonempty string `role` to describe why the hook reads that input. On failure the workspace supplies the [provider, revision and path](../reference/build-report#input-diagnostics) and preserves the inner stage and extension. This example adds `input.role = "reference"`. The built-in `git-review` hook uses `"baseline"`.
