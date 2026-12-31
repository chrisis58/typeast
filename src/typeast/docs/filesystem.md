# Workspace files with `filesystem`

**English** · [简体中文](filesystem.zh-CN.md)

`filesystem` is the default input provider for `parse`, `inspect pipeline`, `render` and `publish`. It reads the current workspace in place, including saved edits and untracked files. The following commands select the same input.

```sh
typeast parse manuscript/main.md --json
typeast parse manuscript/main.md --input filesystem --json
```

Pass the entry as the source argument. `filesystem` takes no selector. Use [`git::HEAD`](git-review.md) to build a committed revision. A scheduled `git-review` hook can compare a `filesystem` target with a Git baseline.

## Paths and snapshots

- The `input` object in the parse summary, pipeline plan and build report is `{"provider":"filesystem","identity":null}`. Diagnostics keep the original paths. In `pre-publish`, `ctx.input.provider` is `"filesystem"` and `ctx.input.is_relocated` is `False`. Calling `ctx.render_bytes()` without an input also reads the host files.
- `parse -o` writes standard Pandoc JSON. A full `ParsedDocument.to_json()` snapshot also records `selector: null` in `typeast.input`. Resuming uses the saved AST and the current resource files at the host chosen with `from_json(..., config=...)`. A changed resource fingerprint triggers a warning.
- If the snapshot schema differs, `ParsedDocument.from_json()` reports `invalid_parsed_document` with the expected and actual versions. Run `typeast.workspace.parse(entry)` again with the original options, reapply any AST edits and save the result with `to_json()`.
- To select another source, see [Choosing a plugin extension point](extension-points.md). A provider can yield the original `BuildInput`, call `relocate(root)` to change paths, call `pin(identity, selector=...)` to verify a version on reopen, or combine both operations.
