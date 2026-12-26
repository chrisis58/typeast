# Workspace & Configuration

Typeast resolves workspace settings, shared defaults, YAML includes, front matter, and build profiles in a deterministic order so you can separate formatting from content and reuse templates across projects.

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

- **Manuscript-only workspace** (built-ins or externally installed plugins): keep `pyproject.toml` + `manuscript/` (no `src/` or `tests/` needed).
- **Reusable plugin / kit repository**: keep `pyproject.toml` + `src/<package>/` + `tests/` (with synthetic test fixtures, no real manuscripts under `manuscript/`).
- **Combined workspace** keeps manuscripts in `manuscript/` and a local plugin in `src/<package>/`. Use `--starter renderer` during [setup](./getting-started#local-plugins) to enable the sample renderer.
- **Entry & chapter layout**: Typeast recommends keeping `manuscript/` root clean with only `AGENTS.md`, `main.md`, and `defaults.yml`, while placing chapters and assets in subdirectories (such as `manuscript/chapters/`, `figures/`, `appendices/`). Naming is a recommendation only—pass any entry path to `typeast check` / `typeast publish`.
- **AI agent guides**: For workspaces combining authoring and plugin code, place a concise hub `AGENTS.md` at the root pointing to `manuscript/AGENTS.md` (authoring rules) and `src/AGENTS.md` (plugin & test rules).

## `[tool.typeast]` in `pyproject.toml`

An empty `[tool.typeast]` table marks a workspace and uses the built-in defaults. Add the settings you need to the same `pyproject.toml` that declares your dependencies. The example below assumes you have installed `my_plugin`. For a manuscript that only uses built-ins, keep the first four settings and omit the validator and plugin tables.

```toml
[tool.typeast]
source-root = "manuscript"
entry = "manuscript/main.md"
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
| `entry` | Unset | Default Markdown file when no input is supplied, relative to the TOML directory |
| `output-dir` | `"output"` | Directory for published files and intermediate outputs |
| `defaults` | Unset | Path to shared YAML settings applied before entry includes |
| `validator` | Unset | `module::callable` used by `typeast verify` |
| `plugins` | `[]` | One `[[tool.typeast.plugins]]` table per plugin, in installation order |

Put workspace keys before the first plugin table. A `[tool.typeast.plugins.options]` table supplies options to the preceding factory. All workspace paths are relative to the directory containing the TOML file.

### Load a local plugin from the workspace

`typeast init . --starter renderer` enables a local plugin. The default `markdown` starter includes the same source. Uncomment these three lines in `pyproject.toml` to enable it in a directory named `my-report`.

```toml
[[tool.typeast.plugins]]
factory = "typeast_my_report_plugin::Plugin"
path = "src"
```

`path` is the directory containing the Python package. This example loads `Plugin` from `src/typeast_my_report_plugin/__init__.py`. The path is relative to the TOML directory, must stay inside the workspace and cannot contain `..`. Typeast loads each source directory separately. Use relative imports such as `from .renderers import render_note` inside the plugin. Omit `path` to resolve a factory through the Python environment's usual import rules.

`init .` leaves existing dependency and package discovery settings intact. Local rendering and tests work without installing the workspace package. To distribute the plugin or register `[project.scripts]` commands, configure package discovery for your build backend and install the project. A `validator` must also be importable in the active Python environment.

### Default entry and lookup order

`typeast check`, `typeast inspect pipeline`, `typeast render` and `typeast publish` share the optional `entry`. It must point to an existing Markdown file inside `source-root`. The path is relative to the TOML directory, so the example uses `manuscript/main.md` even with `source-root = "manuscript"`.

- An explicit file takes precedence over `entry`. Resolve command-line paths from your current directory. For example, `typeast publish manuscript/chapters/next-steps.md` builds just that chapter.
- `--config path/to/project.toml` selects one file. Otherwise Typeast searches upward from the input file for the nearest `pyproject.toml` with `[tool.typeast]`, skipping projects without that table. With no input, and for `clean` and extension listings, the search starts in the current directory.
- Existing workspaces can keep passing paths. Omitting both the path and `entry` produces `missing_entry`. For Git review, Typeast selects the entry using the current configuration and compares the same repository-relative file in both revisions.

### Migrating an existing workspace

Move the workspace keys from `workspace.yml` into `[tool.typeast]` and convert the plugin list to the tables shown above. Keep `defaults.yml`, YAML includes, profiles, and Markdown front matter in place. Set `defaults` explicitly to load the shared file. Remove the old workspace file after migration. [Git review](../builtins/git-review) requires the TOML configuration in both revisions. Use `--no-diff` for the first build if HEAD still uses the old format.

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

For an entry template, Typeast merges configuration from lowest to highest priority:

1. **Workspace `defaults`** (from `[tool.typeast]`)
2. **Entry `include` files** (processed in list order, recursively resolving nested includes)
3. **Entry front matter**
4. **Selected `--profile` overrides** (from defaults, includes, and entry)
5. **CLI flags** (such as `-o` / `--output` or `--no-diff`)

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
typeast publish manuscript/main.md --profile draft
typeast publish manuscript/main.md --profile interactive
typeast publish manuscript/main.md --profile pdf
```

- Every requested profile name must exist on the entry (or inherited defaults/includes).
- Profile names do **not** automatically become subdirectories; set `output-subdir` and `output-filename` explicitly.
- An empty list (`pre-publish: []`) clears an inherited queue; `pre-publish-append` preserves inherited steps and appends missing ones.
- Child templates and renderer Divs can define matching `profiles.<name>` blocks to override their own local parameters and `provide` values (they cannot switch `parser`, `renderer`, `include`, or `build`).

## Shared values (`provide` and `ctx.inject`)

Use `provide` to pass configuration downward through a template tree without polluting every child's local `ctx.params`:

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

Renderers and layouts read shared values with an explicit keyword `default`:

```python
ink = ctx.inject("theme.ink", default="black")
```

- Declarations apply to the current instance and all descendants; parent and sibling scopes are isolated.
- Mappings merge recursively; lists, scalars, and `null` replace earlier values.
- Only a missing path falls back to `default`. Values like `false`, `0`, `""`, `[]`, and `null` are preserved.
- Returned mappings are read-only and lists are returned as tuples.
- Typeast strips `build`, `profiles`, `docx`, and `provide` from `ctx.params`, keeping renderer local parameters clean.
