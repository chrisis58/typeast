# DOCX Configuration & Styles Reference

All document-wide Word formatting lives under the top-level `docx` mapping in `manuscript/defaults.yml`, YAML includes, or entry front matter.

## Document-level `docx` fields

| Key | Type / Values | Description |
| --- | --- | --- |
| `reference-doc` | Relative path (`.docx`) | Base Word template resolved relative to entry Markdown; Typeast applies styles and layout afterward |
| `page-size` | `A4`, `A3`, `Letter` | Paper size (also updates temporary blank reference when `reference-doc` is omitted) |
| `margin-cm` | Positive number | Uniform page margin in centimeters |
| `header-distance-cm` | Number (`>= 0`) | Distance from top paper edge to header |
| `footer-distance-cm` | Number (`>= 0`) | Distance from bottom paper edge to footer |
| `compress-images` | Boolean | Set `false` to disable Word automatic image compression on save |
| `initial-header-style` | Style key string | Styles the first default header (creating a blank header if needed) |
| `header-style` | Style key string | Selects a paragraph style for headers (part > layout `header.style` > document default) |
| `page-numbering` | `{format, start}` | Document/part page numbering (`upperRoman`, `lowerRoman`, `decimal`, optional positive `start`) |
| `page-number-position` | `{relative-to: bottom-margin, offset-pt: N}` | Anchors a borderless DrawingML PAGE-field box relative to the bottom margin (`+` down, `-` up) |
| `defaults` | Mapping | Writes `w:docDefaults`: `reset`, `font-east-asian`, `font-latin`, `language`, `language-east-asian` |
| `grid` | Mapping | East Asian document grid: `type` (`default`, `lines`, `linesAndChars`, `snapToChars`), `line-pitch-pt` |
| `typography` | Mapping | `punctuation-compression` (bool), `balance-fullwidth-halfwidth` (bool), `compatibility-mode` (`11`, `12`, `14`, `15`) |
| `styles` | Mapping by Word style key | Overrides or creates paragraph, character, and table styles |

## Embedded picture descriptions

The core DOCX writer keeps the author's alternative text and title on `wp:docPr`. For example, `![Network diagram](figures/network.png)` keeps “Network diagram” as alt text. Pandoc may also copy the image source into `pic:cNvPr/@descr`. When that value exactly matches an image target in the final AST, Typeast removes the redundant attribute before layout and `post-render`. This covers local paths, temporary Git snapshot paths and data URIs from SVG rasterization. No configuration is required.

This step preserves captions, other descriptions, image relationships and the embedded image bytes. Metadata inside the image, such as EXIF or PNG text entries, remains intact. Review the source images separately before distributing a document.

## Picture display warnings {#picture-warnings}

The DOCX writer checks the embedded pictures that the document references. It checks each media part once, even if several paragraphs and footnotes use it. No hook or setting is required.

- Empty files, unreadable raster data and malformed SVGs can produce an `invalid_image` warning. For example, a text file named `photo.png` may appear as an error frame in Word. Typeast keeps the bytes and allows publication.
- For PNG, JPEG, GIF, BMP, TIFF and WebP, the decoder identifies the format from the bytes. A readable JPEG named `photo.png` passes. SVG checks cover XML parsing and the root element. Other formats, including EMF and WMF, receive an emptiness check.
- The check leaves the embedded bytes and image metadata untouched. Word may display a file that a decoder flags as incomplete. Review the result in Word or the exported PDF.

The CLI shows warnings on stderr. `--quiet` suppresses the display and preserves the [build report](./build-report) entry. A missing source that Pandoc cannot read, an invalid package relationship or a failed extension can still stop a build.

## Pictures in footnotes {#footnote-pictures}

Use regular Markdown images in inline or reference footnotes. No hook or setting is required.

```markdown
See the calibration notes.[^setup]

[^setup]: The reference marks are shown here. ![Calibration marks](figures/marks.png)
```

Word resolves embedded pictures through the footnote part's own relationships. If Pandoc lists a picture only in the main document's relationship table, the core writer adds the missing footnote relationship before layout and `post-render`. Repeated references reuse the media already in the DOCX. Existing footnote bindings and hyperlinks stay intact.

