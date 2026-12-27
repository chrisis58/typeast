# Workspace & Configuration

Typeast resolves workspace settings, shared defaults, YAML includes, front matter, and build profiles in a deterministic order so you can separate formatting from content and reuse templates across projects.

## Choosing a starter {#starters}

In a new directory, `typeast init .` is equivalent to `typeast init . --starter manuscript`. See [Quick Start](./getting-started) to set up your environment.

| Workspace | Command | Main directories | Use it to |
| --- | --- | --- | --- |
| Manuscript | `typeast init .` | `manuscript/` | Write with built-ins or installed plugins |
| Plugin | `typeast init . --starter plugin` | `src/`, `tests/` | Develop, test and distribute a reusable Python package |
| Combined | `typeast init . --starter combined` | `manuscript/`, `src/`, `tests/` | Write a document and its local extensions together |

All three include `pyproject.toml`, `.gitignore`, bilingual READMEs and scoped `AGENTS.md` files. Add `--lang zh-CN` for Chinese samples. The manuscript starter leaves out Python packaging settings. New plugin and combined projects configure setuptools and enable a local plugin with `path = "src"`.

`--starter` only determines which files to create. Typeast does not store this choice in the project configuration. You can [add a local plugin](#local-plugins) to a manuscript workspace later without running `init` again.

### Try the generated workspace

Run `typeast publish manuscript/main.md` in a manuscript or combined workspace. In the combined sample, the second chapter uses `reading-note` to add a label to a note.

The plugin starter includes no manuscript. Run these commands in the project environment to check registration and test rendering with temporary inputs.

```sh
typeast inspect renderers reading-note
python -m unittest discover -s tests -v
```

For example, a plugin initialized in `my-plugin` lives in `src/my_plugin/`. Build it with `uv build --wheel`, install the wheel in another workspace and declare `factory = "my_plugin::Plugin"`. Omit `path` for the installed plugin.

## Recommended project layout

Typeast uses one unified repository layout where `pyproject.toml` lives at the root and manuscript (`manuscript/`) and plugin (`src/`) directories exist as needed:

```text
my-project/
├── pyproject.toml         # dependencies, packaging and [tool.typeast] workspace settings
├── uv.lock or poetry.lock # optional lockfile for the chosen manager
├── src/<package>/         # [optional] plugin extensions, assets/ fixed templates, docs/ help
├── manuscript/            # [optional] manuscripts, defaults & assets (subdirectories for chapters/assets)
│   ├── AGENTS.md
│   ├── defaults.yml       # [optional] shared docx styles & build profiles
│   ├── main.md
│   └── chapters/
└── tests/                 # [optional] isolated plugin regression tests using synthetic fixtures
```

- **Entry & chapter layout**: Typeast recommends keeping `manuscript/` root clean with only `AGENTS.md`, `main.md`, and `defaults.yml`, while placing chapters and assets in subdirectories (such as `manuscript/chapters/`, `figures/`, `appendices/`). Naming is a recommendation only—pass any entry path to `typeast check` / `typeast publish`.
- **AI agent guides**: For workspaces combining authoring and plugin code, place a concise hub `AGENTS.md` at the root pointing to `manuscript/AGENTS.md` (authoring rules) and `src/AGENTS.md` (plugin & test rules).

## Use Typeast in an existing project

### Add a workspace to a Python project

If you have a `pyproject.toml`, add Typeast with your package manager and run `init .` once. Skip initialization if `[tool.typeast]` is already present.

::: code-group

```sh [uv]
uv add "typeast>=0.2.0a4.dev0,<0.3"
uv run typeast init .
```

```sh [Poetry 2]
poetry add typeast --allow-prereleases
poetry run typeast init .
```

```sh [Conda / venv]
python -m pip install --pre typeast
typeast init .
```

:::

`init .` appends `[tool.typeast]` to `pyproject.toml` and preserves comments, dependencies, build settings and package discovery. Conflicting manuscripts or plugin files stop initialization before any writes. See the [CLI reference](../reference/cli).

### Build a cloned workspace

Skip `init` after cloning. Publish a manuscript or combined workspace as shown below. For a standalone plugin, use the test commands above. Commit the lockfile if you use uv or Poetry.

| Environment | Install dependencies | Publish |
| --- | --- | --- |
| uv | `uv sync --locked` with a checked-in `uv.lock` or `uv sync` otherwise | `uv run typeast publish manuscript/main.md` |
| Conda or venv | `python -m pip install --pre typeast` for manuscripts or `python -m pip install -e .` with the starter’s packaging settings | `typeast publish manuscript/main.md` |
| Poetry 2 | `poetry install --no-root` | `poetry run typeast publish manuscript/main.md` |

The first `uv run` syncs the environment and creates `uv.lock`. To update Typeast with uv, run `uv lock --upgrade-package typeast` followed by `uv sync --locked`.

## `[tool.typeast]` in `pyproject.toml`

An empty `[tool.typeast]` table marks a workspace and uses the built-in defaults. Add the settings you need to the same `pyproject.toml` that declares your dependencies. The example below assumes you have installed `my_plugin`. For a manuscript that only uses built-ins, keep the first three settings and omit the validator and plugin tables.

```toml
[tool.typeast]
source-root = "manuscript"
output-dir = "output"
defaults = "manuscript/defaults.yml"
validator = "my_plugin.verify::check_docx"

[[tool.typeast.plugins]]
factory = "my_plugin.plugin::Plugin"

[tool.typeast.plugins.options]
strict = true
```

| Key | Default | Purpose |
| --- | --- | --- |
| `source-root` | `"."` | Base directory for computing each entry’s relative output path |
| `output-dir` | `"output"` | Directory for published files and intermediate outputs |
| `defaults` | Unset | Path to shared YAML settings applied before entry includes |
| `validator` | Unset | `module::callable` used by `typeast verify` |
| `plugins` | `[]` | One `[[tool.typeast.plugins]]` table per plugin, in installation order |

Put workspace keys before the first plugin table. A `[tool.typeast.plugins.options]` table supplies options to the preceding factory. All workspace paths are relative to the directory containing the TOML file.

### Load a local plugin from the workspace {#local-plugins}

Running `typeast init . --starter combined` in `my-report` generates this declaration. To extend an existing manuscript workspace, add the plugin code under `src/typeast_my_report_plugin/` and append this declaration to `pyproject.toml`.

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

`path` is the directory containing the Python package. This example loads `Plugin` from `src/typeast_my_report_plugin/__init__.py`. The path is relative to the TOML directory, must stay inside the workspace and cannot contain `..`. Typeast loads each source directory separately. Use relative imports such as `from .renderers import render_note` inside the plugin. Omit `path` to resolve a factory through the Python environment's usual import rules.

`init .` leaves existing dependency and package discovery settings intact. Local rendering and tests work without installing the workspace package. To distribute the plugin or register `[project.scripts]` commands, configure package discovery for your build backend and install the project. A `validator` must also be importable in the active Python environment.

### Select a template {#template-path}

Typeast treats all Markdown templates equally. Each time you run `check`, `inspect pipeline`, `render` or `publish`, the template you pass is the entry for that run.

In the sample workspace, `main.md` combines two chapters using [`.compose` links](./writing-and-composition), so the first command publishes the full document. The second publishes `next-steps.md` on its own.

```sh
typeast publish manuscript/main.md
typeast publish manuscript/chapters/next-steps.md
```

Template paths resolve from the current directory and must point to a file inside `source-root`. Typeast searches upward from the template for the nearest `pyproject.toml` containing `[tool.typeast]`. Use `--config` to select a different TOML file. `clean` and extension listings search from the working directory. Git review compares the same repository-relative path in both revisions.

In existing workspaces, remove `entry` from `[tool.typeast]` and pass the template path in scripts and CI commands.

### Migrating an existing workspace

Move the workspace keys from `workspace.yml` into `[tool.typeast]` and convert the plugin list to the tables shown above. Keep `defaults.yml`, YAML includes, profiles, and Markdown front matter in place. Set `defaults` explicitly to load the shared file. Remove the old workspace file after migration. [Git review](../builtins/git-review) requires the TOML configuration in both revisions. Use `--skip-hook git-review` for the first build if HEAD still uses the old format.

::: warning Security note
Loading workspace plugins imports and executes Python code. Run `typeast` commands only on trusted workspaces and plugins.
:::

## Resource references (`::`)

Typeast uses `::` to separate a resource from a member across configuration and extensions:

| Location | Example | Meaning |
| --- | --- | --- |
| Template or YAML `include` | `identity.yml::profile.codes` | Import a specific subtree while retaining its parent keys |
| Workspace `plugins[].factory` | `example.plugin::Plugin` | Import a plugin factory callable |
| Workspace `validator` | `example.word::verify` | Import a standalone verification callback |
| Extension `docs` | `example::docs/note.md` | Load packaged Markdown help from a Python package |

## Configuration precedence

For a source entry, Typeast applies these settings in order of increasing priority.

1. **Workspace `defaults`** (from `[tool.typeast]`)
2. **Entry `include` files** (processed in list order, recursively resolving nested includes)
3. **Entry front matter**
4. **Selected profile** from the merged `profiles` mapping
5. **Per-run overrides** from `--set` or the Python API’s `overrides` mapping

Mappings merge recursively by key. Lists and scalars replace earlier values (including `false` and `[]`).

::: info Entry-only build control
Only the **entry's** effective `build` configuration controls hook queues, output paths, and read-only status. Child templates and Div bindings cannot schedule or alter `build` steps when assembled—they use their own `build` settings only when built directly as the entry.
:::

## YAML `include`

Any template or YAML config can declare top-level `include` with a single `.yml`/`.yaml` path or an ordered list of paths, resolved relative to the declaring file:

```yaml
---
include:
  - config/common.yml
  - config/print.yml
  - metadata.yml::document.classification
---
```

### Selective subtree imports

Appending `::` and a dotted key path imports only that subtree while preserving its parent mapping keys. In the example above, `metadata.yml::document.classification` yields `document: {classification: ...}` without importing sibling keys under `document`.

- Nested includes inside the target YAML file are resolved before subtree selection.
- Paths traverse mapping keys only (list indices and literal dots in key names are unsupported).
- Missing files, wrong extensions, non-mappings, missing selected keys, and include cycles fail clearly during preflight.
- Other resource paths (such as `docx.reference-doc`) remain relative to the entry Markdown file.

## Build settings & queues

Configure pipeline queues and output behavior under `build` in the entry (or workspace `defaults`):

```yaml
build:
  pre-parse: []
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  post-render: []
  pre-publish: [git-review, word-update]
  post-publish: []
  output-subdir: final
  output-filename: "Project Specification"
  read-only: true
```

| Field | Default | Meaning |
| --- | --- | --- |
| `profile` | Unset | Default named profile for this entry |
| `pre-parse`, `post-parse`, `pre-render`, `post-render`, `pre-publish`, `post-publish` | `[]` | Ordered lists of hook names to run at each stage |
| `pre-publish-append` | — | Appends missing steps to the inherited `pre-publish` queue without disturbing existing order |
| `output-subdir` | `""` (`publish`) / `intermediate` (`render`) | Subdirectory under `output-dir`; entry relative path under `source-root` is preserved |
| `output-filename` | Entry stem + `.docx` | Output filename (`.docx` is added automatically if omitted) |
| `read-only` | `true` | Marks published DOCX files read-only on disk before placement (`false` makes them writable) |

`render` requires an unused path. `publish` replaces an existing verified output—or chooses a numbered filename (e.g. `report-1.docx`) when the target is locked or reserved by another publisher.

## Build profiles (`--profile`)

Define named profiles under top-level `profiles` to switch between fast drafts, interactive previews, PDF exports, and full publication without editing the entry:

```yaml
build:
  profile: draft
  post-parse: [blank-compact]
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]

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

Run a profile with:

```sh
typeast publish manuscript/main.md
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

- For a source entry, define the requested profile in the entry, its includes or workspace defaults.
- Profile names do **not** automatically become subdirectories; set `output-subdir` and `output-filename` explicitly.
- An empty list (`pre-publish: []`) clears an inherited queue; `pre-publish-append` preserves inherited steps and appends missing ones.
- Child templates and renderer Divs can define matching `profiles.<name>` blocks to override their own local parameters and `provide` values (they cannot switch `parser`, `renderer`, `include`, or `build`).

### Selecting a profile and overriding parameters {#entry-overrides}

The example selects `draft` by default. Typeast resolves a name once. In descending priority it uses `--profile` (Python `profile=`), an explicit `--set build.profile=...`, then `build.profile` from the entry, includes or defaults. Without a selection the base values apply. Use a nonempty name from `profiles`. A profile cannot set `build.profile` itself.

Typeast applies the chosen profile and then merges any other overrides before parser selection, hook scheduling and output planning. A child can use a matching local profile. Overrides apply only to the entry. To share a value with descendants, override a `provide` field.

```sh
typeast inspect pipeline manuscript/main.md --set build.read-only=false --json
typeast publish manuscript/main.md --profile interactive --set build.output-filename=proof --set 'build.post-publish=[]'
typeast render manuscript/main.md --set 'title=Review copy' --set article.anonymous=true
```

Each `--set` takes a dotted path and a YAML value. Typeast reads assignments in order. Later values replace earlier scalars and lists, including `false`, `0` and `[]`. Mappings merge recursively. Quote the whole argument in your shell when it contains spaces. To pass the string `false`, use `--set 'label="false"'`.

The effective selection is visible in `check --json`, `inspect pipeline --json`, parser and publication contexts and `build_profile` in the report. `-o` selects an explicit destination and `--skip-hook git-review` removes `git-review` from the effective publication queue. Terminal options such as `--quiet` remain local to the CLI.

## Extension parameters

Leave document fields such as `title` and `author` at the top level. Give each extension private defaults under `params.<kind>.<name>`. The kind is `parser`, `renderer`, `layout` or `hook`. For example, the combined starter sets the label for its local renderer in `manuscript/defaults.yml`.

```yaml
params:
  renderer:
    reading-note:
      label: Before the meeting
```

`typeast publish manuscript/main.md --note-label Discussion` sets `params.renderer.reading-note.label` for one run. A local `label` on a Div still wins. Extensions read the value with `ctx.meta.param("label")`. See [metadata and CLI options](../extending/metadata-and-cli).

## Shared values (`provide` and `ctx.meta.inject`)

Use `provide` to pass shared values down a template tree without copying them into every child’s ordinary fields.

```yaml
provide:
  theme:
    ink: black
    size: 11
  citations:
    strict: true
profiles:
  draft:
    provide:
      theme:
        ink: gray
      citations:
        strict: false
```

Every extension reads shared values with the required `default` keyword.

```python
ink = ctx.meta.inject("theme.ink", default="black")
```

- Declarations apply to the current instance and all descendants; parent and sibling scopes are isolated.
- Mappings merge recursively; lists, scalars, and `null` replace earlier values.
- Only a missing path falls back to `default`. Values like `false`, `0`, `""`, `[]`, and `null` are preserved.
- Returned mappings are read-only and lists are returned as tuples.
- `ctx.meta` exposes ordinary fields. It excludes `build`, `profiles`, `docx`, `params`, `provide` and structural selectors.
