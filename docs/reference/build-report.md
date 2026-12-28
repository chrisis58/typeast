# Build Report & Diagnostics

Typeast emits two structured JSON formats designed for CI pipelines, scripts, and AI coding agents:

1. **`.build.json`** written beside every published DOCX by `typeast publish`.
2. **`--json` stdout payloads** emitted by `typeast init . --json`, `typeast check manuscript/main.md --json`, and `typeast inspect ... --json`.

## Build report (`.build.json`)

Only `publish` writes a matching `.build.json` alongside the actual output path (including numbered fallbacks).

::: warning Review before sharing
Build reports may contain local filesystem paths. Review or exclude `.build.json` files before publishing or committing them. Keep sensitive data out of `ctx.report` and `ctx.section.export`.
:::

### Key top-level sections

- `build_profile` names the effective profile, or `null` when no profile was selected.
- `status` is `running` while post-publication actions are pending, then `completed` or `failed`. With an empty queue the first report is final.
- `warnings` appears when the core writer issues a warning. Each entry contains `code`, `message`, `path`, `field` and `hint`. An [`invalid_image` warning](./docx-options#picture-warnings) can accompany `status: completed`. Inspect `field` for the DOCX media part and `message` for the image source when available. Hook-specific warnings remain in the hook's report.
- `elapsed_seconds` measures the build from input selection through the last attempted action, including PDF export. The CLI uses this value for the final publish duration. `generated_utc` dates the report snapshot.
- `stage_timings_seconds` records the five consecutive workspace stages. Rich uses the same durations for completed stages. Their sum equals `elapsed_seconds` up to rounding.
- `timings_seconds` groups operations by name. Repeated calls contribute to one total such as `Post-publish: export-pdf`. Use `hooks` for individual calls. Nested measurements overlap, so adding them can double-count time.
- `style_sets` — sorted, unique names of actually active style sets (more authoritative than preflight because `pre-render` hooks can alter bindings).
- `parsers` — parser calls in start order (`source`, `status`, `elapsed_seconds`, `report`). Joint reads record one `composable-markdown` call with the number of leaf occurrences in `report.sources`.
- `hooks` — executed hooks grouped by stage in execution order (repeated steps are timed separately).
- `renderers` — invocation tree in document order rooted at the entry renderer.
- `layouts` — executed layout bindings in declaration order, aggregating calls per binding across covered physical Word sections.
- `post_publish` records post-publication actions and their derived `outputs`. Failed actions include an `error` message and a structured `diagnostic`.
- `intermediate_output` — retained intermediate path when `--keep-intermediate` is passed.

When the command selects an input, the report includes `input.provider` and `input.identity`. For `--input git:HEAD` the identity is the resolved full commit hash. Builds from working files omit this field.

In the `hooks.pre-publish` array, [Git review](../builtins/git-review) records `target_profile` and `base_profile` in `git-review.report`. A value of `null` denotes base settings. If the baseline lacks the selected profile, the report also includes `profile_fallback: missing-in-base`.

### Reading stage timings

| Stage | Included work |
| --- | --- |
| `INIT` | Select the input, initialize the workspace and check Pandoc |
| `LOAD` | Load the entry template and resolve its profile |
| `PARSE` | Run `pre-parse`, parse the document, scan the AST and finish `post-parse` |
| `RENDER` | Run `pre-render`, validate bindings, render the AST, run deferred callbacks, write and lay out the DOCX, then run `post-render` |
| `PUBLISH` | Retain any requested intermediate file, run `pre-publish`, write the output and run `post-publish` |

For example, SVG rasterization in `pre-render` contributes to `Render document` and its parent stage `RENDER`. Each `Post-render: <name>` operation is also part of `RENDER`. To measure parser callbacks alone, read `parsers`. To measure parsing through the last `post-parse` hook, read `Parse document`.

A `running` report shows `PUBLISH` up to the first snapshot. The final snapshot includes completed and failed post-publication actions and excludes the time spent serializing that snapshot. A nested render, such as a Git comparison, counts toward the calling hook's stage without restarting the outer stage clock.

### Reading a publication result

Post-publication hooks can read the initial report at `ctx.build_report`. Typeast replaces that snapshot when the queue finishes or fails. A failed action stops the queue and leaves the published DOCX in place. Read `post_publish` for the error and `hooks.post-publish` for the failed call's time and partial report. A failure before publication preserves any previous DOCX and report.

| Field | What it establishes |
| --- | --- |
| `word_toc_update` | Directory field refresh. `pending` means directories still need an update. A document without directories gets `not-applicable`. |
| `word_export` | Word session results, including pagination and saved cache verification. `timings_seconds` groups operations and `pass_history` explains each layout pass when a refresh ran. |
| `word_navigation` | Validation of links and bookmarks on the published file. It starts at `not-run` even when Word refreshed all directories. A [post-publication check](../extending/word-and-postprocess#navigation-checks) can report `passed`, `failed` or `not-applicable`. |

For [SVG rasterization](../builtins/svg-rasterize), inspect `svg-rasterize.report.images` in `hooks.pre-render`. Each entry gives the source, actual PNG dimensions, the sizing method and any ignored settings.

### Example excerpt

```json
{
  "elapsed_seconds": 2.4,
  "stage_timings_seconds": {
    "INIT": 0.1,
    "LOAD": 0.05,
    "PARSE": 0.5,
    "RENDER": 1.5,
    "PUBLISH": 0.25
  },
  "timings_seconds": {
    "Parse document": 0.5,
    "Render document": 1.3,
    "Post-render: format": 0.2
  },
  "parsers": [
    {"composable-markdown": {"source": "intro.md", "elapsed_seconds": 0.02, "status": "completed", "report": {}}}
  ],
  "hooks": {
    "post-parse": [
      {"normalize": {"elapsed_seconds": 0.12, "status": "completed", "report": {}}},
      {"expand-macros": {"elapsed_seconds": 0.35, "status": "completed", "report": {"expanded": 3}}}
    ]
  },
  "renderers": [
    {
      "markdown": {
        "source": "intro.md",
        "elapsed_seconds": 0.03,
        "status": "completed",
        "section_role": "container",
        "section_id": null,
        "exports": {},
        "report": {},
        "children": [
          {"callout": {"source": "intro.md", "div_id": "tip", "section_role": "leaf", "section_id": 0, "elapsed_seconds": 0.01, "status": "completed", "exports": {}, "report": {"kind": "tip"}}},
          {"callout": {"source": "intro.md", "div_id": "", "section_role": "leaf", "section_id": 1, "elapsed_seconds": 0.02, "status": "completed", "exports": {}, "report": {"kind": "note"}}}
        ]
      }
    }
  ],
  "layouts": [
    {"label": {"source": "parts/notes.md", "sections": [2, 3], "section_ids": {"3": 2}, "elapsed_seconds": 0.002, "report": {"2": {"labels": 3}}}}
  ]
}
```

### Traversing the `renderers` tree in execution order

Children run before parents. A renderer's `elapsed_seconds` measures its own callback. Invocations that use [`ctx.defer()`](../extending/lifecycle-and-hooks#deferred-rendering) also record `deferred.count`, `deferred.elapsed_seconds` and `deferred.status`. If a callback fails, inspect `engine.trace.renderers` for the invocation and its `deferred.error`.

```python
def renderer_calls(nodes):
    for node in nodes:
        name, record = next(iter(node.items()))
        yield from renderer_calls(record.get("children", ()))
        yield name, record


for name, record in renderer_calls(data["renderers"]):
    print(name, record["source"], record["report"])
```

### Reading `layouts` records

- `sections` lists zero-based physical Word section indices in call order (the first element corresponds to `ctx.is_first`).
- `section_ids` maps decimal physical section strings to differing logical `section_id`s (or `null` if unowned). Map any physical index with `record.get("section_ids", {}).get(str(index), index)`.
- `report` stores non-empty per-section `ctx.report` mappings keyed by physical index string.
- Unused layout bindings are omitted. On failure, `engine.trace.layouts` retains `status: "failed"`, `failed_section`, `error`, and reports collected up to failure.

---

## Structured diagnostics (`--json`)

`typeast init . --json`, `typeast check manuscript/main.md --json`, and all `typeast inspect ... --json` queries print a single UTF-8 JSON object to stdout (plugin `print()` calls are redirected to stderr):

```json
{
  "schema_version": 1,
  "command": "check",
  "ok": false,
  "diagnostics": [
    {
      "code": "wrong_hook_stage",
      "message": "...",
      "path": "manuscript/main.md",
      "field": "build.post-parse",
      "hint": "..."
    }
  ]
}
```

### Diagnostic codes {#diagnostic-codes}

#### Fatal error codes (`diagnostics[]` / `DiagnosticError`)

| Code | What to check |
| --- | --- |
| `output_exists`, `scaffold_error` | Existing `[tool.typeast]`, directory or starter path conflict, or workspace generation failure |
| `workspace_not_found`, `invalid_workspace`, `invalid_toml` | `pyproject.toml` path, TOML syntax, `[tool.typeast]` structure, and field types |
| `invalid_template` | Template error, including YAML syntax in `defaults.yml`, included files, or Markdown front matter |
| `invalid_params`, `invalid_renderer_params` | `params.<kind>.<name>` structure, `.typeast-params` mapping, key types, Div attribute conflicts, or extension value rules |
| `unknown_option`, `invalid_option` | `init` option or declared extension CLI flag, type, and allowed choices |
| `unknown_input`, `invalid_input`, `missing_source` | Input provider name, selector, and entry file path |
| `unknown_parser`, `unknown_renderer`, `unknown_layout`, `unknown_hook`, `wrong_hook_stage`, `inactive_hook`, `unknown_style_set` | Extension catalog under the same `--config`, hook stage, profile queues, and `--skip-hook` |
| `missing_parser`, `missing_renderer` | Specify a registered handler when a standalone `RenderPipeline` cannot infer a default |
| `unknown_profile`, `invalid_profile`, `unknown_build_option`, `invalid_queue`, `invalid_override` | Profile name (no nested `build.profile`), `build` keys/list types, `--set` path/YAML value, or API `overrides` |
| `frozen_entry_config` | A callback mutated a reserved entry setting (`build`, `profiles`, `include`) after load—check callback and `field` |
| `template_cycle` | Circular `.compose` or YAML `include` reference |
| `plugin_load_error`, `plugin_init_error` | Local plugin `path` and relative imports, external package install, `module::callable` factory, and `options` |
| `documentation_error` | Package name, `docs` resource path, and UTF-8 encoding |
| `extension_failed`, `io_error` | Follow `stage`, `extension`, and `path` to locate the failing callback or I/O error |
| `invalid_ast`, `invalid_parser_result`, `invalid_renderer_result` | Follow `field` to the malformed Pandoc node in the parser, hook, renderer, or deferred edit |
| `invalid_docx`, `read_only_violation` | [DOCX package check](../extending/word-and-postprocess#docx-integrity) (including footnote picture relationships) or modified bytes from a `read_only=True` hook |
| `layout_conflict`, `invalid_page_boundary`, `missing_section` | Overlapping layout `writes`, page breaks inside cells/footnotes, or `ctx.section.export` in an unowned container |

#### Non-blocking warning codes (`warnings[]` in `.build.json`)

| Code | What to check |
| --- | --- |
| `invalid_image` | Embedded picture in the DOCX is empty, unreadable, or malformed SVG—bytes are preserved; check `field` (media part) and `message` (source path) and review in Word or PDF. See [Picture display warnings](./docx-options#picture-warnings). |
