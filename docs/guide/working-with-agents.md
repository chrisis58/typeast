---
title: Working with AI Agents
description: How authors collaborate with AI coding agents in Typeast, plus a detailed operational playbook for agents covering offline discovery, JSON diagnostics, build reports, and safe editing.
---

# Working with AI Agents

Typeast is **Agent Native** by design. Manuscripts live in Markdown and formatting lives in declarative YAML. Both `parse` and `inspect` support JSON. Authors can review agent edits in Git or directly in Word using [`git-review`](/builtins/git-review).

## For authors: setting up collaboration

`typeast init .` generates scoped `AGENTS.md` files automatically so agents follow your workspace conventions without repeated prompting:

| File | What to record there |
| --- | --- |
| `AGENTS.md` (workspace root) | Environment manager (`uv`, Poetry, Conda/venv), build commands, cleanup rules, and handoff expectations |
| `manuscript/AGENTS.md` | Writing style, terminology, chapter organization, citation conventions, and facts agents must not alter |
| `src/AGENTS.md` | Plugin architecture, `params`/`provide` conventions, preset packaging, and isolated test commands |

Agents can draft, reorganize chapters, fix syntax or layout and run the build through the phase they need. Authors decide which changes to keep by reviewing the diff in Git or the Word annotations from `git-review`.

---

## Operational playbook for AI agents

The sections below are written specifically for AI coding agents operating in a Typeast workspace. Follow this workflow to inspect accurately, avoid guesswork, and report verifiable results.

### 1. Discover the workspace before editing

Never assume file layouts, profile names, or installed extensions. Inspect the workspace in this order:

1. **Read repository instructions**: Check root `AGENTS.md`, plus `manuscript/AGENTS.md` (for authoring tasks) and `src/AGENTS.md` (for plugin tasks).
2. **Read configuration**: Inspect `[tool.typeast]` in `pyproject.toml` (`source-root`, `output-dir`, `defaults`, `plugins`) and the shared YAML file (usually `manuscript/defaults.yml`).
3. **Query the live registry offline** (always prefer local CLI over memory or web docs, because it reflects the exact installed Typeast version and workspace plugins):

```sh
typeast inspect --json
typeast inspect renderer transform::section --json
typeast inspect hooks git-review --json
typeast inspect pipeline manuscript/main.md --json
typeast inspect pipeline manuscript/main.md --profile <name> --json
```

Use the workspace's configured runner: prefix with `uv run` for uv projects, `poetry run` for Poetry projects, or invoke `typeast` directly in an active Conda/venv environment.

### 2. Command selection & non-interactive flags

Every document command (`inspect pipeline`, `parse`, `render`, `publish`) requires an explicit Markdown template path (omitting it exits with code `2`).

