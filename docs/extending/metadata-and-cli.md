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

Register `label_note` with `engine.register(label_note)` in `Plugin.install(engine)`. The `plugin` and `combined` starters already register `add_label` under the same name and flag. To try this version, replace that registration and keep the other callbacks. This example accepts only nonempty strings.

Here `CliOption("label")` maps `--note-label` to `params.transform.reading-note.label`. Try these settings and two notes in `manuscript/main.md`.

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

The first note displays **Review** by default. Either `publish` command changes it to **Discussion**. The second keeps its local **Question** label. Remove `params` and omit command-line overrides to see the first note inherit **Notes**.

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
- The entry follows [workspace precedence](../guide/workspace-and-config#configuration-precedence). `--set` and extension flags apply in command-line order. The last value for a leaf wins. Omitted flags write nothing.
- **Local overrides** apply to the current occurrence. Child metadata and Div attributes override entry defaults. Local `params.<kind>.<name>` takes precedence over shorthand. Use a leading [`.typeast-params` block](../builtins/composable-markdown) for typed values.

### Reading `ctx.meta`

- `ctx.meta` is a read-only snapshot of ordinary fields such as `ctx.meta["author"]["name"]`. It excludes `build`, `classes`, `docx`, `include`, `params`, `parser`, `profiles`, `provide` and `typeast`. Whole-document hooks see the entry. To pass edits downstream, return a `Template` from `@hook.pre_parse` or edit `ctx.ast` in an AST hook.
- `param(key, default=None)` and `inject(key, *, default)` accept dotted paths, fall back only on missing keys, and preserve explicit `null`, `false`, `0`, and `""`. Injected mappings are read-only and lists become tuples.

### Validation & hook scheduling

- Explicit `--set` or Python `overrides` must target registered names. For example, `params.transform.missing.label` fails with `unknown_transform` if no such rule exists. RENDER logs an unused override if the registered Renderer is never selected. A plain `parse` stops before this check. Shared YAML presets may include defaults for other workspaces.
- A hook parameter does not schedule the hook. Use the entry queue or override it with `--set`. An explicit parameter for an unscheduled hook raises `inactive_hook` before parsing, including when `--skip-hook NAME` removes its owner.

### Types & flag conflicts

`CliOption` supports `str` (default, preserving leading zeros like `"0123456"`), `int`, `float`, and `bool` (explicit `true`/`false`), plus `choices=(...)` and dotted keys like `CliOption("style.weight", type=int, choices=(400, 700))`.

- Long flags match `--[a-z][a-z0-9-]*`. A `bool` requires a value (`true` or `false`, case-insensitive). Floats must be finite. Each choice must have the declared type. Invalid CLI values raise `invalid_option`.
- Always validate domain constraints inside the extension as well, since YAML and Python callers bypass CLI conversion.
- Flag names must be globally unique across all extensions and core options. Discover active flags via `typeast publish --help --config pyproject.toml` or `typeast inspect <category> <name> --json`.

## Document input providers (`@input_provider`)

Choose a revision with `--input PROVIDER:SELECTOR`. You can parse, inspect, render or publish Git content without comparing it. The third command below explicitly replaces the pre-publish queue with [`git-review`](../builtins/git-review) to compare two existing commits. The last command publishes the working tree with that hook skipped.

```sh
typeast inspect inputs
typeast parse manuscript/main.md --input git:HEAD
typeast publish manuscript/main.md --input git:HEAD --set 'build.pre-publish=[git-review]' --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

For a custom source, register a context manager with `@input_provider`. The example expects `editions/approved/` to contain the same relative entry and configuration paths as the host. Register both functions and schedule `measure-edition` in the host entry’s `build.pre-publish` queue.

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

Key guarantees:

- Relocated trees supply content, config, and plugin options, while plugin code and output paths always stay anchored to the trusted host workspace (`ctx.input.original`).
- During `pre-publish`, `ctx.render_bytes(...)` runs an isolated render through `post-render` (inheriting overrides and skipped hooks, writing no files or reports). Pass an optional `role` (e.g. `"baseline"`) so diagnostics tag the nested input.
- To support [resuming a `ParsedDocument`](../reference/python-api#restore-parse) for moving refs like `HEAD`, pass a pinned `selector=` to `original.relocate(...)`; a changed identity on resume raises `input_mismatch`.
