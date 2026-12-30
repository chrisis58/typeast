---
title: Working with AI Agents
description: Set workspace conventions, choose the right build step and verify edits with offline help, JSON diagnostics and build reports.
---

# Working with AI Agents

Keep prose in Markdown and shared formatting in YAML so authors can review each change in Git. For a Word copy with changes marked, enable [`git-review`](/builtins/git-review). Agents can use the JSON output of `parse` and `inspect` to check edits.

## Set up collaboration

`typeast init .` creates a root `AGENTS.md`. The `manuscript` and `plugin` starters add instructions for their own directory. `combined` adds both. Customize the files your starter generates.

| File | What to record there |
| --- | --- |
| `AGENTS.md` (workspace root) | Environment manager (`uv`, Poetry, Conda/venv), build commands, cleanup rules, and handoff expectations |
| `manuscript/AGENTS.md` | Writing style, terminology, chapter organization, citation conventions, and facts agents must not alter |
| `src/AGENTS.md` | Plugin architecture, `params`/`provide` conventions, preset packaging, and isolated test commands |

Agents can draft, reorganize chapters, fix syntax or layout and run the build through the phase they need. Authors decide which changes to keep by reviewing the diff in Git or the Word annotations from `git-review`.

---

## How to check an edit

Start with the installed version and the workspace’s own conventions. Run commands from the workspace root. Substitute the actual entry path if it differs from `manuscript/main.md`. For a plugin-only project, run document commands in a workspace that uses the plugin.

### 1. Discover the workspace before editing

Check which files, profiles and extensions are in use.

1. Read the root `AGENTS.md` and any instructions in the directories you will edit.
2. Find `source-root`, `output-dir`, `defaults` and `plugins` in `[tool.typeast]` in `pyproject.toml` or the file selected by `--config`. Read the configured defaults and the entry’s front matter.
3. `typeast inspect --builtins --json` lists the installed built-ins without loading local plugins. In a trusted workspace, use the commands below to include its plugins. Pipeline inspection runs the parser and AST hooks through `post-parse` even without `--final`.

```sh
typeast inspect --json
typeast inspect renderer transform::section --json
typeast inspect hooks git-review --json
typeast inspect pipeline manuscript/main.md --json
```

Prefix these commands with `uv run` or `poetry run` as appropriate. In an active Conda or virtual environment, run `typeast` directly. If the entry defines profiles, pass the same `--profile NAME` and overrides to inspection and publication.

### 2. Choose a command and read its output

Every document command (`inspect pipeline`, `parse`, `render`, `publish`) requires an explicit Markdown template path (omitting it exits with code `2`).

