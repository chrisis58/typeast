# Workspace & Configuration

Typeast resolves workspace settings, shared defaults, YAML includes, front matter, and build profiles in a deterministic order so you can separate formatting from content and reuse templates across projects.

## Recommended project layout

Typeast uses one unified repository layout where `pyproject.toml` lives at the root and manuscript (`manuscript/`) and plugin (`src/`) directories exist as needed:

```text
my-project/
├── pyproject.toml         # dependencies, packaging (where = ["src"]), optional [project.scripts]
├── workspace.yml          # [optional] source-root, output-dir, defaults, plugins, validator
├── src/<package>/         # [optional] plugin extensions, assets/ fixed templates, docs/ help
├── manuscript/            # [optional] manuscripts, defaults & assets (subdirectories for chapters/assets)
│   ├── AGENTS.md
│   ├── defaults.yml       # [optional] shared docx styles & build profiles
│   ├── main.md
│   └── chapters/
└── tests/                 # [optional] isolated plugin regression tests using synthetic fixtures
```

- **Manuscript-only workspace** (built-ins or externally installed plugins): keep `pyproject.toml` + `workspace.yml` + `manuscript/` (no `src/` or `tests/` needed).
- **Reusable plugin / kit repository**: keep `pyproject.toml` + `src/<package>/` + `tests/` (with synthetic test fixtures, no real manuscripts under `manuscript/`).
- **Combined workspace** (manuscripts + local plugin & custom CLI commands): keep both `manuscript/` and `src/<package>/`. Point `[tool.setuptools.packages.find]` at `where = ["src"]` so `manuscript/` is never packaged into a wheel, and register workspace helper commands in `[project.scripts]`.
- **Entry & chapter layout**: Typeast recommends keeping `manuscript/` root clean with only `AGENTS.md`, `main.md`, and `defaults.yml`, while placing chapters and assets in subdirectories (such as `manuscript/chapters/`, `figures/`, `appendices/`). Naming is a recommendation only—pass any entry path to `typeast check` / `typeast publish`.
- **AI agent guides**: For workspaces combining authoring and plugin code, place a concise hub `AGENTS.md` at the root pointing to `manuscript/AGENTS.md` (authoring rules) and `src/AGENTS.md` (plugin & test rules).

## `workspace.yml`

Place `workspace.yml` at the root of your document workspace. All configured paths are resolved relative to `workspace.yml`.

```yaml
source-root: manuscript
output-dir: output
defaults: manuscript/defaults.yml
plugins:
  - factory: my_plugin.plugin::Plugin
    options:
      strict: true
validator: my_plugin.verify::check_docx
```

| Key | Required | Purpose |
| --- | --- | --- |
| `source-root` | No (default `.`) | Base directory used to compute relative output subdirectories |
| `output-dir` | No (default `output`) | Base directory for published and intermediate outputs |
| `defaults` | No | Shared YAML configuration loaded for every entry before template includes |
| `plugins` | No | List of plugin factories (`factory: module::callable` and optional `options` mapping) |
| `validator` | No | Standalone verification callback (`module::callable`) used by `typeast verify` |

By default, workspace commands search upward from the input file (or current working directory for `clean` and `inspect`) to find `workspace.yml`. Pass `--config path/to/workspace.yml` to select a configuration explicitly.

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

1. **Workspace `defaults`** (from `workspace.yml`)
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
parser: composable-markdown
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
parser: composable-markdown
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
