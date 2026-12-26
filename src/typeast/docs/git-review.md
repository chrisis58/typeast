# Review Git changes

**English** · [简体中文](git-review.zh-CN.md)

Add `git-review` to the entry's publication queue to compare the DOCX at that point with a historical baseline. Typeast renders the baseline through `post-render` only. Place review before other publication steps that change content.

```yaml
build:
  pre-publish: [git-review]
```

```text
typeast publish layout.md
typeast publish layout.md --diff-base HEAD~1 --diff-target HEAD
typeast publish layout.md --no-diff
```

Both builds use the target entry's selected profile and the same `--set` or Python `overrides` values. Each revision supplies its own front matter and defaults. If a historical baseline lacks the selected profile, Typeast logs the fallback and uses its base settings.

By default, review compares HEAD with the working tree. With a clean tree, the build still reads local files and records `target: working-tree` plus the full HEAD SHA in `target_commit`. Staged, unstaged or non-ignored untracked files set `target_commit` to `null` and trigger normal comparison. Ignored files do not affect this decision. Track all review inputs in Git.

If both SHAs match and no earlier publication step could change the document, Typeast skips baseline rendering and comparison and records `skipped: identical-commits`. This also applies to explicit targets. Automatic review skips a missing repository or first commit. Deletions appear as comments by default. Choose `--diff-deletions strike` for strikethrough. Use `--no-diff` alone to disable review.

Both revisions must contain the entry and a TOML file with `[tool.typeast]` at the same repository-relative paths. Each revision uses its own settings from `pyproject.toml` or the file selected with `--config`. A missing file, missing table or invalid configuration stops review. To compare an older project, use a revision that has been migrated. While migrating the working tree, use `--no-diff` until HEAD contains the new configuration.

For local plugins with a `path`, review runs the current workspace's Python code with each revision's `options`. The historical `factory` and `path` must match a declaration enabled in the current workspace. Typeast never imports the local plugin from a Git snapshot.

When reading historical snapshots, Typeast applies SVG conversion once to the whole document if a child used `svg-rasterize` and the assembly entry omitted `pre-render`. The working tree uses only the entry's effective queue.
