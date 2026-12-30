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
