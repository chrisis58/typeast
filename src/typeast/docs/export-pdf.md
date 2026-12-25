# Export a PDF with Word

**English** · [简体中文](export-pdf.zh-CN.md)

The built-in `export-pdf` action runs after publication. It requires Windows, desktop Microsoft Word and pywin32 from `typeast[word]`. Typeast registers it by default and starts Word for export only when the queue includes it.

Add this profile to the entry and run `typeast publish layout.md --profile pdf`.

```yaml
profiles:
  pdf:
    build:
      post-publish: [export-pdf]
```

Use `post-publish: [export-pdf, open-output]` to open the DOCX after export. This replaces the previous list. Schedule any field, directory or pagination updates in `pre-publish`.

The hook opens the published DOCX read-only in a separate Word instance, exports and closes without saving. It skips the workspace validator. Only `publish` runs this action.

- The PDF follows the actual DOCX path. For example, `layout-1.docx` produces `layout-1.pdf`. A successful export atomically replaces a PDF of that name. Rename any copy you want to keep.
- Check `post_publish[].outputs` for the PDF path. If export or replacement fails, the published DOCX and previous PDF remain intact. The report records the failure and later actions stop. Close any program locking the PDF and publish again.
- `clean` removes a matching PDF only when the current report records a successful export. An earlier PDF may remain after a later build without this action.
