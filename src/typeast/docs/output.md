# Close previous copies and open the published file

**English** · [简体中文](output.zh-CN.md)

Define an interactive profile on the entry.

```yaml
profiles:
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
```

Run `typeast publish entry.md --profile interactive`. The append option preserves the existing pre-publication queue. The post-publication list replaces the previous list.

- `close-output` uses `win32com` to contact an existing Word session. If the module or session is unavailable, it returns the DOCX unchanged. It never starts Word, so it does not set the plan’s `requires_word` flag.
- The hook checks the output directory and filename stem, including numbered variants such as `main-1`. It does not check the extension. Saved documents with matching stems can close even if they have a different extension. Windows with unsaved edits stay open.
- `open-output` launches the system's default application with the actual output, including any numbered fallback used when the target was busy.

You can enable either step independently.

## Resolve output conflicts

With `render --json`, `output_exists` means the DOCX path is occupied. This includes the default location, `-o` and a file created by a concurrent render. Choose a new path. If a file blocks a parent directory, check `io_error` and fix the directory. In both cases `field` is `output` and `path` names the requested file.

## Find the published copy

Run `typeast publish entry.md --quiet --json` and read `outputs`. Even with both hooks disabled, a busy target can produce a numbered copy. Typeast uses a number only if both names are free. If `main-1.build.json` exists on its own, Typeast skips it and tries `main-2.docx` and `main-2.build.json`. The CLI and the report each record `output_renamed` once, with the requested `path` and the saved `actual_path`.

If Typeast cannot write the initial report, it tries to restore the old DOCX or remove the new one. A failed rollback adds `output_rollback_failed` after the report error. Check both paths before retrying. The DOCX and report may no longer match, even when `outputs` is empty. Typeast does not announce an uncommitted pair or emit a rename warning for it.

On Windows, `output_rollback_failed` can also follow a failed DOCX replacement. If both errors point to the DOCX, check whether the original lost its read-only attribute. Typeast stops before trying a numbered copy.

If a post-publish hook fails, read `diagnostics` in order. If the report update also fails, look for its path after the hook error. Check write access for `io_error` and the report’s UTF-8 JSON data for `validation_error`. In that case the report can still say `running` after the command exits.

In a schema 3 build report, `hooks.post-publish` follows execution order. A successful `open-output` records a `message` confirming the request and an empty `outputs` array. If an action fails, read `error` and `diagnostic` on that same call. The CLI’s `outputs` lists files written by the command as a whole.

Check `outputs` even if a `post-publish` call failed. When a hook returns a valid result but supplies invalid statistics in `ctx.report`, a `validation_error` identifies the field under `report`. The final report marks the call `failed`, sets `report` to `{}` and keeps `message` and `outputs`. The CLI also lists these paths.

For `invalid_post_publish_result`, use `field` to check the plugin’s [return value](extension-points.md#synchronous-callbacks). For example, `result.outputs[1]` identifies the second path. Typeast omits all paths from that call and keeps the DOCX and previously registered outputs.
