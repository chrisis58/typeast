# Workspace & Configuration

Typeast keeps formatting, build queues, and chapter prose cleanly separated. You declare workspace settings once in `pyproject.toml`, share styles in YAML, and switch scenarios with `--profile`.

## Choosing a starter {#starters}

Run `typeast init .` in an empty directory (defaults to `--starter manuscript`). See [Quick Start](./getting-started) for environment setup.

| Starter | Command | Generated layout | Best for |
| --- | --- | --- | --- |
| Manuscript | `typeast init .` | `manuscript/` | Writing with built-ins or installed plugins |
| Plugin | `typeast init . --starter plugin` | `src/`, `tests/` | Building and distributing a reusable Python plugin |
| Combined | `typeast init . --starter combined` | `manuscript/`, `src/`, `tests/` | Authoring a document alongside local extensions |

All three create `pyproject.toml`, `.gitignore`, bilingual READMEs, and scoped `AGENTS.md` files (add `--lang zh-CN` for Chinese samples). `--starter` only picks the initial files—it is never saved in config, so you can [add a local plugin](#local-plugins) to a manuscript workspace anytime.

All three starters declare `typeast>=0.2.0a8.dev0,<0.3` in new `pyproject.toml` files. The Plugin and Combined starters use [selector rules](../reference/python-api#decorators) from `renderer` and validate note labels with [`toolkit.text`](../reference/python-api#toolkit). In an existing project, check the Typeast version first. `init .` preserves the original dependencies.

- **Manuscript / Combined**: run `typeast publish manuscript/main.md`.
- **Plugin**: no manuscript is generated; verify registration and run isolated tests with:

```sh
typeast inspect renderer transform::reading-note
python -m unittest discover -s tests -v
```

## Recommended project layout

```text
my-project/
├── pyproject.toml         # Dependencies, packaging, and [tool.typeast] settings
├── src/<package>/         # [optional] Local plugin code, presets/, assets/, docs/
├── manuscript/            # [optional] Shared defaults, entry files, and chapters
│   ├── AGENTS.md          # Authoring conventions for people and AI agents
│   ├── defaults.yml       # Shared docx styles and build profiles
│   ├── main.md            # Recommended entry combining chapters
│   └── chapters/
├── tests/                 # [optional] Isolated plugin regression tests
└── output/                # Disposable generated DOCX, .build.json, and PDFs
```

Keep `manuscript/` top-level tidy (`AGENTS.md`, `defaults.yml`, `main.md`) and place chapters and figures in subdirectories. Naming is purely a convention—pass any Markdown template path to `parse`, `render`, or `publish`.

## Existing or cloned projects

**Add Typeast to an existing Python project** (skip if `[tool.typeast]` already exists):

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a8.dev0,<0.3"
uv run typeast init .
```

```sh [Poetry 2]
poetry add "typeast>=0.2.0a8.dev0,<0.3" --allow-prereleases
poetry run typeast init .
```

```sh [Conda / venv]
python -m pip install --pre "typeast>=0.2.0a8.dev0,<0.3"
typeast init .
```

:::

`init .` appends only `[tool.typeast]` to `pyproject.toml`, preserving comments, dependencies, build settings, and unrelated files.

**Build a cloned workspace** (skip `init`):

| Environment | Install dependencies | Publish |
| --- | --- | --- |
| uv | `uv sync --locked` (or `uv sync` without `uv.lock`) | `uv run typeast publish manuscript/main.md` |
| Conda / venv | `python -m pip install --pre "typeast>=0.2.0a8.dev0,<0.3"` (or `pip install -e .` for plugins) | `typeast publish manuscript/main.md` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish manuscript/main.md` |

## `[tool.typeast]` in `pyproject.toml`

An empty `[tool.typeast]` table enables defaults. Add only what your project needs:

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"
defaults = "manuscript/defaults.yml"

[[tool.typeast.plugins]]
factory = "my_plugin.plugin::Plugin"

[tool.typeast.plugins.options]
strict = true
```

| Key | Default | Purpose |
| --- | --- | --- |
| `source-root` | `"."` | Base directory for relative output paths |
| `output-dir` | `"output"` | Dedicated directory for generated files |
| `defaults` | Unset | Shared YAML applied before entry `include`s |
| `plugins` | `[]` | Ordered `[[tool.typeast.plugins]]` tables |

Put workspace keys before the first `[[tool.typeast.plugins]]` table. All paths resolve relative to `pyproject.toml`.

::: warning Keep `output-dir` disposable
[`typeast clean`](../reference/cli#clean) empties the entire `output-dir`, including hand-edited copies. Keep long-lived files elsewhere and preview with `typeast clean --dry-run`.
:::

::: warning Security note
Loading workspace plugins imports and executes Python code. Only run `typeast` in trusted workspaces.
:::

### Load a local plugin {#local-plugins}

To load a plugin directly from `src/` without installing a wheel, add `path = "src"`:

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

Keep `path` inside the workspace and use relative imports such as `from .renderer import add_label`. Omit `path` to import an installed package. Each listed plugin registers its rules through `install(engine)`. At equal specificity, the later plugin wins for a shared key. See [Renderer](../extending/renderer).

### Select a template {#template-path}

Every Markdown file under `source-root` can serve as a build entry—publish the full book or a single chapter directly:

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

Typeast searches upward from the template for the nearest `pyproject.toml` containing `[tool.typeast]` (or use `--config`).

## Configuration precedence

Settings merge deterministically from lowest to highest priority:

1. **Workspace `defaults`** (`[tool.typeast].defaults`)
2. **Entry `include` files** (left to right, recursive)
3. **Entry front matter**
4. **Selected profile** (`profiles.<name>`)
5. **Per-run overrides** (`--set`, extension CLI flags, or Python `overrides`)

Mappings merge recursively by key; lists and scalars replace earlier values (including `false` and `[]`). Afterward, Pandoc document metadata from the parser fills only missing content fields (an explicit `null` suppresses fallback).

::: info Entry-only build control
Only the **entry's** effective `build` settings control hook queues, output paths, and read-only status. Child chapters ignore their own `build` when composed, using it only when built directly as the entry.
:::

Custom workspaces can use [`ParameterLoader`](../reference/python-api#source-parameters) to apply the same precedence. Inspect `source.declared` for fields written in the file and `source.params` for effective values. A batch checker can limit defaults to a specific entry without starting Pandoc.

## YAML `include` & package presets {#package-presets}

Share styles, metadata, or hook profiles across files and projects with top-level `include` (supports `.yml` and `.yaml`):

```yaml
include:
  - config/common.yml
  - typeast::presets/review.yml
  - metadata.yml::document.classification
```

Typeast uses `::` consistently to address members inside resources—YAML subtrees (`file.yml::a.b`), package presets (`pkg::presets/file.yml`), plugin factories (`pkg.mod::Plugin`), and packaged docs (`pkg::docs/topic.md`).

- **Built-in preset**: adding `include: typeast::presets/review.yml` to `manuscript/defaults.yml` registers a ready-made `review` profile that schedules `git-review` in `build.pre-publish`. Verify with `typeast inspect pipeline manuscript/main.md --profile review`.
- **Plugin presets**: reference `pkg::presets/name.yml` using the Python package name of `typeast` or any plugin enabled under `[[tool.typeast.plugins]]` (works identically with `path = "src"` and installed wheels). See [Ship a YAML preset](../extending/plugin-tutorial#ship-a-preset).
- **Selective subtrees**: append `::a.b` to import just one branch while keeping its parent keys (mapping keys only). Local paths resolve relative to the declaring file; package paths start at the package root.

## Build queues & profiles (`--profile`)

Configure pipeline hooks and output options under `build`, and define named scenarios under `profiles`:

```yaml
build:
  profile: draft
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
  output-filename: "Project Specification"
  read-only: true

profiles:
  draft:
    build:
      output-subdir: preview
      pre-publish: []
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
  pdf:
    build:
      post-publish: [export-pdf]
```

| `build` field | Default | Meaning |
| --- | --- | --- |
| `profile` | Unset | Default named profile when `--profile` is omitted |
| `pre-parse`, `post-parse`, `pre-render`, `post-render`, `pre-publish`, `post-publish` | `[]` | Ordered hook lists for each stage |
| `pre-publish-append` | — | Appends missing hooks to the inherited `pre-publish` queue |
| `output-subdir` | `""` (`publish`) / `intermediate` (`render`) | Subdirectory under `output-dir` |
| `output-filename` | Entry stem + `.docx` | Output filename (`.docx` added automatically) |
| `read-only` | `true` | Marks published DOCX files read-only on disk |

Switch profiles on the fly without editing your manuscript:

```sh
typeast publish manuscript/main.md                        # Uses build.profile (draft)
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

- Set `pre-publish: []` in a profile to clear inherited hooks, or `pre-publish-append` to keep them and add more.
- Child sources and Divs can define `profiles.<name>` for local settings and `provide`. Keep `parser`, `include` and `build` outside these local overrides.

### Per-run overrides (`--set`) {#entry-overrides}

Profile selection priority is: `--profile` > `--set build.profile=...` > configured `build.profile` (a profile itself cannot set `build.profile`). Any remaining `--set` or extension flags merge on top of the selected profile:

```sh
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

Each `--set` accepts a dotted key path and a YAML value (quote values with spaces, or quote strings like `--set 'label="false"'`). Overrides apply to the entry; override a `provide` key to propagate a value to child chapters. Use `--skip-hook NAME` to omit a hook for a single run.

## Extension parameters & shared scope (`params` / `provide`)

Keep document content fields (`title`, `author`, `date`) at the top level, and organize extension settings cleanly:

- **Private defaults** under `params.<kind>.<name>` apply to a `parser`, `transform`, `write`, `layout` or `hook`. For example, the combined starter registers a Transform rule named `reading-note`.

```yaml
params:
  transform:
    reading-note:
      label: Before the meeting
```

  Local attributes on a Div (e.g. `label="Question"`) still override the default; extensions can also expose typed CLI flags like `--note-label`. See [Metadata & CLI Options](../extending/metadata-and-cli).

- **Inherited values (`provide`)**: pass shared settings down a template tree without copying them into every child:

```yaml
provide:
  theme:
    ink: black
profiles:
  draft:
    provide:
      theme:
        ink: gray
```

  Extensions read inherited values via `ctx.meta.inject("theme.ink", default="black")`. Scopes isolate parents and siblings, mappings merge recursively, and explicit falsy/empty/`null` values are preserved.
