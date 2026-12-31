# Git input and change review

**English** · [简体中文](git-review.zh-CN.md)

## Read a revision with `git`

The workspace registers `git` with `@input_provider("git")`. In `--input git::HEAD`, `git` selects the provider and `HEAD` selects a revision. Use the same `provider::selector` syntax for the CLI and the Python `input` argument. Pass the revision alone to `--diff-base`. The provider resolves the commit and opens its files in a temporary directory without switching branches. `original.relocate(root).pin(commit, selector=commit)` maps paths to that directory and pins the commit for future renders. The current workspace supplies the engine, plugin code and output directory.

```sh
typeast inspect inputs
typeast render layout.md --input git::HEAD
```

This renders the committed entry, configuration and resources as a draft. Omit `--input` to read working files. The [extension point guide](extension-points.md) explains when to supply a different input provider.

## Compare documents with `git-review`

Add `git-review` to the entry's publication queue to compare the DOCX at that point with a historical baseline. Typeast renders the baseline through `post-render` only. Place review before other publication steps that change content.

The comparison covers visible body paragraphs, including table cells. It highlights additions and changes and shows deletions in comments or red strikethrough. These annotations do not create Word Track Changes revisions. Formatting, page layout, headers, footnotes and field instructions are outside the comparison.

```yaml
build:
  pre-publish: [git-review]
params:
  hook:
    git-review:
      deletions: comments
```

To opt in per build, add `include: typeast::presets/review.yml` to the entry front matter or shared YAML. Select `--profile review` to schedule `git-review` with comment deletions. The preset replaces the pre-publish list only when selected. If your workspace already uses a `review` profile or needs other steps, check the merged queues with `typeast inspect pipeline layout.md --profile review`.

The commands below assume the queue above is active. If you use the preset, add `--profile review` to each `publish` command and make sure the selected target revision defines that profile.

```sh
typeast publish layout.md
typeast publish layout.md --diff-base HEAD~1 --input git::HEAD
typeast publish layout.md --diff-deletions strike
typeast publish layout.md --skip-hook git-review
typeast inspect hooks git-review --json
```

The hook declares `--diff-base` and `--diff-deletions`. They set `params.hook.git-review.base` and `params.hook.git-review.deletions` for this run. Omit `base` to discover HEAD automatically. An explicit revision must resolve to a commit. Quote numeric-looking hashes in YAML. Supplying review parameters does not add the hook to a queue.

In the two-commit example, `--input git::HEAD` selects the target and `--diff-base HEAD~1` selects the baseline. The hook requests the baseline through `ctx.render_bytes(input=..., role="baseline")` using the same `git` provider. Omit `--input` or specify [`--input filesystem`](filesystem.md) to compare the working tree against a Git baseline.

Use `--input` independently with `parse`, `render` or `inspect pipeline`. For `publish`, add `--skip-hook git-review` to skip a scheduled comparison. The two-commit example in Python is equivalent to this call.

```python
from typeast.workspace import publish

publish("layout.md", input="git::HEAD", overrides={
    "params": {"hook": {"git-review": {"base": "HEAD~1"}}},
})
```

If you already have two DOCX files, use the comparison helper directly. It accepts bytes and returns the annotated target and counts. This path needs neither a Git repository nor a workspace.

```python
from pathlib import Path
from typeast.builtins import compare_docx

baseline = Path("before.docx").read_bytes()
target = Path("after.docx").read_bytes()
annotated, counts = compare_docx(baseline, target)
print(counts["changed_paragraphs"])
```

In Python, `doc = parse("layout.md", input="git::HEAD")` records the resolved commit. `render_bytes(doc)` and `render_bytes(ParsedDocument.from_json(doc.to_json()))` reopen that commit for images and other files even if `HEAD` moves. Import all three names from `typeast.workspace`. The commit and current host plugins must remain available. Only publication runs `git-review`.

## Identify the failing revision

When a comparison fails, look for `baseline` in the terminal. The hook sets `input.role` to `baseline` for failures opening or rendering the comparison revision. An error in the selected target has no such label. The stage and extension still identify the failing operation, such as `parser` and `composable-markdown`.

To investigate a revision on its own, run these commands from the current workspace.

