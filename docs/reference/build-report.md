# Build Report & Diagnostics

Identify the format before checking `schema_version`. Each format follows the [versioning and compatibility policy](../contributing/design-principles#schema-versioning) independently. Where present, `typeast_version` identifies the Typeast release that wrote the data.

1. **Build reports (schema 3)** are written beside the DOCX as `.build.json` by `typeast publish`.
2. **CLI JSON (schema 3)** gives the result of one invocation. Add `--json` to `init`, `parse`, `render`, `publish` or `inspect`.
3. **[Parsed documents](./python-api#restore-parse) (schema 5)** store their version in `typeast.schema_version`. Keep `pandoc` and `typeast` together to resume rendering.

The file from [`parse -o`](./cli#parse-output) is standard Pandoc JSON. Its `pandoc-api-version` describes the Pandoc AST. It carries no Typeast schema version.

## Build report (`.build.json`)

Only `publish` writes a matching `.build.json` alongside the actual output path (including numbered fallbacks).

::: warning Review before sharing
Build reports may contain local filesystem paths. Review or exclude `.build.json` files before publishing or committing them. Keep sensitive data out of `ctx.report` and `ctx.section.export`.
:::

### Write per-call statistics {#report-values}

Use string keys at every level of `ctx.report`. Values may be UTF-8 text, finite numbers, booleans, `None`, arrays or nested objects. Tuples are written as arrays. Convert paths explicitly, for example `ctx.report["source"] = ctx.path.name`. Avoid integer keys even when reporting counts. Keys `1` and `"1"` would collide in JSON.

`publish` checks the collected values before replacing the DOCX and report. A `validation_error` identifies the originating stage, extension, source and nested field such as `report.rows[0].size`. A Renderer also supplies the matched node in `origin`. Rendering an intermediate DOCX or inspecting the AST does not require a publishable report.

A `post-publish` hook runs after Typeast saves the DOCX and initial report. Typeast checks the [return value](../extending/word-and-postprocess#post-publish-result) and the call’s `ctx.report` independently. Invalid statistics fail the call and leave `report` as `{}`. For a valid return value, the final report keeps both `message` and `outputs`. The CLI also lists those files in `publish --json`. If the hook raised an exception or returned an invalid result, the CLI lists that diagnostic before the statistics error.

### Key top-level sections

Each snapshot starts with the build summary, followed by output information, publication results and diagnostics. Execution details come last. Scripts should read fields by name.

#### Build summary

- `status` is `running` while post-publication actions are pending, then `completed` or `failed`. With an empty queue the first report is final.
- `schema_version` identifies the report format. `typeast_version` is the installed Typeast version, including any local build suffix, or `"unknown"` when distribution metadata is unavailable.
- `source` is the entry path relative to the source root. `output` is the actual path of the published DOCX.
- `build_profile` names the effective profile, or `null` when no profile was selected.
- `elapsed_seconds` measures the build from input selection through the last attempted action, including PDF export. The CLI uses this value for the final publish duration. `generated_utc` dates the report snapshot.
- `bytes` and `output_read_only` describe the file size and read-only setting.
- `stage_timings_seconds` records the five consecutive workspace stages. Rich uses the same durations for completed stages. Their sum equals `elapsed_seconds` up to rounding.

#### Output and publication results

- Every report includes `input.provider` and `input.identity`. The default [`filesystem`](../builtins/filesystem) reads the host files in place and reports `null` for the identity. With `--input git::HEAD` the identity is the full commit hash.
- `intermediate_output` gives the path to the retained draft when you use `--keep-intermediate`.
- `output_sha256` is the SHA-256 digest of the published DOCX. `pandoc` identifies the Pandoc version used for the build.
- `warnings` collects structured warnings in the order they were raised, including those from [`ctx.warn()`](../extending/lifecycle-and-hooks#callback-warnings) and the Writer. A `completed` report can include [`invalid_image`](./docx-options#picture-warnings). Its `field` identifies the DOCX media part and `message` gives the source when available. For `ignored_raster_settings`, `path` points to the SVG. The final report includes warnings from post-publication actions even if an action failed. The field is absent when there were no warnings.

#### Execution details

- `timings_seconds` groups operations by name. Repeated calls contribute to one total such as `Post-publish: export-pdf`. Use `hooks` for individual calls. Nested measurements overlap, so adding them can double-count time.
- `style_sets` lists active sets. A `pre-render` hook or Transform can change which rules match.
- `parsers` — parser calls in start order (`source`, `status`, `elapsed_seconds`, `report`). Joint reads record one `composable-markdown` call with the number of leaf occurrences in `report.sources`.
- `hooks` lists the hooks that ran, grouped by stage. See [Read hook records](#hook-records) for repeated calls and outputs.
- `renderer.definitions` stores one definition per Renderer that ran, keyed by its full identifier.
- `renderer.transform` and `renderer.write` list individual calls in execution order within each stage.
- `renderer.layout` groups Layout calls by matched scope across physical Word sections.

In the `hooks.pre-publish` array, [Git review](../builtins/git-review) records `target_profile` and `base_profile` in `git-review.report`. A value of `null` denotes base settings. If the baseline lacks the selected profile, the report also includes `profile_fallback: missing-in-base`.

### Reading stage timings

| Stage | Included work |
| --- | --- |
| `INIT` | Select the input, initialize the workspace and check Pandoc |
| `LOAD` | Load the entry and resolve the profile, overrides and configured queues |
| `PARSE` | Run `pre-parse`, parse the document, scan the AST, run `post-parse` and validate source parameters |
| `RENDER` | Run `pre-render`, Transform and deferred callbacks, convert with Pandoc, apply Write and Layout, then run `post-render` |
| `PUBLISH` | Retain any requested intermediate file, run `pre-publish`, write the output and run `post-publish` |

For example, SVG rasterization in `pre-render` contributes to `Render document` and its parent stage `RENDER`. Each `Post-render: <name>` operation is also part of `RENDER`. To measure parser callbacks alone, read `parsers`. To include all PARSE steps through parameter validation, read `Parse document`.

A `running` report shows `PUBLISH` up to the first snapshot. The final snapshot includes completed and failed post-publication actions and excludes the time spent serializing that snapshot. A nested render, such as a Git comparison, counts toward the calling hook's stage without restarting the outer stage clock.

### Reading a publication result

Check the paths in [this invocation’s `outputs`](#build-outputs) before opening a report. A previous publication can still be on disk.

- If the requested DOCX is busy, Typeast checks each numbered DOCX and its `.build.json` together. An existing file, directory or dangling link at either path reserves that number. If another process creates the report first, Typeast removes its own DOCX before trying the next number. The CLI and the initial report each record one `output_renamed` warning for the saved pair.
- On Windows, if Typeast cannot replace a previously published read-only DOCX and cannot restore its read-only attribute, publication stops. The replacement error and `output_rollback_failed` both point to the DOCX. Check its permissions before retrying.
- If the initial report fails, Typeast tries to restore the previous DOCX or remove the newly created one. If rollback also fails, publication stops. The report error comes first, then `output_rollback_failed` with the affected DOCX path. Any input cleanup error follows. Check both files before retrying. The DOCX may have changed while the old report still says `completed`.
- Every `post-publish` hook reads the same initial snapshot at `ctx.build_report`. A failed call stops the queue and leaves the DOCX in place. Its entry in the final `hooks.post-publish` array contains the diagnostic, duration and any valid partial statistics.
- If the final report write fails, the initial report can still say `running` after exit. Look for `stage: "publish"` and the report’s `path` in `diagnostics`. A write failure gives `io_error`. Data that cannot be encoded as UTF-8 JSON gives `validation_error`. If a hook also failed, its diagnostic and related errors come first. Check the committed files before retrying any publication actions.

### Read hook records {#hook-records}

`hooks` contains only stages with attempted calls. Each stage is an ordered array of single-key objects. The key is the hook name. Iterate over the array to preserve repeated calls. For an absent stage, use `data["hooks"].get("post-publish", [])`.

- Each call has its own `status`, `elapsed_seconds` and plugin `report`. Check the call status before interpreting statistics.
- A valid `PostPublishResult` adds `message` and `outputs` alongside `report` in the `post-publish` record. Returning `None` or an invalid result omits both fields. A failed call includes `error` and `diagnostic` in the same record. The initial snapshot precedes this queue.
- Find `word-update` or a custom pagination hook in `hooks.pre-publish`. Its `report.status` describes the refresh and `indices` counts directory fields. Read `pages`, `pass_history` and `timings_seconds` for the page count, layout passes and operation timings. Without a corresponding hook, the report cannot confirm a refresh.
- When consecutive direct Word actions share one session, only the first call carries `word_session` statistics. Its `word_actions` counts the calls in that group. Each call retains its own `report` and duration.
- For [navigation checks](../extending/word-and-postprocess#navigation-checks), read the checking hook’s own `report` in `hooks.post-publish`. A field refresh alone cannot establish that links work.

For [SVG rasterization](../builtins/svg-rasterize), inspect `svg-rasterize.report.images` in `hooks.pre-render`. Each entry gives the source, actual PNG dimensions, the sizing method and any ignored settings.

### Example excerpt

```json
{
  "status": "completed",
  "schema_version": 3,
  "typeast_version": "0.2.0a14.dev0",
  "source": "intro.md",
  "output": "/project/output/intro.docx",
  "build_profile": null,
  "elapsed_seconds": 13.4,
  "generated_utc": "2026-01-15T09:30:00+00:00",
  "bytes": 18432,
  "output_read_only": false,
  "stage_timings_seconds": {
    "INIT": 0.1,
    "LOAD": 0.05,
    "PARSE": 0.5,
    "RENDER": 1.5,
    "PUBLISH": 11.25
  },
  "input": {"provider": "filesystem", "identity": null},
  "timings_seconds": {
    "Parse document": 0.5,
    "Render document": 1.5,
    "Pre-publish: word-update": 6.0,
    "Post-publish: export-pdf": 5.0
  },
  "style_sets": [],
  "parsers": [
    {"composable-markdown": {"source": "intro.md", "elapsed_seconds": 0.02, "status": "completed", "report": {}}}
  ],
  "hooks": {
    "pre-publish": [
      {"word-update": {
        "status": "completed",
        "elapsed_seconds": 6.0,
        "report": {"status": "passed", "indices": 1, "pages": 12, "passes": 2}
      }}
    ],
    "post-publish": [
      {"export-pdf": {
        "status": "completed",
        "elapsed_seconds": 5.0,
        "message": "Exported PDF with Word",
        "outputs": ["/project/output/intro.pdf"],
        "report": {"timings_seconds": {"export_pdf": 0.8}}
      }}
    ]
  },
  "renderer": {
    "definitions": {
      "transform::running-title": {
        "stage": "transform", "name": "running-title", "plugin": "typeast.builtins",
        "selector": ":root", "key": "page.title", "when": "leave"
      },
      "write::note-body": {
        "stage": "write", "name": "note-body", "plugin": "notes::Plugin",
        "selector": "Div.reading-note > Para", "key": "notes::Plugin:note-body"
      },
      "layout::reading-header": {
        "stage": "layout", "name": "reading-header", "plugin": "notes::Plugin",
        "selector": "Div.reading-page", "key": "notes::Plugin:reading-header"
      }
    },
    "transform": [
      {"identifier": "transform::running-title", "node": "Document", "index": 0,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000221}
    ],
    "write": [
      {"identifier": "write::note-body", "node": "Para", "index": 4,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000012},
      {"identifier": "write::note-body", "node": "Para", "index": 7,
       "source": "intro.md", "status": "completed", "elapsed_seconds": 0.000008}
    ],
    "layout": [
      {"layout::reading-header": {"source": "intro.md", "sections": [0], "elapsed_seconds": 0.000523, "section_ids": {"0": 1}}}
    ]
  }
}
```

### Read Renderer execution records

Look up the full identifier in `renderer.definitions` for the `stage`, short `name`, originating `plugin`, `selector` and operation `key`. A Transform definition also includes `when`. Two rules named `transform::note` and `write::note` have separate definitions. See the [Renderer catalog](./cli#renderer-identifiers) for all registered rules.

Each Transform and Write call references its definition by `identifier`. A node without an ID omits `id`. An empty Renderer report omits `report`. Use `call.get("id", "")` and `call.get("report", {})` when reading optional values. Nonempty statistics keep values such as `0`, `false` and `null`. Layout scopes use the identifier as the record key.

When a Transform requests a section, its `renderer.transform[]` record includes `section_mark` with `exclusive` and `page_break`. To see which marks survived node replacement and deferred edits, read `sections` in [`inspect pipeline --final --json`](./cli#inspect-final). In the build report, `renderer.layout` lists the physical sections each Layout actually formatted.

All three arrays are present, even when a stage has no calls. A Transform records `when` as `enter` or `leave`. Transform indices refer to the tree after `pre-render`. Write indices refer to the final AST. Two different objects can have the same index across passes. Use [`--final --explain`](./cli#inspect-final) to follow objects within one inspection. Typeast does not automatically record `ctx.local` values. The callback’s own duration is `elapsed_seconds`. A [deferred callback](../extending/lifecycle-and-hooks#deferred-rendering) adds a `deferred` record with a separate count, status and duration.

```python
renderer = data["renderer"]
definitions = renderer["definitions"]
for stage in ("transform", "write"):
    for call in renderer[stage]:
        identifier = call["identifier"]
        print(stage, identifier, definitions[identifier]["selector"], call["source"], call["index"])
for scope in renderer["layout"]:
    for identifier, call in scope.items():
        print("layout", identifier, definitions[identifier]["selector"], call["source"], call["sections"])
```

### Reading `renderer.layout` records

- `sections` lists zero-based physical Word section indices in call order (the first element corresponds to `ctx.is_first`).
- `section_ids` maps decimal physical section strings to differing logical `section_id`s (or `null` if unowned). Map any physical index with `record.get("section_ids", {}).get(str(index), index)`.
- `report` maps physical index strings to nonempty per-section statistics. It is omitted when no section supplies statistics.
- Unused layouts are omitted. On failure, `engine.trace.layouts` retains `status: "failed"`, `failed_section`, `error` and the reports collected so far.

### Read post-publication outputs and diagnostics

Read `outputs` even when `status` is `failed`. For example, a hook can save a PDF and return its path but supply an invalid count in `ctx.report`. The same record then contains the PDF path and a diagnostic.

```python
for step in data["hooks"].get("post-publish", []):
    for name, call in step.items():
        if call["status"] == "failed":
            print(name, call["diagnostic"]["message"])
        for output in call.get("outputs", []):
            print(name, output)
```

---

## Structured diagnostics (`--json`)

The CLI checks the complete response before writing it. Extension option choices and style values must use finite numbers. Invalid data produces a failure response with a field location and exit code `1`. The CLI never emits `NaN` or `Infinity` as JSON numbers.

With `--json` the CLI writes one UTF-8 JSON object to stdout on exit codes `0`, `1` and `2`. Ordinary plugin `print()` calls and human progress go to stderr. `diagnostics` lists the primary failure first, followed by related errors. `warnings` contains recoverable issues. Check it even when `ok` is `true`.

A successful `parse --json` response includes `source` and `profile`. Once [`parse -o`](./cli#parse-output) writes the AST, `output` gives its absolute path even if input cleanup later fails. An existing file alone never sets `output`. The file uses Pandoc’s own JSON format. The CLI schema version applies to stdout only. A parse creates no `.build.json` report. When a callback warns, `parse` adds `warnings` to the result even if a later check fails.

[Exit codes](./cli) `1` and `2` both set `ok` to `false`. For an argument error, `command` identifies the recognized command, such as `inspect pipeline`. Read each item in `diagnostics` and branch on its `code`. The wording of `message` can vary by Python version. Here `parse` found a Hook in the wrong stage.

```json
{
  "schema_version": 3,
  "command": "parse",
  "ok": false,
  "diagnostics": [
    {
      "code": "wrong_hook_stage",
      "message": "...",
      "path": "manuscript/main.md",
      "input": {"provider": "filesystem", "identity": null},
      "field": "build.post-parse",
      "hint": "..."
    }
  ]
}
```

`path` identifies a file or package resource. `field` names the setting within it. For example, a misspelled build option in an entry profile gives `path` = `manuscript/main.md` and `field` = `profiles.preview.build.typo`. YAML syntax errors name the actual defaults file, nested include or `package::path`. A bad reference points to its declaring file and a field such as `include` or `include[1]`. Checks that require the merged values use the current source as their location.

Plugin failures have `stage: "plugin"` and identify the factory in `extension`. A failed import or lookup reports `plugin_load_error` at `plugins[i].factory`. A factory or `install()` failure reports `plugin_init_error` at `plugins[i]`. For Python syntax errors, `path` points to the source file and `line` and `column` give the position when available. The CLI also shows the cause during dynamic `--help`. In Python, inspect `error.__cause__` for the original exception. A plugin's own `DiagnosticError` keeps its code and location.

[Pipeline inspection](./cli#inspection-diagnostics) puts preview conflicts and warnings from executed callbacks in `warnings[]`. Blocking errors go in `diagnostics[]`. Read `coverage.executed` and `coverage.planned` to distinguish completed steps from planned ones. The quick preview stops before `pre-render`. Use `--final` to collect warnings from that queue, Transform and deferred callbacks. Write and Layout callbacks run only during a build. If the input provider fails to close, `coverage.executed` and `warnings` still describe the work completed. The failed inspection returns an empty `coverage.planned`.

For a node match, inspect `warnings[].match` or `diagnostics[].match`. Its `ast_stage` identifies preview (`post-parse`), Transform selection (`pre-render`) or final Write and Layout selection (`final`). Locate the node by `index`, `node`, `id`, `classes` and `ancestors`. For `rule_conflict` use `match.key` and, for Transform, `match.when` to find the affected group in `candidates`. The leaders have `reason: "equal_priority"` and no winner. Python exposes the same data in `DiagnosticError.match`.

### Which files did this build write? {#build-outputs}

`typeast render manuscript/main.md --json` and `typeast publish manuscript/main.md --json` include three fields once a build starts. An argument error (exit `2`) occurs before any build.

| Field | How to use it |
| --- | --- |
| `stage` | Last workspace stage entered, one of `INIT`, `LOAD`, `PARSE`, `RENDER` or `PUBLISH`. A diagnostic’s own `stage` can be more specific, such as `post-publish`. |
| `outputs` | Ordered `{name, path}` records from this invocation. The names `Intermediate`, `DOCX` and `Report` identify the retained copy, actual DOCX and matching report. A hook’s `PostPublishResult.outputs` follow the report, labeled by file extension or hook name. |
| `warnings` | Structured warnings up to the stopping point. An empty list means none were recorded. `--quiet` leaves them intact. |

A successful `render` might return the following result.

```json
{
  "schema_version": 3,
  "command": "render",
  "ok": true,
  "diagnostics": [],
  "stage": "RENDER",
  "outputs": [{"name": "DOCX", "path": "/work/output/preview.docx"}],
  "warnings": []
}
```

On exit `1`, read `outputs` before opening a file. A failure before writing leaves it empty, even when a previous run left a report marked `completed`. A retained intermediate can survive a later failure. A failed initial report write leaves the pair out of `outputs` and emits no rename warning. Check `diagnostics` for any rollback failure. After a `post-publish` failure the list includes the committed DOCX and report, earlier outputs and any paths registered by that call before statistics failed validation. Check the report’s `status` and `hooks.post-publish` entries. When a file is busy, use the numbered path returned by this run.

Read the entire `diagnostics` array. If output or report encoding fails and the input provider also fails to close, the original error and its related diagnostics precede the cleanup error. The latter has `stage` set to `input` and `extension` set to the provider name. Use each item’s `input` to distinguish revisions. The top-level `stage` still names the last build phase reached.

### Locate a rule or deferred callback {#rule-origin}

When a Transform, Write or Layout callback warns or fails, the engine adds `origin` to the diagnostic. For a [deferred callback](../extending/lifecycle-and-hooks#rule-origin), `stage` is `"defer"` and `extension` holds the full identifier of the registering Transform, such as `transform::collect`. Its `origin.stage` is `"transform"`. The top-level `path` defaults to the matched source. An explicit path supplied to `ctx.warn()` or `DiagnosticError` takes precedence and uses the same input mapping, even when the plugin reports a value from another file.

`origin` records `identifier`, `stage`, `name`, `plugin`, `selector`, `node`, `index` and `id` at rule entry. Transform indices refer to the traversal after `pre-render`. Write and Layout indices refer to the final AST. An index distinguishes repeated occurrences within one pass. The object omits document text, custom attributes and plugin state. Python exposes `DiagnosticError.origin` as a dictionary or `None`.

If final validation fails after several matches scheduled work, the engine reports `stage="defer"` without choosing an `extension` or an `origin`. A single registering match can be identified. Planning failures use `match` as described above.

### DOCX Writer diagnostics {#writer-events}

On conversion failure the Writer raises `DiagnosticError` with `code: pandoc_conversion_failed` and `stage: writer`. When available, `pandoc_event` records the Pandoc event name, such as `CouldNotConvertTeXMath`, `CouldNotFetchResource` or `CiteprocWarning`. The final AST can identify the source chapter by formula, image or citation. Check `path` and `field` (`Math`, `Image` or `Cite`). Ambiguous matches across files fall back to the entry. A process failure before logging retains stderr. A Writer failure before publication produces no new build report.

One Pandoc run can report several problems. The CLI prints the primary error and the entries in `error.related` in order, even with `--quiet`. In Python, iterate over `(error, *error.related)` and read each item’s own `path`, `field` and `pandoc_event`.

Structured warnings from a nested render appear in the parent report's `warnings` and progress events. `input.identity` identifies the input that issued the warning. The calling hook supplies `input.role`. A review baseline keeps `baseline` and its own commit even if the target is another Git revision.

### Locate a failure in a selected input {#input-diagnostics}

Once the workspace has selected an input, read `input` alongside `path` in structured diagnostics. In-place inputs keep their host paths. Only files inside a relocated tree use `/` paths relative to that tree. Files outside it retain their original paths. Errors before input selection, such as argument errors, can omit `input`.

| Field | Meaning |
| --- | --- |
| `input.provider` | Registered provider name, such as `filesystem` or `git` |
| `input.identity` | Version identified by the provider, such as a full commit hash. Live inputs use `null` |
| `input.selector` | Requested selector when opening failed, or the selector of a live input when supplied |
| `input.role` | Optional purpose of a nested input, supplied by the calling hook |

Suppose a chapter in the [review baseline](../builtins/git-review) declares `classes: chapter`. The parser expects a list such as `classes: [chapter]`. In this `publish` diagnostic, `input.identity` identifies the commit containing the invalid value.

```json
{
  "code": "invalid_classes",
  "field": "classes",
  "path": "manuscript/body.md",
  "stage": "parser",
  "extension": "composable-markdown",
  "input": {
    "provider": "git",
    "identity": "0123456789abcdef0123456789abcdef01234567",
    "role": "baseline"
  }
}
```

This mapping covers `diagnostics[]` and `warnings[]` from `parse`, `inspect pipeline`, `render` and `publish`, warnings in build reports, and `diagnostic` entries for failed calls in `hooks.post-publish`. The report's top-level `input` describes the target. In Python, read [`DiagnosticError.input`](./python-api#input-errors).

### Diagnostic codes {#diagnostic-codes}

#### Errors and preview conflicts

The planner can report `rule_conflict` and `layout_conflict` as warnings on the `post-parse` preview. Both block execution when found during actual selection. Use the containing array to distinguish them.

| Code | What to check |
| --- | --- |
| `invalid_arguments` | Exit code `2`. Use `message` and `hint` to check required arguments, flag names, allowed values and conflicting options |
| `output_rollback_failed` | Check the DOCX at `path` and its permissions. If the preceding error points to the report, the two files may be out of sync. Release file locks before republishing. |
| `output_exists`, `scaffold_error` | Choose an unused JSON path for `parse -o` or an unused DOCX path for `render`. For `init`, check existing settings, starter files and permissions. |
| `invalid_output` | Use a `.docx` path with `-o` for `inspect pipeline`, `render` and `publish`. |
| `pandoc_unavailable` | Check `pypandoc-binary` and `PYPANDOC_PANDOC` |
| `pandoc_conversion_failed` | Check the [Writer event](#writer-events), source and message. |
| `resource_changed` | File contents changed since the reference was first captured at parse or save time. Restore the original file for reproducibility. |
| `resource_missing`, `resource_unreadable` | Fingerprinting failed. Check the file and read permissions. |
| `workspace_not_found`, `invalid_workspace`, `invalid_toml` | `pyproject.toml` path, TOML syntax, `[tool.typeast]` structure, and field types |
| `template_io`, `invalid_template` | Check file access, front matter, YAML syntax and `include` paths. Circular YAML includes give `invalid_template`. |
| `invalid_source`, `invalid_source_result` | Check `typeast.context.source`, avoid overriding an already loaded source and return a `Template` from `pre-parse`. |
| `invalid_parser` | Provide a nonempty parser name |
| `invalid_params`, `invalid_classes` | Check the `params.<kind>.<name>` mappings, typed fence, Div attributes and `classes` list |
| `invalid_build_option`, `invalid_docx_option` | Inspect `field` for an invalid workspace output setting, unrecognized DOCX key or malformed value |
| `unknown_option`, `invalid_option` | `init` option or declared extension CLI flag, type, and allowed choices |
| `unknown_input`, `invalid_input`, `missing_source` | Input provider name, selector, and entry file path |
| `unknown_parser`, `unknown_transform`, `unknown_write`, `unknown_layout`, `unknown_hook` | Verify the extension catalog and parameter namespace for this workspace |
| `wrong_hook_stage`, `inactive_hook` | Check the hook queue, profile and `--skip-hook` |
| `missing_parser` | Select a parser or set `default_parser` on the pipeline |
| `duplicate_rule` | Two rules in one stage claim the same parameter path. Rename one and use a shared `key` for alternatives. |
| `ambiguous_rule`, `unknown_rule` | Choose a listed `type::name` from `typeast inspect renderer --json` |
| `invalid_selector`, `rule_conflict` | Check selector syntax, keys and priorities |
| `unknown_profile`, `invalid_profile`, `unknown_build_option`, `invalid_queue`, `invalid_override` | Profile name (no nested `build.profile`), `build` keys/list types, `--set` path/YAML value, or API `overrides` |
| `frozen_entry_config` | A callback or caller changed a reserved entry setting after LOAD. Check `field` and set the option before parsing. |
| `template_cycle` | Break a `.compose` cycle or recursive parser call |
| `invalid_parsed_document`, `invalid_parsed_options`, `input_mismatch` | Restore a complete [snapshot](./python-api#restore-parse), set build options at parse time and reopen the same input identity. |
| `duplicate_reference`, `unknown_reference`, `reference_conflict` | Check IDs and empty links in the assembled document. Reserve `provide.numbered-references` for [the indexing hook](../builtins/numbered-references). |
| `plugin_load_error`, `plugin_init_error` | Local plugin `path` and relative imports, external package install, `module::callable` factory, and `options` |
| `documentation_error` | Package name, `docs` resource path, and UTF-8 encoding |
| `unknown_style_set` | Choose a registered name from `typeast inspect styles` |
| `validation_error`, `extension_failed`, `io_error` | Follow `stage`, `extension`, and `path` to locate the failing callback or I/O error |
| `invalid_post_publish_result` | Check `field` for `result`, `result.message`, `result.outputs` or an item such as `result.outputs[1]`. If any part of the result is invalid, Typeast registers none of its paths and keeps valid statistics in `report`. |
| `invalid_ast`, `invalid_transform_result` | Use `field` and `stage` to locate the malformed node. |
| `invalid_parser_result` | Check the parser named by `extension` and the source in `path`. For `pandoc-api-version`, check the version array and [compatibility across parsers](./python-api#parser-document). |
| `ambiguous_node` | A content node occupies two positions. Check the reported source and use `copy.deepcopy` for each additional occurrence before saving or rendering. |
| `unsupported_write_target`, `docx_mapping_invalid`, `invalid_write_result` | Check the target type, mapped Word range and Write callback return value |
| `invalid_docx`, `read_only_violation` | [DOCX package check](../extending/word-and-postprocess#docx-integrity) (including footnote picture relationships) or modified bytes from a `read_only=True` hook |
| `invalid_section_mark` | Check the boolean `exclusive` and the [`page_break` choices](/builtins/section) in Transform |
| `section_overlap` | Keep one mark per node. Remove a nested mark when either range is exclusive |
| `partial_section` | Move the Layout or local `docx` setting to a complete section, or mark the Div in Transform |
| `duplicate_section_export` | Export each key once per logical section. For different chapter titles, mark each chapter |
| `layout_conflict`, `invalid_layout_params`, `invalid_section_boundary`, `invalid_section_export` | Check overlapping write targets, options, document-level Divs and section exports |
| `layout_failed`, `invalid_pagination` | Check the Layout callback and the pagination function returned by the Word layout hook. |
| `word_unavailable`, `word_automation_failed` | Check Windows desktop Word, `typeast[word]` and the operation identified by `field`. |
| `word_layout_unstable`, `word_verification_failed` | Check pagination convergence and the saved field results after reopening the document. |

#### Non-blocking warnings

These codes are built in. Extensions can supply their own codes via [`ctx.warn()`](../extending/lifecycle-and-hooks#callback-warnings). Use `code` for automation, `message` for the reader and `hint` for a suggested fix.

| Code | What to check |
| --- | --- |
| `output_renamed` | `path` is the requested DOCX. `actual_path` is the numbered file that was saved. Use its matching report from `outputs`. |
| `unused_override` | An explicit Renderer override did not match. Check `field` and the selectors on the final tree. |
| `ignored_raster_settings` | Check the [SVG metadata](../builtins/svg-rasterize) in `path`. Inspect `svg-rasterize.report.images` for the resulting pixel dimensions. |
| `invalid_image` | The original image bytes are preserved. Check the DOCX media part in `field` and the source in `message`, then review the result in Word or PDF. See [picture display warnings](./docx-options#picture-warnings). |
