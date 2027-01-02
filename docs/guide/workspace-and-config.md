# Workspace & Configuration

Use `pyproject.toml` to locate sources, outputs, and plugins. Keep shared styles in YAML and switch build behavior with `--profile`.

## Choosing a starter {#starters}

Run `typeast init .` in an empty directory (defaults to `--starter manuscript`). See [Quick Start](./getting-started) for environment setup.

| Starter | Command | Generated layout | Best for |
| --- | --- | --- | --- |
| Manuscript | `typeast init .` | `manuscript/` | Writing with built-ins or installed plugins |
| Plugin | `typeast init . --starter plugin` | `src/`, `tests/` | Building and distributing a reusable Python plugin |
| Combined | `typeast init . --starter combined` | `manuscript/`, `src/`, `tests/` | Authoring a document alongside local extensions |

All three create `pyproject.toml`, `.gitignore`, bilingual READMEs, and scoped `AGENTS.md` files (pass `--lang zh-CN` for Chinese samples). `--starter` only selects initial files—you can [add a local plugin](#local-plugins) to any workspace later.

- **Manuscript / Combined**: Build with `typeast publish manuscript/main.md`. Both set `build.read-only: false`.
- **Plugin**: Verify registration and isolated tests in the project environment:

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
│   ├── main.md            # Entry file combining chapters
│   └── chapters/
├── tests/                 # [optional] Isolated plugin regression tests
└── output/                # Disposable generated DOCX, .build.json, and PDFs
```

Naming is purely a convention—pass any Markdown path under `source-root` to `parse`, `render`, or `publish`.

## Existing or cloned projects

All three starters use `typeast>=0.2.0a14.dev0,<0.3` for schema 3 build reports, `ctx.warn()` and JSON results from `render` and `publish`. In an existing Python project, [`init`](../reference/cli#init) appends `[tool.typeast]` and preserves the dependencies you already declared. Install or update Typeast first.

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a14.dev0,<0.3"
uv run typeast init .
```

```sh [Poetry 2]
poetry add "typeast>=0.2.0a14.dev0,<0.3" --allow-prereleases
poetry run typeast init .
```

```sh [Conda / venv]
python -m pip install --pre "typeast>=0.2.0a14.dev0,<0.3"
typeast init .
```

:::

**Build a cloned workspace** (skip `init`):

| Environment | Install dependencies | Publish |
| --- | --- | --- |
| uv | `uv sync --locked` (or `uv sync` without `uv.lock`) | `uv run typeast publish manuscript/main.md` |
| Conda / venv | `python -m pip install --pre "typeast>=0.2.0a14.dev0,<0.3"` (or `pip install -e .` for plugins) | `typeast publish manuscript/main.md` |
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
| `source-root` | `"."` | Root directory for `.md` entries (relative directory layout is mirrored in `output-dir`) |
| `output-dir` | `"output"` | Dedicated directory for generated files |
| `defaults` | Unset | Shared YAML applied before entry `include`s |
| `plugins` | `[]` | Ordered `[[tool.typeast.plugins]]` tables |

Place workspace keys before the first `[[tool.typeast.plugins]]` table. Paths inside TOML resolve relative to the TOML file; CLI paths resolve relative to the working directory.

::: warning Keep `output-dir` disposable
[`typeast clean`](../reference/cli#clean) deletes everything inside `output-dir`, including hand-edited copies. Preview first with `typeast clean --dry-run`.
:::

::: warning Security note
Workspace plugins execute Python code. Only run `typeast` in trusted workspaces.
:::

### Load a local plugin {#local-plugins}

Load a plugin directly from `src/` without installing a wheel by adding `path = "src"`:

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

Keep `path` inside the workspace. Omit it for installed packages. When rules share a key and have equal specificity, the later plugin takes precedence. To write your own plugin, see the [plugin tutorial](../extending/plugin-tutorial).

### Select a template {#template-path}

Any Markdown file under `source-root` can serve as an entry—build the whole book or a single chapter:

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

Pass the source path on each invocation. Typeast rejects `entry` in `[tool.typeast]` with `invalid_workspace`, even when a path is supplied.

Typeast searches upward from the entry for the nearest `pyproject.toml` containing `[tool.typeast]`, unless you pass `--config file.toml`.

## Configuration precedence

Settings merge from lowest to highest priority:

1. **Workspace `defaults`** (`[tool.typeast].defaults`)
2. **Entry `include` files** (left to right, recursive)
3. **Entry front matter**
4. **Selected profile** (`profiles.<name>`)
5. **Per-run overrides** (`--set`, extension CLI flags, or Python `overrides`)

Mappings merge recursively; lists and scalars replace earlier values (including `false` and `[]`). Parser metadata fills only missing content fields.

::: info Entry-only build control
Only the **entry's** effective `build` settings control hook queues, output paths, and read-only status. Composed child chapters ignore their own `build` block until built standalone.
:::

## YAML `include` & package presets {#package-presets}

Share styles, metadata, or profiles across files and packages with top-level `include` (`.yml` / `.yaml`):

```yaml
include:
  - config/common.yml
  - typeast::presets/review.yml
  - metadata.yml::document.classification
```

Typeast uses `::` consistently to address resource members—YAML subtrees (`file.yml::a.b`), package presets (`pkg::presets/file.yml`), plugin factories (`pkg.mod::Plugin`), and packaged docs (`pkg::docs/topic.md`).

- **Built-in review preset**: Add `include: typeast::presets/review.yml` to register a `review` profile that schedules `git-review`.
- **Plugin presets**: Reference `pkg::presets/name.yml` for any enabled plugin (works identically with `path = "src"` and installed wheels). See [Ship a YAML preset](../extending/plugin-tutorial#ship-a-preset).
- **Subtrees**: Append `::a.b` to import one branch while retaining its parent keys.

Use UTF-8 YAML with unique string keys. Quote `"true"` / `"false"` for literal text; YAML aliases and circular includes are rejected. An alias such as `*heading` triggers `invalid_template` with the file, line and column. Use `include` to share settings.

## Build queues & profiles (`--profile`) {#build-profiles}

Define named profiles in `manuscript/defaults.yml` or entry front matter (`draft` works cross-platform; `interactive` and `pdf` inherit `word-update` and require [Windows desktop Word](../extending/word-and-postprocess)):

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
| `profile` | Unset | Default profile when `--profile` is omitted |
| `pre-parse`, `post-parse`, `pre-render`, `post-render`, `pre-publish`, `post-publish` | `[]` | Ordered hook lists per stage |
| `pre-publish-append` | — | Appends hooks not already present in `pre-publish` |
| `output-subdir` | Omitted | Relative subdirectory under `output-dir` (otherwise `publish` writes to `output-dir` and `render` writes to `intermediate/`) |
| `output-filename` | Entry stem + `.docx` | Output filename without directories (`.docx` optional) |
| `read-only` | `true` | Marks generated DOCX files read-only (starters set `false`) |

```sh
typeast publish manuscript/main.md                        # Uses build.profile (draft)
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

Child sources and Divs can also adjust local values and `provide` under matching profile names, without scheduling hooks or changing `parser`. Profiles cannot contain `include`, nested `profiles`, or `build.profile`.

### Per-run overrides (`--set`) {#entry-overrides}

Profile priority is `--profile` > `--set build.profile=...` > configured `build.profile`. Remaining `--set` flags and extension flags merge on top of the selected profile:

```sh
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

Each `--set` takes a dotted path and a YAML value (quote spaces or literal strings such as `--set 'label="false"'`). Use `--skip-hook NAME` to skip a hook for one run.

## Extension parameters & shared scope (`params` / `provide`)

Keep document fields (`title`, `author`, `date`) at the top level and scope extension settings explicitly:

- **Private defaults (`params.<kind>.<name>`)**: Apply to a `parser`, `transform`, `write`, `layout`, or `hook`:

```yaml
params:
  transform:
    reading-note:
      label: Before the meeting
```

  Local Div attributes (`label="Question"`) override defaults; extensions can also expose typed CLI flags like `--note-label`. See [Metadata & CLI Options](../extending/metadata-and-cli).

- **Inherited values (`provide`)**: Pass shared settings down a template tree without duplicating them in child chapters:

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

  A plugin that uses `theme.ink` gets `black` by default and `gray` with `--profile draft`. Overriding the color in one chapter affects only that chapter and its descendants. Mappings merge recursively and preserve explicit values such as `false`, `0`, `""`, `[]` and `null`.
