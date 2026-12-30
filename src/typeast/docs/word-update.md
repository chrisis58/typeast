# Update fields with Word

**English** · [简体中文](word-update.zh-CN.md)

Enable this pre-publication step on the entry. It requires Windows, desktop Microsoft Word and the `typeast[word]` dependencies.

```yaml
build:
  pre-publish: [word-update]
```

Run `typeast publish entry.md` to update fields and save the results. To keep existing steps, add the hook with `pre-publish-append`. Check whether a layout hook already updates fields to avoid running the same work twice.

`parse` and `render` validate the configured hook names at LOAD. Only `publish` runs `word-update`. Check `queues.pre-publish` and `requires_word` with `typeast inspect pipeline entry.md --json`. This shows what the queue requires without starting Word or testing its availability. Use `typeast publish entry.md --skip-hook word-update` to omit this step for one run. Other Word steps remain active.

For a custom layout callback, use `from typeast.workspace import AppliedWordLayout`. Return `AppliedWordLayout(data)` after an in-place edit to the live document. The bytes mirror that edit for the next layout scan.

## Inspect a Word update

Use `typeast publish entry.md --progress plain` for a log of startup, opening, initial pagination, field updates, saves and reopening. If progress pauses for 15 seconds, check for a hidden Word dialog. If Word cannot create a work file, verify that the current user can write to `TEMP`, `TMP` and the Word cache. The waiting hint leaves Word running.

In the build report, `word_export.timings_seconds` groups operations. Check `quit` and `release_com` separately when Word takes a long time to exit. Windows may still be releasing COM resources after the Word instance has quit. `word_export.pass_history` records how long each pass took and why another pass was needed. The explicit update also runs on documents without a table of contents. In that case `word_toc_update` can be `not-applicable` even when Word ran. See `word_export` for the Word session. `word_navigation` remains `not-run` until a post-publication hook reports a check of the final file's links or bookmarks.
