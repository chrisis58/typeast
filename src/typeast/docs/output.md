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

- `close-output` tries to close saved copies of the target and numbered variants in Word. Windows with unsaved changes remain open. The hook leaves DOCX bytes intact.
- `open-output` launches the system's default application with the actual output, including any numbered fallback used when the target was busy.

You can enable either step independently.