| Task | Recommended command | Notes |
| --- | --- | --- |
| Discover extensions & CLI flags | `typeast inspect --json` | Lists `inputs`, `parsers`, `renderer`, `styles`, `hooks` |
| Read exact extension help | `typeast inspect <kind> <name> --json` | Returns `detail.documentation`, `detail.cli`, `detail.styles` |
| Inspect effective queues & rules | `typeast inspect pipeline <entry.md> --explain "Table" --json` | Shows `queues`, `parts`, `rules`, `explain`, `requires_word` after `post-parse` |
| Trace final matches | `typeast inspect pipeline <entry.md> --final --explain "Table" --json` | Runs AST callbacks, which can have side effects. Compare `explain_post_parse` and `explain`. |
| Parse an edit | `typeast parse <entry.md> --json` | Runs through `post-parse` and checks AST structure and source parameters |
| Check composed IDs or reference text | `typeast parse <entry.md> -o output/review.json --json` | Choose an unused path. Check `ok`, then read the [Pandoc AST](../reference/cli#parse-output) at `output` |
| Fast DOCX render (no publish hooks) | `typeast render <entry.md> -o <new.docx> --progress plain` | Runs through `post-render`; target path must not exist yet |
| Draft publication (skip Word/diff) | `typeast publish <entry.md> --profile draft --progress plain` | Use when workspace defines a `draft` profile |
| Full publication | `typeast publish <entry.md> --progress plain` | Writes DOCX + `.build.json`; use `--skip-hook git-review` for a clean copy |
| Preview cleanup | `typeast clean --dry-run` | Always preview before `typeast clean` |

For a local edit, [parse](../reference/cli#parse) the chapter if it is a valid entry. Parse the full entry when shared defaults, composition or cross-chapter references change. Use the intended profile and overrides. Inspect rule matches with `inspect pipeline` and add `--final` for Transform or `defer` changes. If you need a DOCX, run `render` or `publish` directly. Each already includes PARSE.

**Streams and exit codes:**

- With `--json`, read one UTF-8 JSON object from stdout for `init`, `inspect` and `parse` on exit codes `0`, `1` and `2`. The `schema_version` is `2`. Plugin output and warnings go to stderr.
- Exit code `0` means success. On `1`, read `diagnostics` to investigate the failure or lookup miss. On `2`, follow the `invalid_arguments` hint and correct the command before changing the manuscript or configuration.
- Match Renderers by their full `identifier`, such as `write::table-header`. A [build report](../reference/build-report) has its own `schema_version: 1` and records the installed `typeast_version`.
- For `render` and `publish`: progress and warnings go to stderr; when stdout is redirected or `--progress plain` / `--quiet` is used, stdout prints `DOCX: <path>` on success.

### 3. Triaging diagnostics, warnings & build reports

#### Structured errors (`--json` and `DiagnosticError`)

For [pipeline inspection](../reference/cli#inspection-diagnostics), read `coverage.executed` and `coverage.planned` before reporting what you verified. A preview can succeed with `warnings`. Confirm a suspected conflict with `--final` using the same profile and overrides before changing a selector. If it disappears, the AST callbacks resolved it. If the conflict persists, use `match.key` for a tie or compare Layout write targets for an overlap. Native callbacks still need a real build.

When `parse --json` or `inspect pipeline --json` returns `"ok": false`, review every item in `diagnostics[]`. Correct independent mistakes together. A failed callback can prevent later checks, so rerun the same query after the fix.

- Match `code` against the [diagnostic codes](../reference/build-report#diagnostic-codes).
- Use `stage` and `extension` to locate failures in a parser, rule, hook, input provider, parameter check or deferred callback.
- Check `path` and `field` for the file and precise location, such as `blocks[0]`, `build.post-parse` or `params.transform.missing`.
- For a rule failure, use [`origin.selector` and `origin.index`](../reference/build-report#rule-origin) to find the match. For `defer`, these identify the node that registered the callback. Check `path` for the file to edit. A plugin may report data from a different chapter.
- Use `hint` to choose the next check or edit.

Key error categories to distinguish:

- **Config & queue errors** (`invalid_workspace`, `invalid_toml`, `invalid_template`, `unknown_profile`, `wrong_hook_stage`, `inactive_hook`, `frozen_entry_config`): Check `pyproject.toml`, YAML includes, entry front matter, and ensure extensions never mutate reserved entry controls (`build`, `profiles`, `include`) after load.
- For `rule_conflict`, inspect `match.ast_stage`, `match.ancestors` and `match.candidates` and compare rules by key. Check `layout_conflict` against the declared write targets. Run `render` or `publish` to exercise Write, Layout and DOCX checks.

#### Non-blocking warnings vs. build failures

Typeast enforces the principle that **authors are responsible for their content**. After `publish`, always inspect `<output>.build.json`:

| Field in `.build.json` | What the agent should check |
| --- | --- |
| `status` | Must be `"completed"`. `"failed"` means a `post_publish` action failed after the DOCX was written—check `post_publish` for the error and `diagnostic`. |
| `warnings` | Present when the core writer emits non-blocking diagnostics (e.g. `invalid_image` for an empty, unreadable, or malformed embedded image). **Do not delete or fabricate replacement images silently**—report the exact `field` (DOCX media part) and `message` (source path) so the author can inspect or fix the asset. |
| `word_toc_update` | `"pending"` means directories/TOCs still need a desktop Word refresh (`word-update`); `"not-applicable"` means no directory exists. |
| `word_navigation` | Starts as `"not-run"` unless a `@hook.post_publish` check reports `"passed"`, `"failed"`, or `"not-applicable"`. |
| `hooks` & `post_publish` | Verify expected hooks actually ran and check their `report` payloads and `outputs`. |
| `stage_timings_seconds` | Five consecutive stage durations (`INIT`, `LOAD`, `PARSE`, `RENDER`, `PUBLISH`) matching `elapsed_seconds`. |

### 4. Guardrails for manuscript editing

- **Preserve authorial intent**: Never fabricate facts, numbers, citations, quotes, or conclusions. Preserve unrelated edits in the working tree.
- **Keep Markdown idiomatic**: Prefer standard Markdown and shared `docx.styles` over raw OpenXML hacks. Put formatting adjustments in `manuscript/defaults.yml` rather than duplicating styling across chapters.
- **Respect `.compose` syntax**: Insert `[Title](chapters/foo.md){.compose}` as its own paragraph surrounded by blank lines, at document level or inside a layout Div (never inline or inside list items). Resolve images and attachments relative to the chapter that declares them.
- **Use the right parameter namespace**:
  - Shared document content (`title`, `author`, `lang`) → top-level front matter.
  - Private extension settings → `params.<kind>.<name>.<key>` (never invent top-level control keys).
  - Subtree-inherited settings → `provide.<namespace>.<key>`.
  - Pipeline hooks & output behavior → entry's `build` only (child chapters' `build` is ignored during composition).
- **Treat `output-dir` as disposable**: `typeast clean` deletes *everything* inside `output-dir`. Never store irreplaceable files there, and run `typeast clean --dry-run` before cleaning. Do not commit generated `.docx`, `.pdf`, or `.build.json` files unless the user explicitly asks.
- **Respect platform boundaries**: Core rendering works cross-platform without Word. If `inspect pipeline --json` shows `requires_word` hooks on Linux/macOS (or without Word installed), either use a non-Word `--profile` (e.g. `draft`) or pass `--skip-hook <name>` and explicitly report what was skipped in your handoff.

### 5. Checklist for plugin & preset development

When building or modifying plugins under `src/`:

- Import `renderer`, `hook` and [`toolkit`](../reference/python-api#toolkit) from `typeast`. Use the [decorator reference](../reference/python-api#decorators) to choose a selector rule or a queued hook.

- **Local loading**. Declare plugins under `[[tool.typeast.plugins]]`. Use relative imports such as `from .renderer import add_label` and register callbacks in `Plugin.install(engine)`.
- **Metadata API**: Read ordinary fields via `ctx.meta.get(...)`, private options via `ctx.meta.param(...)`, and inherited values via `ctx.meta.inject(..., default=...)`. Declare typed CLI flags via `CliOption` on decorators and validate domain constraints for YAML/Python inputs too.
- In `post-parse` and `pre-render`, use `ctx.select(...)`, edit `ctx.ast` in place and return `None`. Resolve assets with `toolkit.resource_path(__file__, ...)` or `toolkit.resource_path(ctx.path, ...)`. Encode generated `Image` targets with `toolkit.image_target(path)`. A read-only hook must preserve `ctx.data`.
- **Packaging**: Include `presets/**/*.yml`, `docs/*.md`, and `assets/*` in `[tool.setuptools.package-data]`. Provide bilingual help (`topic.md` + `topic.zh-CN.md`) with `docs="pkg::docs/topic.md"`.
- **Isolated testing**: Write `unittest` tests using `TemporaryDirectory()` and synthetic fixtures (never real author manuscripts). Before distributing a plugin, build a wheel (`uv build --wheel`), install it in a clean environment, and verify both `typeast inspect <kind> <name> --json` and `include: <pkg>::presets/...`.

### 6. Online documentation for agents outside a workspace

When helping a user set up a new workspace or answering questions without a local Typeast environment, fetch:

- **Concise Markdown index**: `https://chrisis58.github.io/typeast/llms.txt` (Chinese: `https://chrisis58.github.io/typeast/zh-CN/llms.txt`)
- **Single-file full documentation**: `https://chrisis58.github.io/typeast/llms-full.txt` (Chinese: `https://chrisis58.github.io/typeast/zh-CN/llms-full.txt`)

Every page link inside `llms.txt` resolves directly to clean plain Markdown (`.md`).