If Typeast cannot identify a unique, safe internal image, it stops with [`invalid_docx`](../extending/word-and-postprocess#docx-integrity). This check runs when writing the DOCX, so use `render` or `publish` to verify the output.

## Style definitions (`docx.styles.<key>`)

Configure existing styles by Word name (`Normal`, `Body Text`, `Heading 1`, `Header`, etc.) or create new ones by specifying `type: paragraph`, `type: character`, or `type: table`.

### Metadata & inheritance

| Field | Values | Meaning |
| --- | --- | --- |
| `type` | `paragraph`, `character`, `table` | Required when creating a style that does not exist in the reference DOCX |
| `built-in` | Boolean | Marks Word built-ins (`Header`, `Footer`, etc.) to prevent duplicate style definitions |
| `inherit` | `false` | Removes parent style inheritance |
| `display-name` | String | Renames a custom style's display name in Word while keeping the stable YAML/Python key |
| `retain-name-alias` | Boolean | Preserves lookup by the previous name when renaming |

### Font & text properties (paragraph & character styles)

| Field | Values | Meaning |
| --- | --- | --- |
| `font` | String | Sets both Western and East Asian fonts |
| `font-latin`, `font-east-asian` | String | Overrides Western or East Asian font independently |
| `size-pt` | Positive number | Font size in points |
| `bold` | Boolean | Bold text |
| `font-color` | Quoted 6-digit hex RGB (optional `#`) | Fixed text color overriding reference-doc color and theme tint/shade (e.g. `'000000'`) |
| `kerning-pt` | Number | Minimum font size in points for kerning |

### Paragraph properties (`paragraph` styles only)

| Field | Values | Meaning |
| --- | --- | --- |
| `alignment` | `left`, `center`, `right`, `justify` | Paragraph horizontal alignment |
| `line-spacing` / `line-spacing-pt` | Number | Multiple line spacing or fixed points (choose one) |
| `space-before-pt` / `space-before-lines` | Number (`>= 0`) | Space before paragraph in points or lines (choose one unit) |
| `space-after-pt` / `space-after-lines` | Number (`>= 0`) | Space after paragraph in points or lines (choose one unit) |
| `first-line-chars` | Number (`>= 0`) | First-line indent in characters (`0` disables; includes pt fallback when font size is known) |
| `left-indent-pt` / `left-indent-chars` | Number | Left indent in points or characters |
| `hanging-indent-pt` / `hanging-indent-chars` | Number | Hanging indent (mutually exclusive with `first-line-chars`) |
| `outline-level` | `1`–`9` or `body` | Enables custom heading styles to appear in Word's automatic TOC |
| `numbering` | `false` | Clears inherited list/bullet numbering to avoid stale Pandoc numbering IDs |
| `page-break-before` | Boolean | Starts paragraph on a new page |
| `keep-with-next` | Boolean | Keeps paragraph on the same page as the following paragraph |
| `keep-together` | Boolean | Keeps all lines of the paragraph on one page |
| `widow-control` | Boolean | Word widow/orphan line control |
| `snap-to-grid` | Boolean | Snaps paragraph lines to the document grid |
| `border-bottom-pt` | Number (`>= 0`) | Bottom border width in points (`0` removes border) |
| `border-bottom-space-pt` | Integer `0`–`31` | Spacing between text and bottom border (used with `border-bottom-pt`) |

### Table styles (`type: table`)

Configure native Word table properties under `table`:

```yaml
docx:
  styles:
    Three Line Table:
      type: table
      table:
        alignment: center
        vertical-alignment: center
        cell-padding-pt: 4
        body-row-min-height-cm: 0.6
        header-border-bottom-pt: 0.75
        allow-row-split: false
        borders:
          top: 1.5
          bottom: 1.5
          left: 0
          right: 0
          insideH: 0
          insideV: 0
```

- Reference a table style via Pandoc Table `custom-style`.
- `borders` accepts `top`, `bottom`, `left`, `right`, `insideH`, and `insideV` in points (`0` means no border).
- `header-border-bottom-pt` places the rule below the last repeated header row and draws group rules for split subcolumns in multi-row headers while skipping vertical merge continuations.
- `allow-row-split: false` keeps table rows from splitting across pages.

::: tip Raw OpenXML style names
Raw OpenXML blocks may reference style names in `w:pStyle` or `w:rStyle`; after writing, Typeast resolves names that are not already valid style IDs to the reference document's actual Word style IDs.
:::
