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

Before publishing, run `typeast inspect pipeline layout.md --profile pdf --json`. Look for `export-pdf` in `queues.post-publish`. `requires_word: true` describes the selected steps. Inspection does not check whether Word is installed.

Use `post-publish: [export-pdf, open-output]` to open the DOCX after export. This replaces the previous list. To save changes to fields, the table of contents or pagination, schedule updates in `pre-publish`, for example with [`word-update`](word-update.md).

The hook opens the published DOCX read-only in a separate Word instance, repaginates the document to resolve list numbering across page breaks, then exports the PDF and closes without saving. Only `publish` runs this action. Neither `parse` nor `render` exports a PDF.

- The PDF follows the actual DOCX path. For example, `layout-1.docx` produces `layout-1.pdf`. A successful export atomically replaces a PDF of that name. Move any copy you want to keep outside `output-dir`.
- Find `export-pdf` in the `hooks.post-publish` array. Its `outputs` lists the PDF path. If export or replacement fails, the published DOCX and previous PDF remain intact. The report records the failure and later actions stop. Close any program locking the PDF and publish again.
- `typeast clean` deletes every PDF inside `output-dir`, including older and manually edited copies. Preview the full list with `typeast clean --dry-run`.

## Diagnose a slow or failed export

If `diagnostic.field` points to a statistic under `report`, check the call’s `outputs` before retrying. A returned PDF path remains available even when statistics fail validation.

The final `elapsed_seconds` includes the export. Find `Post-publish: export-pdf` in `timings_seconds` for its total duration. In `hooks.post-publish`, `export-pdf.report.timings_seconds` separates Word startup, opening the DOCX, repagination (`repaginate`), PDF export, closing the file, quitting Word and releasing COM resources (`release_com`). A failed COM call retains its timing. The same record contains `diagnostic.field`, for example `word.repaginate` or `word.export_pdf`. Check for a hidden Word dialog, writable temporary folders and space in the output folder.
