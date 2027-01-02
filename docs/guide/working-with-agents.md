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
| `src/AGENTS.md` | Local conventions and [how to test a plugin](../extending/lifecycle-and-hooks#test-plugin) when editing its source |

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

### 2. Edit the manuscript

- Preserve the author’s facts, numbers, citations, quotations and conclusions. Flag anything you cannot verify. Keep unrelated changes in the working tree.
- Use standard Markdown for content and `docx.styles` in `manuscript/defaults.yml` for shared formatting.
- Put `[Title](chapters/foo.md){.compose}` in a paragraph of its own, with blank lines around it. It belongs at document level or inside a document-level Div. Keep it outside lists. Resolve images and attachments relative to the chapter that declares them.
- Choose where to put each setting.
  - Put shared fields such as `title`, `author` and `lang` in the top level of the front matter.
  - Put private extension settings in `params.<kind>.<name>.<key>`.
  - Use `provide.<namespace>.<key>` for values that nested scopes inherit.
  - Set queues and output options in the entry’s `build` section or its defaults. Composition ignores a child chapter’s `build` settings.
- Keep irreplaceable files outside `output-dir`. `typeast clean` removes **everything inside it**. Preview the list with `typeast clean --dry-run`. Commit generated `.docx`, `.pdf` or `.build.json` files only when requested.

### 3. Choose a command and read its output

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

If `requires_word` is `true` and desktop Word is unavailable, use `render` for an intermediate DOCX. For publication, choose a profile without Word steps or repeat `--skip-hook NAME` for each unavailable step. Omit flags for skipped hooks, inspect the revised queue and tell the author which steps you skipped.

#### Streams and exit codes

- With `--json`, read one UTF-8 JSON object from stdout for `init`, `inspect`, `parse`, `render` and `publish` on exit codes `0`, `1` and `2`. Read `warnings` when present even on success. Progress and plugin prints go to stderr.
- Exit code `0` means success. On `1`, read `diagnostics` to investigate the failure or lookup miss. On `2`, follow the `invalid_arguments` hint and correct the command before changing the manuscript or configuration.
- Match renderer rules by their full `identifier`, such as `write::table-header`. Identify the [CLI or build report format](../reference/build-report) before interpreting `schema_version`. The report’s `typeast_version` identifies the installed release.
- Run `typeast publish manuscript/main.md --quiet --json` and read [`stage` and `outputs`](../reference/build-report#build-outputs) before opening a report. A failed `post-publish` action can leave new files. If the build failed earlier, the same filename may still refer to a previous success.

### 4. Investigate diagnostics and check the report

#### Find the affected file and field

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
| `status` | Wait for `completed`. A `running` report is provisional. If `failed`, the DOCX was written but a later action failed. Check `hooks.post-publish` for `error` and `diagnostic`. |
| `warnings` | Use `stage`, `extension` and `path` to locate a plugin warning. For `ignored_raster_settings`, check the actual pixel dimensions. Report each affected media part (`field`) and source clue (`message`) for `invalid_image`. Preserve the original image for the author to check. |
| `hooks.pre-publish` | Check the `report` of `word-update` or the project’s pagination hook for refresh status, `indices` and `pages`. An absent record leaves the refresh unverified. |
| `hooks.post-publish` | Check `status`, `report` and `outputs` for each action in order. For navigation checks, verify that the checking hook ran successfully and read its findings. |
| `renderer.definitions` | Use the Transform or Write `identifier` or Layout scope key to look up the plugin and selector. |
| `stage_timings_seconds` | If a build slows down, compare it with an earlier report for the same settings to find the phase that took longer. |

### 5. Hand the change back to the author

List the files you edited, the checks you ran and anything the author still needs to verify. If you published a document, include the actual output path and outstanding warnings. A handoff after parsing alone might read like this.

> Updated the reading group schedule in `manuscript/chapters/overview.md`. `typeast parse manuscript/main.md` passed. I haven’t generated a DOCX, so the table’s page breaks still need review.

## Find documentation without a local installation

Use the Markdown index to find individual topics or download the full guide for offline reading.

- Markdown index in [English](https://chrisis58.github.io/typeast/llms.txt) and [Simplified Chinese](https://chrisis58.github.io/typeast/zh-CN/llms.txt)
- Full guide in [English](https://chrisis58.github.io/typeast/llms-full.txt) and [Simplified Chinese](https://chrisis58.github.io/typeast/zh-CN/llms-full.txt)

Each topic in `llms.txt` links directly to a Markdown file (`.md`).
