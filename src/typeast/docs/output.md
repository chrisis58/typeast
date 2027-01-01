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

Run `typeast publish entry.md --quiet --json` and read `outputs`. Even with both hooks disabled, a busy target can produce a numbered pair such as `main-1.docx` and `main-1.build.json`. The CLI and the report both record `output_renamed` once. Its `path` is the requested DOCX and `actual_path` is the saved copy. An initial report failure rolls back the DOCX and emits no rename warning.

If a post-publish hook fails, read `diagnostics` in order. If the report update also fails, look for its path after the hook error. Check write access for `io_error` and the report’s UTF-8 JSON data for `validation_error`. In that case the report can still say `running` after the command exits.
