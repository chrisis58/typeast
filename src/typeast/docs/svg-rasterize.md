# Embed SVG illustrations in DOCX

**English** · [简体中文](svg-rasterize.zh-CN.md)

During `pre-render`, convert local SVG references to embedded PNG images. Explicit Markdown dimensions take precedence. Source SVG files stay intact.

```markdown
---
build:
  pre-render: [svg-rasterize]
---

![Flow](assets/flow.svg){width=12cm}
```

Enable this hook on the entry or in workspace defaults to process every chapter. Each queued invocation scans the entire AST once and converts each local file once. The report counts references in `references`, unique conversions in `converted` and repeated uses in `cache_hits`.

At the end of `post-parse`, the parse result still references the SVG. When rendering resumes from a full snapshot, `pre-render` regenerates the PNG from the current file. To keep a figure with its explanation, use [`write::keep-together`](keep-together.md) on the Word paragraphs.

The hook uses the same local image paths as the snapshot. It resolves relative targets against `ctx.resource_base`, regardless of the shell’s working directory. In the entry file, `file:assets/plot%20A.svg?rev=2` selects `assets/plot A.svg`. Use `file:assets/plot%2520A.svg` for a filename containing a literal `%20`.

The hook scans `Image` nodes in `blocks`. Remote URLs, data URIs and targets with a fragment such as `plot.svg#detail` are skipped. `parse` and the default pipeline preview stop before this hook. `typeast inspect pipeline manuscript/main.md --final` runs the conversion in memory. Use `render` or `publish` to verify the embedded image.

## Set the PNG resolution

Place one `raster` element in the root SVG's `metadata`. Its namespace URI must be `urn:typeast:svg`. The prefix is arbitrary.

```xml
<svg xmlns="http://www.w3.org/2000/svg" xmlns:ta="urn:typeast:svg" viewBox="0 0 800 400">
  <metadata><ta:raster width="1600" docx-width="12cm"/></metadata>
  <rect width="800" height="400" fill="steelblue"/>
</svg>
```

Here the PNG is 1600 × 800 pixels. A single positive integer `width` or `height` preserves the aspect ratio. Specifying both fixes both pixel dimensions. `docx-width` and `docx-height` supply display sizes for axes left unspecified in Markdown. Use positive lengths in `cm`, `mm`, `in`, `pt` or `px`. Setting only display dimensions leaves the raster resolution at `intrinsic`.

The hook warns about raster settings in another namespace, a misplaced Typeast `raster` or unknown attributes. It ignores those settings and uses any valid ones. Duplicate Typeast declarations and invalid values of recognized dimensions fail the build.

`svg-rasterize` calls [`ctx.warn()`](extension-points.md#callback-warnings) with `code="ignored_raster_settings"`, `stage="pre-render"` and `field="metadata.raster"`. Check `path` for the SVG and `hint` for a suggested fix. Repeated references to the same file share the check. Run `typeast inspect pipeline manuscript/main.md --final --json` to see the warning without writing a DOCX. The quick preview stops before this hook. `render --json` and `publish --json` also include the warning. `--quiet` preserves it.

In `.build.json`, check the top-level `warnings` for the same details. Open `hooks.pre-render` and find `svg-rasterize.report.images`. Each file has a `source` and the actual PNG `width` and `height`. `settings` is `metadata` for an explicit pixel size or `intrinsic` for the SVG's own size. Check `warnings` when the resolution differs from what you expected.
