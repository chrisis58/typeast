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

The hook opens the published DOCX read-only in a separate Word instance, exports and closes without saving. Only `publish` runs this action. Neither `parse` nor `render` exports a PDF.

- The PDF follows the actual DOCX path. For example, `layout-1.docx` produces `layout-1.pdf`. A successful export atomically replaces a PDF of that name. Move any copy you want to keep outside `output-dir`.
- Check `post_publish[].outputs` for the PDF path. If export or replacement fails, the published DOCX and previous PDF remain intact. The report records the failure and later actions stop. Close any program locking the PDF and publish again.
- `typeast clean` deletes every PDF inside `output-dir`, including older and manually edited copies. Preview the full list with `typeast clean --dry-run`.

## Diagnose a slow or failed export

The final `elapsed_seconds` includes the export. Find `Post-publish: export-pdf` in `timings_seconds` for its total duration. In `hooks.post-publish`, `export-pdf.report.timings_seconds` separates Word startup, opening the DOCX, PDF export, closing the file, quitting Word and releasing COM resources (`release_com`). A failed COM call leaves its timing and a `post_publish` diagnostic with a field such as `word.open` or `word.export_pdf`. Check for a hidden Word dialog, writable temporary folders and space in the output folder.
