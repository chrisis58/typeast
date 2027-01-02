# CLI Reference

`typeast`, `python -m typeast`, and `python -m typeast.workspace` expose the exact same workspace CLI. Workspace builds require Pandoc 3.7 or later. Typeast asks `pypandoc` for the executable and ships a copy via `pypandoc-binary`. Set `PYPANDOC_PANDOC` to select a specific executable. Windows Word automation requires desktop Microsoft Word and `typeast[word]`.

## Command overview

| Command | Pipeline scope | Result |
| --- | --- | --- |
| `typeast init [PROJECT_SLUG]` | Bundled workspace starter | Creates a new workspace interactively or with explicit flags |
| `typeast parse entry.md` | [Through `post-parse`](#parse) | Assembles and validates the AST and source parameters. Optionally exports Pandoc JSON |
| `typeast render entry.md` | Through `post-render` | Intermediate DOCX (requires an unused path) |
| `typeast publish entry.md` | Full pipeline (`pre-publish` + `post-publish`) | Final DOCX, matching `.build.json`, and post-publish actions |
| `typeast inspect` | Registered extensions | Input providers, parsers, rules, hooks and style sets |
| `typeast inspect inputs\|parsers\|renderer\|hooks [NAME]` | Category or item | Summary table or implementation and help |
| `typeast inspect styles [NAME]` | Named style sets | Counts & users, or style keys & Python default definitions |
| `typeast inspect pipeline entry.md` | Through `post-parse` and rule planning | Effective queues, sources, matched rules and publication plan |
| `typeast inspect pipeline entry.md --final` | Through the final AST | Executed transforms and the final Write and Layout plan |
| `typeast clean` | Workspace `output-dir` | Empties the directory. Preview with `--dry-run`. |

Replace `entry.md` with the required Markdown template path, such as `manuscript/main.md`. `--config` selects only the workspace configuration. Omitting the template gives exit code `2`. See [Select a template](../guide/workspace-and-config#template-path).

For a single `entry.md`, add an empty `[tool.typeast]` table to `pyproject.toml` in the same directory and run `typeast render entry.md -o preview.docx`. To render outside a workspace, use the [standalone Python API](./python-api#standalone-engine).

### Run through PARSE {#parse}

Choose one command per build. All three start at `INIT`. During `LOAD` Typeast resolves the profile, overrides and configured hook queues, including the names and phases of publication hooks. An unknown hook fails here even when it would run later. During `PARSE` Typeast runs `pre-parse`, the parser and `post-parse`, checks the AST and validates the source parameters. Keep plugin callbacks in these phases inexpensive.

After an edit, run `typeast parse manuscript/main.md --json`. By default Typeast creates no file. It stops before `pre-render` and skips Renderer callbacks and Word automation.

`render` continues into `pre-render` and writes the intermediate DOCX after `post-render`. `publish` continues through `post-publish`. Neither requires an earlier command. A successful parse says nothing about later rule matches or DOCX output.

Use `inspect pipeline` to preview rule matches on the parsed AST and [`--final`](#inspect-final) to inspect the transformed tree. For loaded configuration alone, call [`engine.validate_parameters(source)`](./python-api#validate-parameters) without parsing Markdown.

#### Export the assembled AST {#parse-output}

```sh
typeast parse manuscript/main.md -o output/main.ast.json --json
pandoc -f json -t plain output/main.ast.json
```

The second command requires `pandoc` on your shell’s `PATH`. Typeast does not change `PATH`. To use the same executable as Typeast from Python, see [`pandoc()`](./python-api#pandoc).

The two `parse` options work independently.

| Option | Destination | Contents |
| --- | --- | --- |
| `-o FILE.json` or `--output FILE.json` | New UTF-8 file | A standard Pandoc document with `pandoc-api-version`, `meta` and `blocks` after `post-parse` and parameter validation |
| `--json` | stdout | One [diagnostic object](./build-report) with `source` and the effective `profile` on success. A successful export adds the absolute `output` path. The AST stays out of stdout. |

Relative output paths start at the current working directory. Typeast creates missing parent directories. Choose a new `.json` filename for each export. An existing path gives `output_exists` and exit code `1`. A different suffix or `-o -` gives `invalid_arguments` and exit code `2`. With `--json`, check `ok` and `output` separately. If the input provider fails to close after the export, the command exits with `1` and `output` still identifies the new file. Choose another path before retrying.

The file includes post-parse edits such as numbered reference labels. It preserves Pandoc IDs, classes, attributes and document metadata. Resource paths still use the entry directory as their base. For conversions that read local images, run Pandoc with `--resource-path=manuscript` in this example.

A successful `parse --json` returns `input.provider`, `input.identity` and `resource_base` relative to the workspace root. The default [`filesystem`](../builtins/filesystem) input has a `null` identity. After `typeast parse manuscript/main.md --input git::HEAD -o doc.json --json`, give Pandoc the resources from that commit. Standard Pandoc JSON contains resource references only. Use a [Python snapshot](./python-api#restore-parse) to check file fingerprints.

Typeast omits control fields such as `build`, `params` and `provide` and the in-memory links to source scopes. To query local parameters or find which file a node came from, use [`typeast.workspace.parse()` and `read_source()`](./python-api#parsed-tree).

For a [reusable parse result](./python-api#restore-parse), call `ParsedDocument.to_json()` in Python. Its `pandoc` field contains the same document as `-o`. Only the separate `typeast` field carries the additional render data.

### Exit codes

- `0` — success
- `1` — command failed or lookup found no match
- `2` — CLI argument / usage error

For `init`, `parse`, `render`, `publish` and `inspect`, pass `--json` to read one UTF-8 JSON object from stdout on all three exit codes. A missing argument, invalid choice or option conflict returns `2` with `invalid_arguments` and a help hint in `diagnostics`. For example, `typeast parse --json` lacks a template path. Retry with `typeast parse manuscript/main.md --json`.

## Common options

| Option | Commands | Behavior |
| --- | --- | --- |
| `--config file.toml` | `inspect`, `parse`, `render`, `publish`, `clean` | Use only the selected file’s `[tool.typeast]` table. By default, search upward for a `pyproject.toml` with that table |
| `--profile NAME` | `inspect pipeline`, `parse`, `render`, `publish` | Select a profile in place of `build.profile` |
| `--set KEY=VALUE` | `inspect pipeline`, `parse`, `render`, `publish` | Override a dotted entry field with a YAML value. Repeat for multiple fields |
| `--input PROVIDER[::SELECTOR]` | `inspect pipeline`, `parse`, `render`, `publish` | The default `filesystem` reads working files and takes no selector. Use `git::HEAD` for a revision |
| `--skip-hook NAME` | `inspect pipeline`, `parse`, `render`, `publish` | Remove a hook from this run, including appended entries. Repeat for more names |
| `-o, --output file.json` | `parse` | [Write the post-parse AST](#parse-output) to a new Pandoc JSON file |
| `-o, --output file.docx` | `inspect pipeline`, `render`, `publish` | Set the planned, intermediate or published DOCX path, respectively. Relative paths start at the working directory |
| `--dry-run` | `clean` | List every file, link and subdirectory that would be removed |
| `--explain SELECTOR` | `inspect pipeline` | Show matching nodes, candidate rules, specificity and selected rules |
| `--final` | `inspect pipeline` | Run AST callbacks and inspect final matches. Pair with `--explain` to compare the two trees |
| `--format {auto,rich,plain}` | `inspect`, `parse`, `init`, `clean` | Choose how to display results and diagnostics |
| `--json` | `init`, `inspect`, `parse`, `render`, `publish` | Emit a single UTF-8 JSON object (`schema_version: 3`) to stdout |
| `--progress {auto,rich,plain}` | `publish`, `render` | Choose how to display progress on stderr |
| `--quiet` | `publish`, `render` | Hide progress and routine warnings even with `--progress rich`. Text mode keeps errors and the numbered output notice on stderr. With `--json`, read all warnings from stdout. |

`parse --json` and `inspect pipeline --json` report the effective `profile`. See [entry overrides](../guide/workspace-and-config#entry-overrides) for precedence and quoting.

```sh
typeast parse manuscript/main.md --set build.read-only=false --json
typeast inspect pipeline manuscript/main.md --set 'build.pre-publish=[]' --set build.output-filename=proof
```

Extensions can [declare typed CLI flags](../extending/metadata-and-cli) for their own `params` namespace. `parse`, `render`, `publish` and `inspect pipeline` accept the same extension flags and show them in `--help` with the same `--config`. Passing an option never schedules a hook or advances the build. An explicit hook option requires its owner in the effective queue after `--skip-hook`. Otherwise the build fails with `inactive_hook`. Skipping an unregistered name gives `unknown_hook`. Flags and `--set` apply in the order written. A local parameter can override the resulting default. In a combined starter, run `typeast inspect renderer transform::reading-note --json` to see `detail.cli`.

## Result formatting

```sh
typeast inspect pipeline manuscript/main.md
typeast inspect --format rich hooks --builtins
typeast inspect hooks svg-rasterize --lang zh-CN --format plain
typeast parse manuscript/main.md --json
```

Use `--format` for command results and `--progress` for live builds. For `inspect`, the format flag works before or after the category or `pipeline`.

| Mode | Behavior |
| --- | --- |
| `auto` (default) | Use Rich on interactive terminals and plain text for pipes, redirected files and terminals with `TERM=dumb` or `TERM=unknown`. Results use stdout and diagnostics use stderr. Typeast checks the two streams independently. |
| `rich` | Format tables, Markdown help and error panels even when redirected. Redirected Rich output is static UTF-8 text without terminal styling codes. |
| `plain` | Keep the original line-oriented output and raw Markdown help. |

Set `NO_COLOR` to keep the layout without colors. Typeast writes UTF-8 to redirected stdout and stderr for every command, including plain text, Rich output and argument errors. Decode each pipe as UTF-8 even on Windows with a different default code page. `--json` takes precedence over `--format` and uses [CLI JSON schema 3](./build-report). `--help` still displays text help.

- `init` lists the files written. Rich adds a directory tree and next steps for the selected starter. `--format` alone keeps interactive prompts.
- `parse` prints the source path on success and the AST path when exported. Rich and JSON also show the effective profile. Failures include a diagnostic code, source, field and hint when available. Rich displays circular references as a path tree.
- `clean` reports the item count and output directory. The preview lists each path on stdout. Warnings and errors go to stderr in every format.

### Extension diagnostics {#extension-diagnostics}

`parse --json` and `inspect pipeline --json` share the steps through `post-parse`. Only the inspection previews Renderer matches. A failed extension callback identifies its `stage` and `extension`. For a stage-wide check such as final AST validation after deferred work, `extension` can be `null`. A hook that replaces a block with a string produces a diagnostic like this in `diagnostics`.

```json
{
  "code": "invalid_ast",
  "stage": "post-parse",
  "extension": "annotate",
  "path": "manuscript/main.md",
  "field": "blocks[0]",
  "message": "blocks[0]: expected a Pandoc block",
  "hint": "Check the extension output at this field against the Pandoc JSON structure."
}
```

`invalid_parser_result` identifies a malformed document or [incompatible Pandoc API versions](./python-api#parser-document). A malformed Transform replacement fails AST validation. Use `--final` on `inspect pipeline` to exercise AST callbacks. Run `render` or `publish` for DOCX callbacks. See [extension boundaries](../extending/lifecycle-and-hooks#ast-validation).

For a rule or deferred callback failure, [`origin`](./build-report#rule-origin) identifies the rule match. `path` points to the file reported by the plugin or defaults to the source of that match.

`inspect pipeline` can report errors in Layout declarations while planning matches. During `render` or `publish`, the `defer` stage identifies deferred work or final AST validation. `invalid_docx` indicates a failed [DOCX package check](../extending/word-and-postprocess#docx-integrity). In Python, catch `typeast.DiagnosticError`, use `as_dict()` for the diagnostic and inspect `__cause__` for the original exception.

For `--input git::HEAD~1`, pair the [input identity](./build-report#input-diagnostics) with the workspace-relative path. Plain and Rich diagnostics display the revision. In JSON, read `diagnostics[].input` and, for a pipeline preview, `warnings[].input`. During `publish`, `baseline` identifies errors in the revision opened by `git-review`.

## Build progress

```sh
typeast publish manuscript/main.md
typeast publish manuscript/main.md > result.txt
typeast publish manuscript/main.md --progress plain 2> build.log
typeast render manuscript/main.md -o preview.docx --progress rich
typeast publish manuscript/main.md --quiet
```

Both `publish` and `render` send progress to **stderr**. The default `auto` mode uses a live Rich display when stderr is an interactive terminal. If **stdout** is also an interactive terminal, the summary shows the DOCX path once and the CLI omits the extra `DOCX:` line.

For text output without `--json`, pipe or redirect stdout. For example, `> result.txt` saves one `DOCX: <path>` line on success while the live summary stays on the terminal. The CLI also prints this line to stdout with `--progress plain`, with `--quiet`, or when stderr is redirected, even with `--progress rich`.

Without `--json`, failed builds print the primary error followed by each related diagnostic once on **stderr**. Plain text, Rich and `--quiet` preserve the same order. With `--json`, read those errors in `diagnostics` on stdout.

- **`plain`** prints timestamped lines and repeats the current operation every five seconds while waiting. This is also the default when stderr is redirected or `TERM` is `dumb` or `unknown`.
- **`rich`** shows the live view in a terminal. When redirected, it writes a static summary without cursor controls. Set `NO_COLOR` to disable colors.

During `publish`, the display tracks `INIT`, `LOAD`, `PARSE`, `RENDER` and `PUBLISH`. Each hook appears in execution order with its own duration, including repeated calls. `render` stops at `RENDER`. The workspace switches from `PARSE` to `RENDER` after `post-parse` and before `pre-render`, even when both queues are empty. The final stage durations in Rich match `stage_timings_seconds` in the [build report](./build-report).

Progress tracks Transform calls and distinct local files processed by `svg-rasterize`. For operations without a known total, the display shows the operation and elapsed time. The summary lists outputs and sizes. On failure, check the stage, hints and reference tree for a template cycle.

The `publish` summary uses `elapsed_seconds` from the [build report](./build-report), including post-publication actions. After 15 seconds without an update during a Word operation, plain and live progress suggest checking for a hidden dialog and writable `TEMP` and `TMP` folders. Word continues running. Use `--progress plain` to keep a log of the individual operations.

### Read the result of a build {#build-json}

```sh
typeast render manuscript/main.md -o preview.docx --json
typeast publish manuscript/main.md --keep-intermediate --quiet --json
```

`--json` reserves stdout for one [CLI result](./build-report#build-outputs), including when both streams are interactive. Progress stays on stderr. `--quiet` hides progress and leaves the JSON intact.

Read `ok` and `diagnostics` first. Once the build starts, `stage` gives the last workspace stage reached. Check `warnings` even on success. Each `outputs` entry identifies a file by `name` and `path` in the order the build reported it. A failed build can have outputs. For example, the CLI lists files from a valid post-publish result even when the hook’s `ctx.report` fails validation.

When `warnings` contains `output_renamed`, use the numbered paths from `outputs`. If `diagnostics` contains `output_rollback_failed`, check the paths in both diagnostics and the DOCX permissions even if `outputs` is empty. If a `post-publish` hook fails and the report cannot be updated, the hook error comes first. The report may still say `running`.

## Workspace scaffolding (`init`) {#init}

```sh
typeast init .                                      # Initialize the current directory
typeast init . --starter plugin
typeast init . --starter combined --lang zh-CN --json
typeast init my-report                              # Optional subdirectory
typeast init                                        # Optional interactive prompts
```

| Option | Behavior |
| --- | --- |
| `project_slug` | Directory name or `.` (implies non-interactive) |
| `-o, --output-dir DIR` | Parent directory, or the workspace itself for `init .` (default `.`) |
| `--starter {manuscript,plugin,combined}` | [Manuscript (default), standalone plugin or combined workspace](../guide/workspace-and-config#starters). Suppresses prompts |
| `--lang {en,zh-CN,zh}` | Sample language (`zh` normalizes to `zh-CN`; implies non-interactive) |
| `--no-input` | Skip interactive prompts and use defaults for omitted options |
| `--overwrite` | Replace conflicting starter files. `init .` always preserves existing `pyproject.toml` settings |
| `--json` | Emit `{path, entry, project_slug, starter, lang, files}` in the standard JSON envelope (implies `--no-input`) |

`typeast init .` checks the configuration and every starter path before writing. It keeps `.venv/`, `.git/`, lockfiles and unrelated files. JSON reports the actual directory as `path` and its normalized name as `project_slug`. `files` lists relative paths for written or extended files and excludes skipped files. `entry` is the absolute sample manuscript path or `null` for `plugin`.

- With no `pyproject.toml`, Typeast creates a complete project file. With an existing one, it appends only `[tool.typeast]` and the starter's plugin declarations. Original bytes, comments, dependencies, build backend and tool settings stay intact. Add Typeast to existing projects with your package manager.
- An existing `[tool.typeast]` or any of its subtables yields `output_exists`. Malformed TOML yields `invalid_toml`. A non-table `tool` value or a closed inline table yields `invalid_workspace`. These checks apply even with `--overwrite`.
- In an existing Python project, Typeast keeps root `README.md`, `README.zh-CN.md` and `.gitignore` files and all existing `AGENTS.md` files by default. Other conflicting starter files yield `output_exists`. Use `--overwrite` to replace starter files. In-place setup refuses to write through links or replace a directory with a file.

You can also create a subdirectory with `typeast init my-report`. An existing directory with that name is rejected by default. `init` only writes starter files. We recommend `uvx typeast init .`. See [Quick Start](../guide/getting-started) for the full commands for uv, Conda, venv and Poetry.

## Extension discovery (`inspect`)

```sh
typeast inspect
typeast inspect --builtins --json
typeast inspect parsers composable-markdown
typeast inspect renderer write::keep-together --lang zh-CN
typeast inspect renderer transform::section --builtins
typeast inspect renderer layout::page-layout --json
typeast inspect pipeline manuscript/main.md --explain "Div.keep-together" --json
typeast inspect pipeline manuscript/main.md --final --explain "Table" --json
typeast inspect hooks word-update
typeast inspect styles
typeast inspect pipeline manuscript/main.md --set build.output-filename=proof --json
```

Use `inspect parsers composable-markdown` for [syntax and AST examples](/builtins/composable-markdown). Use `inspect renderer running-title` for [the title rule](/builtins/running-title).

### Renderer identifiers {#renderer-identifiers}

Use `transform::name`, `write::name` or `layout::name`. You can omit the prefix if only one registered Renderer has that name. For example, `typeast inspect renderer section --builtins` and `typeast inspect renderer transform::section --builtins` open the same help.

If `transform::note` and `write::note` are both registered, `inspect renderer note` returns `ambiguous_rule` and lists both choices. A qualified lookup checks only that type. A missing identifier returns `unknown_rule`.

Scripts can pass `detail.identifier` directly to another query. JSON always uses the full identifier, even for a short lookup. The catalog keeps `name`, `stage` and `plugin` separate. A plugin factory such as `example::Plugin` describes where the Renderer was registered.

### Query output

`--explain` takes a [selector](../extending/renderer) and lists the candidates and priorities for each matching node.

- Named help defaults to the declared Markdown file. `--lang zh-CN` or `--lang zh` selects its `.zh-CN.md` sibling when present. Otherwise Typeast reads the original file.
- Pass `--builtins` to inspect built-ins without loading the current workspace's plugins (incompatible with `--config` and `pipeline`).
- `inspect` tables read only `summary` and registration metadata; bundled Markdown (`docs`) is read on demand only when querying a specific item by name.

| Category | Plain text columns | Meaning |
| --- | --- | --- |
| `inputs` | `INPUT`, `SUMMARY` | Built-in `filesystem` and `git` providers and custom `@input_provider` extensions |
| `parsers` | `PARSER`, `SUMMARY` | Built-in `composable-markdown` (including `.compose` links) and plugin parsers |
| `renderer` | `STAGE`, `RENDERER`, `SELECTOR`, `SUMMARY` | Transform, Write and Layout declarations |
| `hooks` | `STAGE`, `HOOK`, `SUMMARY` | Registered callbacks by stage (`requires_word`, `layout`, `read_only` in details) |
| `styles` | `STYLE SET`, `STYLES`, `RULES` | Style count and associated rules or `global` |

In `--json` mode:
- `inspect --json` returns a compact overview of `inputs`, `parsers`, `renderer`, `hooks` and `styles`. Query one group, for example `inspect hooks --json`, for full catalog records.
- Named input, parser, Renderer and hook queries return `detail.kind`, `detail.docs` (the resolved package reference or `null`) and `detail.documentation` (Markdown, a docstring or an empty string). `detail.cli` appears only for extensions that declare options.
- `inspect renderer --json` lists declarations from all three stages in `renderer`. For a named query, `detail.kind` is `renderer` and `detail.stage` is `transform`, `write` or `layout`. The pipeline preview lists matches in `rules`. See the [build report](./build-report) for actual calls.
- `inspect styles NAME --json` has `detail.kind` equal to `style_set` and no documentation fields. It returns the Word style type, display name, and Python default options by style key in `detail.styles`. The `detail.rules` list contains full Renderer identifiers. The same identifiers appear in pipeline `rules`, `transforms` and `candidates` records, in `layouts[].layout` and in `sections[].transform`.

### Compare the two ASTs {#inspect-final}

By default, `inspect pipeline` previews rules after `post-parse`. If a Transform adds `custom-style` to a table, that preview misses the new `table-header` match. Run `typeast inspect pipeline manuscript/main.md --final --explain "Table" --json` to compare both results in one invocation.

`--final` continues through `pre-render`, Transform and `defer`, validates the final AST and plans Write and Layout using the same target and parameter checks as a build. Plugins can perform I/O or populate caches. The engine stops before the Write and Layout handlers, `post-render`, Word and publication. It produces no DOCX or build report.

The selector runs independently on each tree. Read `final_index` in `explain_post_parse` and `post_parse_index` in `explain`. Each points to the same object in the other tree, even if it changed classes and no longer matches the query. A `null` indicates a removed or new object. Matching IDs or positions alone cannot establish [state continuity](../extending/renderer#node-lifetime). See the [build report](./build-report) for actual DOCX calls.

### Interpret inspection results {#inspection-diagnostics}

Run `typeast inspect pipeline manuscript/main.md --json` to check the entry and preview rule matches. To check a warning against the tree the build uses, run `typeast inspect pipeline manuscript/main.md --final --json` with the same input, profile and overrides. You can go straight to `--final` when you need the transformed tree.

Inspection collects warnings only from callbacks it runs. For example, `--final` runs `svg-rasterize` when enabled and can report `ignored_raster_settings`. The quick preview stops before that hook. Neither mode runs DOCX callbacks.

| Finding | Default preview | `--final` |
| --- | --- | --- |
| Equal priority for one rule key (`rule_conflict`) | Warning. No winner for that key. Other keys still resolve. | Error when selecting Transform after `pre-render` or Write and Layout after `defer` |
| Overlapping Layout write targets (`layout_conflict`) | Warning. Both declarations remain in `layouts`. | Error if the writes overlap on the final tree |
| Invalid queue, source parameters, unsupported Write target or failed Layout validator | Error | Error |
| Overlapping exclusive section marks or a Layout cutting through a section | No Transform marks yet | Checks the surviving marks and visible ranges in the final AST |

A Transform might remove a class that caused a tie, or add one that creates a tie. A callback that raises a diagnostic always fails inspection, even if it uses a conflict code. `--explain` filters the match explanation. Inspection still checks the entire entry.

With `--json`, check the exit code and read one object from stdout. In plain and Rich output, warnings and errors go to stderr.

- **0** — `ok: true`. Read `warnings` even when `diagnostics` is empty.
- **1** — `ok: false`. Read **all** `diagnostics` and any `warnings`. Typeast checks independent queue entries, source parameters and node matches together. For example, a Write tie does not prevent checking another node’s section coverage. An invalid section boundary makes that check unreliable. A failing parser or AST callback stops dependent work without a retry.
- **2** — `invalid_arguments`. Correct the invocation first. No inspection has started.

The `coverage` object below comes from a successful default preview.

```json
{
  "executed": ["init", "load", "pre-parse", "parse", "post-parse"],
  "planned": ["pre-render", "transform", "defer", "docx", "write", "layout",
              "post-render", "pre-publish", "publish", "post-publish"]
}
```

`executed` lists completed steps in order, including empty queues. In this list, `parse` means the parser and initial AST scan. See `queues` for scheduled callbacks and `transforms` for actual Transform counts. With `--final`, `pre-render`, `transform` and `defer` move into `executed`. `docx` starts the remaining plan. On exit `1`, `executed` ends at the last completed step and `planned` is empty. If a provider fails to release its input, the result retains the completed steps and their `warnings`. A successful inspection cannot verify native DOCX operations or Word automation.

### Reading the Rich views

`inspect hooks` groups registered hooks by stage. A **Yes** in the Word column means the hook declares a desktop Word requirement. Narrow terminals stack summaries under the names. Select a name to read the bundled Markdown help with highlighted examples.

`inspect pipeline` shows which hooks the selected entry and profile actually schedule. Solid lines mark engine stages and dotted lines mark hooks.

- **CHECKED** covers assembly through `post-parse` and rule planning. With `--final` it includes `pre-render`, Transform and deferred callbacks.
- **PLANNED** starts at `pre-render` by default or at DOCX conversion with `--final`. Output paths and Word labels describe the planned publication.
- **DOCUMENT ORDER** lists parts, IDs and classes in order. Paths within the workspace are relative to its root.

### `inspect pipeline` JSON fields

| Field | Meaning |
| --- | --- |
| `coverage.executed`, `coverage.planned` | Completed steps and steps that remain in the publication plan |
| `warnings`, `diagnostics` | Warnings from executed steps, preview conflicts and blocking errors. For selector ties, read `match.key` and, for Transform, `match.when`. |
| `config`, `source`, `profile`, `plugins`, `pandoc` | Configuration path, entry path, active profile, plugin factories, Pandoc version |
| `input` | For a provider such as `git`, its `provider` name and resolved `identity`. Omitted for working files. |
| `style_sets` | Active style set names for this plan |
| `requested_parser`, `parser`, `classes` | Explicit parser if any, resolved parser and entry classes |
| `queues` | Effective entry queues for all six hook stages |
| `templates`, `parts`, `layouts` | Loaded sources, occurrences in order and planned layout scopes |
| `ast_stage` | `post-parse` by default or `final` with `--final` |
| `rules` | Selected rules and matching node counts. The preview covers all three stages. The final tree covers Write and Layout only. |
| `transforms` | With `--final`, actual Transform `calls` and `deferred` callback counts per rule |
| `sections` | With `--final`, one row per surviving [section mark](/builtins/section), in final tree order. `transform`, `path` and `index` identify the rule and node. `section_id` identifies the logical section (0 for the document). `exclusive` and `page_break` describe the request. The Writer determines the physical sections later. |
| `explain` | With `--explain`, matching nodes at `ast_stage`, `ancestors` from root to parent and `candidates` with `selected`, `specificity` and `reason` |
| `explain_post_parse` | With `--final --explain`, the matching nodes and candidates after `post-parse` for comparison with `explain` |
| `ast_schedule` | `post-parse` and `pre-render` queues, with source `paths` for each whole-document invocation. Check `coverage` to see which ran. |
| `output`, `output_read_only`, `requires_word` | Planned path, read-only flag, and declared Word requirements in publication queues |

## Publication options (`publish`)

```sh
typeast publish manuscript/main.md --keep-intermediate
```

`render` creates a new DOCX. An occupied default path, an existing `-o` path and a concurrent writer that creates the file first all produce `output_exists`. The existing file stays intact. Look for `field` set to `output` and the requested file in `path`. A file blocking a parent directory produces `io_error`. Fix the directory before retrying, including when using `--keep-intermediate`.

`publish` normally replaces its target. If another publication holds the lock or an existing target cannot be replaced due to permissions, Typeast tries `main-1.docx`, `main-2.docx` and so on. Read the actual path from the result. The report uses the same stem.

To compare two commits, run the following in a Git workspace with the entry and configuration present at both revisions. The override schedules the review explicitly.

```sh
typeast publish manuscript/main.md --input git::HEAD --set 'build.pre-publish=[git-review]' --diff-base HEAD~1 --diff-deletions strike
```

| Option | Behavior |
| --- | --- |
| `--keep-intermediate` | Also save the post-render DOCX under `<output-dir>/intermediate/` before `pre-publish` even with `-o` or `build.output-subdir`. Existing copies are preserved with numbered names. See `intermediate_output` for the saved path. |

`--diff-base COMMIT` and `--diff-deletions {comments,strike}` are declared by [`git-review`](../builtins/git-review). They set `params.hook.git-review.base` and `params.hook.git-review.deletions`. Without an explicit base, the hook tries HEAD. Deletions default to comments. Both flags require the hook in the effective `build.pre-publish` queue.

`--input git::REV` selects the content independently of review. `--skip-hook git-review` removes the comparison for that run and can be combined with `--input`. Use `typeast inspect inputs git` to read the input provider’s documentation.

## Cleanup (`clean`) {#clean}

::: danger Use a dedicated output directory
`typeast clean` deletes **everything inside `output-dir`**, including hand-edited DOCX files, unrelated PDFs, hidden files, links and empty directories. Keep manuscripts, review copies and other irreplaceable files elsewhere.
:::

```sh
typeast clean --dry-run
typeast clean
typeast clean --config pyproject.toml --dry-run
```

The preview uses the same traversal and checks as cleanup. It lists children before their directories and counts each entry once, without changing permissions, creating locks or deleting anything. The root directory stays in place. A missing directory stays absent.

- Cleanup uses `output-dir` from the [workspace configuration](../guide/workspace-and-config), defaulting to `output/` beside the TOML file. Files written elsewhere with `-o` survive cleanup.
- Cleanup uses the directory boundary alone. It neither loads plugins nor reads `.build.json`. Put disposable files from any build stage inside this directory.
- Typeast removes links and junctions inside the tree without following them. It rejects an output root that redirects through a link, contains the workspace or source root, or points into the workspace’s Git or Typeast state.
- During `parse -o`, `render` or `publish`, cleanup skips the busy workspace with a warning and returns success with zero removals. If another program locks a file, Typeast continues with other entries, reports the failure and exits nonzero. Close the file and rerun the command.