| Task | Recommended command | Notes |
| --- | --- | --- |
| Discover extensions & CLI flags | `typeast inspect --json` | Lists `inputs`, `parsers`, `renderer`, `styles`, `hooks` |
| Read extension help | `typeast inspect hooks git-review --json` | Read `detail.documentation` and, if present, `detail.cli`. `inspect styles NAME --json` provides `detail.styles` and `detail.rules` instead. |
| Inspect effective queues & rules | `typeast inspect pipeline manuscript/main.md --explain "Table" --json` | Shows `queues`, `parts`, `rules`, `explain`, `requires_word` after `post-parse` |
| Trace final matches | `typeast inspect pipeline manuscript/main.md --final --explain "Table" --json` | Runs AST callbacks, which can have side effects. Compare `explain_post_parse` and `explain`. |
| Parse an edit | `typeast parse manuscript/main.md --json` | Runs through `post-parse` and checks AST structure and source parameters |
| Check composed IDs or reference text | `typeast parse manuscript/main.md -o output/review.json --json` | Choose an unused path. Check `ok`, then read the [Pandoc AST](../reference/cli#parse-output) at `output` |
| Fast DOCX render (no publish hooks) | `typeast render manuscript/main.md -o output/proof.docx --progress plain` | Runs through `post-render`. The target path must not exist yet |
| Publish with a profile | `typeast publish manuscript/main.md --profile draft --progress plain` | Only use `draft` if defined. Check `queues` and `requires_word` first. The name does not disable Word or Git review. |
| Full publication | `typeast publish manuscript/main.md --progress plain` | Writes DOCX + `.build.json`. Use `--skip-hook git-review` for a clean copy |
| Preview cleanup | `typeast clean --dry-run` | Always preview before `typeast clean` |

For a local edit, [parse](../reference/cli#parse) the chapter if it is a valid entry. Parse the full entry when shared defaults, composition or cross-chapter references change. Use the intended profile and overrides. Inspect rule matches with `inspect pipeline` and add `--final` for Transform or `defer` changes. If you need a DOCX, run `render` or `publish` directly. Each already includes PARSE.

#### Streams and exit codes

- With `--json`, read one UTF-8 JSON object from stdout for `init`, `inspect` and `parse` on exit codes `0`, `1` and `2`. The `schema_version` is `2`. Plugin prints go to stderr. Read preview conflicts from the JSON `warnings` array even on success.
- Exit code `0` means success. On `1`, read `diagnostics` to investigate the failure or lookup miss. On `2`, follow the `invalid_arguments` hint and correct the command before changing the manuscript or configuration.
- Match Renderers by their full `identifier`, such as `write::table-header`. A [build report](../reference/build-report) has its own `schema_version: 1` and records the installed `typeast_version`.
- `render` and `publish` send progress and warnings to stderr. With redirected stdout, `--progress plain` or `--quiet`, read `DOCX: <path>` from stdout on success.

### 3. Investigate diagnostics and check the report

#### Structured errors (`--json` and `DiagnosticError`)

For [pipeline inspection](../reference/cli#inspection-diagnostics), read `coverage.executed` and `coverage.planned` before reporting what you verified. A preview can succeed with `warnings`. Confirm a suspected conflict with `--final` using the same profile and overrides before changing a selector. If it disappears, the AST callbacks resolved it. If the conflict persists, use `match.key` for a tie or compare Layout write targets for an overlap. Native callbacks still need a real build.

When `parse --json` or `inspect pipeline --json` returns `"ok": false`, review every item in `diagnostics[]`. Correct independent mistakes together. A failed callback can prevent later checks, so rerun the same query after the fix.

- Match `code` against the [diagnostic codes](../reference/build-report#diagnostic-codes).
- Use `stage` and `extension` to locate failures in a parser, rule, hook, input provider, parameter check or deferred callback.
- Check `path` and `field` for the file and precise location, such as `blocks[0]`, `build.post-parse` or `params.transform.missing`.
- For a rule failure, use [`origin.selector` and `origin.index`](../reference/build-report#rule-origin) to find the match. For `defer`, these identify the node that registered the callback. Check `path` for the file to edit. A plugin may report data from a different chapter.
- Use `hint` to choose the next check or edit.

#### Configuration and rule conflicts

- For `invalid_workspace`, `invalid_toml`, `invalid_template`, `unknown_profile`, `wrong_hook_stage` or `inactive_hook`, check the TOML, YAML includes, entry front matter and effective queues. For `frozen_entry_config`, move changes to `build`, `profiles` or `include` into the source or the overrides passed before LOAD.
- For `rule_conflict`, inspect `match.ast_stage`, `match.ancestors` and `match.candidates` and compare rules by key. Check `layout_conflict` against the declared write targets. Run `render` or `publish` to exercise Write, Layout and DOCX checks.

#### Publication status and warnings

Use the actual published path to find the report. For example, `main-1.docx` has `main-1.build.json`. If rendering fails, an existing report may belong to an earlier build.

| Field in `.build.json` | What the agent should check |
| --- | --- |
| `status` | Wait for `completed`. A `running` report is provisional. If `failed`, the DOCX was written but a later action failed. Check `post_publish` for `error` and `diagnostic`. |
| `warnings` | Report each affected media part (`field`) and source clue (`message`) for `invalid_image`. Preserve the original image for the author to check. |
| `word_toc_update` | `pending` means Word still needs to refresh the table of contents or figures. `not-applicable` means there are no `TOC` fields. See `word_export` to check whether Word ran. |
| `word_navigation` | The initial value is `not-run`. A check registered with `@hook.post_publish` can report `passed`, `failed` or `not-applicable`. |
| `hooks` & `post_publish` | Verify expected hooks actually ran and check their `report` payloads and `outputs`. |
| `stage_timings_seconds` | The durations of `INIT`, `LOAD`, `PARSE`, `RENDER` and `PUBLISH` add up to `elapsed_seconds` within rounding error. |

### 4. Edit the manuscript

- Preserve the author’s facts, numbers, citations, quotations and conclusions. Flag anything you cannot verify. Keep unrelated changes in the working tree.
- Use standard Markdown for content and `docx.styles` in `manuscript/defaults.yml` for shared formatting.
- Put `[Title](chapters/foo.md){.compose}` in a paragraph of its own, with blank lines around it. It belongs at document level or inside a document-level Div. Keep it outside lists. Resolve images and attachments relative to the chapter that declares them.
- Choose where to put each setting.
  - Put shared fields such as `title`, `author` and `lang` in the top level of the front matter.
  - Put private extension settings in `params.<kind>.<name>.<key>`.
  - Use `provide.<namespace>.<key>` for values that nested scopes inherit.
  - Set queues and output options in the entry’s `build` section or its defaults. Composition ignores a child chapter’s `build` settings.
- Keep irreplaceable files outside `output-dir`. `typeast clean` removes **everything inside it**. Preview the list with `typeast clean --dry-run`. Commit generated `.docx`, `.pdf` or `.build.json` files only when requested.
- If `requires_word` is `true` and desktop Word is unavailable, use `render` for an intermediate DOCX. For publication, choose a profile without Word steps or repeat `--skip-hook NAME` for each unavailable step. Omit flags for skipped hooks, inspect the revised queue and tell the author which steps you skipped.

### 5. Test plugins and presets

Check both local loading and the installed package when you edit a plugin in `src/`.

- Import `renderer`, `hook` and [`toolkit`](../reference/python-api#toolkit) from `typeast`. Use the [decorator reference](../reference/python-api#decorators) to choose a selector rule or a queued hook.
- Declare plugins under `[[tool.typeast.plugins]]`. Use relative imports such as `from .renderer import add_label` and register callbacks in `Plugin.install(engine)`.
- Read ordinary fields with `ctx.meta.get(...)`, private options with `ctx.meta.param(...)` and inherited values with `ctx.meta.inject(..., default=...)`. Declare typed flags with `CliOption`. Validate values received from YAML and Python as well.
- In `post-parse` and `pre-render`, use `ctx.select(...)`, edit `ctx.ast` in place and return `None`. Read entry-relative files with `ctx.resource_base / "plot.png"`. Keep references relative during parsing. Plugins recreate [temporary resources](./what-is-typeast#temporary-resources) at render time as needed and clean up after use.
- Use `ctx.template.path` for the template in a Parser and `ctx.path` for the matched node’s source in a Renderer rule. Locate plugin assets with `toolkit.resource_path(__file__, ...)`. Encode an absolute local image path with `toolkit.image_target(path)`. A read-only DOCX hook must preserve `ctx.data`.
- Pass JSON-compatible data between phases through AST nodes, metadata or scoped parameters. Avoid plugin instance fields and globals. Use `copy.deepcopy` when repeating blocks to avoid `ambiguous_node`.
- Declare local plugin inputs with [`ctx.resources.add(...)`](../extending/lifecycle-and-hooks#snapshot-dependencies) during PARSE. Verify cross-process resume with `ParsedDocument.from_json(parse(source).to_json(), config=...)` (`typeast.schema_version: 4`) and `render_bytes(...)`.
- Include the plugin’s resources in `[tool.setuptools.package-data]`, for example `presets/*.yml`, `docs/*.md` and `assets/*`. For bilingual help, set `docs="pkg::docs/topic.md"` and package both `topic.md` and `topic.zh-CN.md`.
- Run `unittest` with synthetic manuscripts in `TemporaryDirectory()`. Before distribution, run `uv build --wheel` and install the wheel in a clean environment. Check the registered rule with `typeast inspect renderer transform::reading-note --json` (substitute your own identifier) and load a preset with `include: <pkg>::presets/...`.

### 6. Find documentation without a local installation

Use the Markdown index to find individual topics or download the full guide for offline reading.

- Markdown index in [English](https://chrisis58.github.io/typeast/llms.txt) and [Simplified Chinese](https://chrisis58.github.io/typeast/zh-CN/llms.txt)
- Full guide in [English](https://chrisis58.github.io/typeast/llms-full.txt) and [Simplified Chinese](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)

Each topic in `llms.txt` links directly to a Markdown file (`.md`).
