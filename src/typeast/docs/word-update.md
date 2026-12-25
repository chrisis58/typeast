# Update fields with Word

**English** · [简体中文](word-update.zh-CN.md)

Enable this pre-publication step on the entry. It requires Windows, desktop Microsoft Word and the `typeast[word]` dependencies.

```yaml
build:
  pre-publish: [word-update]
```

Run `typeast publish entry.md` to update fields and save the results. To keep existing steps, add the hook with `pre-publish-append`. Check whether a layout hook already updates fields to avoid running the same work twice.

Both `check` and `render` skip the pre-publication queue.
