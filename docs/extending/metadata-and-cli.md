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

- Explicit `--set` or Python `overrides` must target registered names. For example, `params.transform.missing.label` fails with `unknown_transform` if no such rule exists. If the registered Renderer is never selected, RENDER and `inspect pipeline --final` report `unused_override` with the parameter path in `field`. A plain `parse` stops before this check. Shared YAML presets may include defaults for other workspaces.
- A hook parameter does not schedule the hook. Use the entry queue or override it with `--set`. An explicit parameter for an unscheduled hook raises `inactive_hook` before parsing, including when `--skip-hook NAME` removes its owner.

### Types & flag conflicts

`CliOption` supports `str` (default, preserving leading zeros like `"0123456"`), `int`, `float`, and `bool` (explicit `true`/`false`), plus `choices=(...)` and dotted keys like `CliOption("style.weight", type=int, choices=(400, 700))`.

- Long flags match `--[a-z][a-z0-9-]*`. A `bool` requires a value (`true` or `false`, case-insensitive). Floats must be finite. Each choice must have the declared type. Invalid CLI values raise `invalid_option`.
- Always validate domain constraints inside the extension as well, since YAML and Python callers bypass CLI conversion.
- Flag names must be globally unique across all extensions and core options. Discover active flags via `typeast publish --help --config pyproject.toml` or `typeast inspect <category> <name> --json`.

## Document input providers (`@input_provider`) {#input-providers}

Use `--input PROVIDER[::SELECTOR]` to choose the content for a build. The default is [`filesystem`](../builtins/filesystem). [`git`](../builtins/git-review) takes a revision and works independently of review. The first publication command below schedules `git-review` to compare two commits. The last publishes working files and skips review.

```sh
typeast inspect inputs
typeast parse manuscript/main.md --input filesystem
typeast parse manuscript/main.md --input git::HEAD
typeast publish manuscript/main.md --input git::HEAD --set 'build.pre-publish=[git-review]' --diff-base HEAD~1
typeast publish manuscript/main.md --skip-hook git-review
```

### Read an approved edition

The built-in [`git` provider](../builtins/git-review) already handles Git revisions. For an approved copy stored outside Git, suppose `editions/approved/` holds an immutable edition with the same `pyproject.toml` and `manuscript/main.md` paths as the host. Keep the plugin code under `src/edition_plugin/__init__.py` in the host. Add the following declaration to `pyproject.toml` before saving that edition.

```toml
[[tool.typeast.plugins]]
factory = "edition_plugin::Plugin"
path = "src"
```

The workspace splits `edition::approved` at the first `::`. Any further `:` or `::` stays in the selector. The provider receives a `BuildInput` with `original.provider` set to `"edition"` and a selector of `"approved"`. A bare provider name passes `None` as the selector. Validate that value and keep the files readable until the context manager exits. The hook below uses the same provider to measure the approved edition without publishing it.

```python
from contextlib import contextmanager
from typeast import BuildInput, hook, input_provider


@input_provider("edition")
@contextmanager
def edition(original: BuildInput, selector: str | None):
    if selector != "approved":
        raise ValueError("Unknown edition")
    root = original.root / "editions" / selector
    yield original.relocate(root).pin(selector)


@hook.pre_publish("measure-edition", read_only=True)
def measure_edition(ctx):
    previous = ctx.render_bytes(input="edition::approved", profile=ctx.profile, role="reference")
    ctx.report["previous_bytes"] = len(previous)
    return ctx.data


class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(edition, measure_edition)
```

Run `typeast render manuscript/main.md --input edition::approved` to render the archived edition. To publish the working entry and measure the archive as a separate input, schedule `measure-edition` under `build.pre-publish` in the working entry and run `typeast publish manuscript/main.md`. The report records `previous_bytes`.

### Input lifetime and identity

A plugin can pass an input provider and a hook to the same `engine.register(...)` call, as in the example above. `WorkspaceEngine` registers providers using the host plugin options. Standalone `RenderEngine` and `RenderPipeline` accept rendering extensions only. Use `typeast inspect inputs` to check the host's providers without opening an input.

- The host (`ctx.input.original`) supplies plugin code and the base for output paths. Each selected tree supplies its own manuscript, resources, build settings and rendering plugin options.
- A build and its nested renders share one host provider registry. For example, `ctx.render_bytes(input="edition::approved")` uses the host's `edition` even if the version being published omits that provider or configures a different archive. Each call opens and closes its own input.
- Release temporary resources in `finally`. The workspace preserves build failures even if the provider catches them. If cleanup also fails, the original error comes first, including for file writes and JSON encoding. The cleanup diagnostic identifies the provider in `extension` and its resolved input in `input`. Test both in-place and relocated inputs. Test cleanup after a successful operation too. Check `output` for `parse -o --json` and `coverage.executed` and `warnings` for `inspect pipeline --json`.
- During `pre-publish`, `ctx.render_bytes(...)` runs an isolated render through `post-render` (inheriting overrides and skipped hooks, writing no files or reports). Omitting `input` reads the host files even when the outer build uses a relocated directory. Pass a `role` such as `"baseline"` to identify the nested input in diagnostics.
- A full snapshot saves the provider and its reopen selector. Only `pin` declares a version to verify. On [resume](../reference/python-api#restore-parse), the workspace reopens the input and reports `input_mismatch` if the pinned version differs.

### Choose paths and version guarantees

| Provider result | Content location | What happens on resume |
| --- | --- | --- |
| `yield original` | Host | Read live resources, as `filesystem` does |
| `yield original.relocate(root)` | Selected directory | Select the directory again and read live resources from an editable copy |
| `yield original.pin(version)` | Host | Reopen with the requested selector and verify the version, for example in an externally managed read-only directory |
| `yield original.relocate(root).pin(commit, selector=commit)` | Selected directory | Reopen a fixed commit instead of a moving `HEAD` and verify the version |

Both `relocate` and `pin` return a new `BuildInput` and work in either order. `is_relocated` describes only the change in directory. `pin` needs a nonempty identity and a reopen selector, which defaults to the requested selector. Leave `identity=None` for live files. Use an edition name as the identity only when the provider guarantees that the edition is immutable.