```sh
typeast parse layout.md --input git::HEAD~1 --json
typeast inspect pipeline layout.md --input git::HEAD~1 --final --json
```

Read `diagnostics[].input` on failure. For Git, `input.provider` is `git` and `input.identity` is the full commit ID. If Typeast could not open the input, `input.selector` records the requested revision instead. Use the resolved ID to reproduce a failure after HEAD moves. A path such as `chapters/body.md` is relative to the workspace at that revision. These commands inspect that revision as the target and do not run the review hook.

A successful `parse --json` also returns the resolved `input.identity` and `resource_base` for that revision. Standard Pandoc JSON contains resource references only. A full snapshot fingerprints local resources before the Git directory closes and checks them against the original commit on resume. After AST edits, `doc.to_json()` reads new relative references from the pinned commit. Reopening a different input causes `input_mismatch`. External absolute paths still refer to the original files.

Plugins can declare additional local files with `ctx.resources.add("values.csv")` during PARSE. Even if the plugin passes an absolute path inside the temporary Git checkout, `typeast.dependencies` records it relative to the revision’s root so the same version can be reopened.

In `post-parse`, find chapters with `ctx.view.select("Div.chapter")`. If the path passed to `ctx.resources.add(hit.meta["data_file"], relative_to=hit.path, field="data_file")` is invalid, `invalid_resource` identifies the commit in `input.identity`, the chapter’s repository-relative path and the field name.

The temporary Git checkout closes when the input is released. A `post-parse` hook can check `ctx.resource_base / "figures/plot.png"` in that revision and keep `figures/plot.png` in the AST. Avoid saving the checkout’s absolute path in a snapshot or `parse -o` export. Plugins manage temporary files, recreating them in `pre-render` as needed and cleaning up after the Writer reads them.

Structured baseline warnings appear in `publish --json`, the published report's `warnings` and progress events with `input.role` set to `baseline`. Read the warning's own `input.identity` and `path` even when the target is another commit. Writer conversion errors include `pandoc_event` when Pandoc supplied an event. Even with `--quiet`, the CLI prints the primary error and each diagnostic in `error.related`. Each baseline error keeps its own commit and path.

## Profile selection

The target resolves its profile as in any other build. The `git-review` hook uses that selection to choose the baseline profile. Each revision reads its own front matter, YAML includes and workspace defaults. Both receive the same `--set` or Python `overrides` values.

| Effective target selection | Baseline behavior |
| --- | --- |
| No profile | Use base settings even if the baseline specifies a default in `build.profile` |
| `draft` exists in both revisions | Use the baseline's own definition of `draft` |
| `draft` is missing from the baseline | Use base settings, ignore any other default profile and log the fallback |

The `git-review` report records `target_profile` and `base_profile`. A value of `null` means base settings. The report includes `profile_fallback: missing-in-base` only when the selected name is missing from the baseline. A name missing from the target still raises `unknown_profile`.

## Revisions and snapshots

By default, review compares HEAD with the working tree. With a clean tree, the build still reads local files and records `target: working-tree` plus the full HEAD SHA in `target_commit`. Staged, unstaged or non-ignored untracked files set `target_commit` to `null` and trigger normal comparison. Ignored files do not affect this decision. Track all review inputs in Git.

If both SHAs match and no earlier writer could have changed the document, the hook skips baseline rendering and records `skipped: identical-commits`. Automatic review skips a missing repository, Git executable or initial commit. Use `--diff-deletions strike` to display deletions in red strikethrough instead of comments. Repeated queue entries share the first comparison and record `skipped: already-reviewed`.

Both revisions must contain the entry and a TOML file with `[tool.typeast]` at the same repository-relative paths. Each revision uses its own settings from `pyproject.toml` or the file selected with `--config`. A missing file, missing table or invalid configuration stops review.

The target and baseline share the host workspace’s input providers and provider options. Each revision uses its own rendering `options` with the current engine and plugin code. Every historical `factory` and optional `path` must match a plugin enabled in the current workspace. Typeast never imports Python code from the snapshot.

Working trees and Git snapshots follow the same template and hook rules. Only the entry's effective queue can schedule steps such as `svg-rasterize`. Invalid rendering settings fail both automatic and explicit reviews.
