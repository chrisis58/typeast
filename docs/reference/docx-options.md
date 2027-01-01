# DOCX Configuration & Styles Reference

All document-wide Word formatting lives under the top-level `docx` mapping in `manuscript/defaults.yml`, YAML includes, or entry front matter.

## Document-level `docx` fields

| Key | Type / Values | Description |
| --- | --- | --- |
| `reference-doc` | Path to a `.docx` file | Relative paths start at the entry Markdown file’s directory, even when a YAML preset supplies the path. Typeast applies the configured styles and layout to this base document. |
| `page-size` | `A4`, `A3`, `Letter` | Override the reference paper size before Pandoc fits content to the page. |
| `margin-cm` | Positive number or four edges | Use one value for all edges or [set a binding edge](#paper-margins). |
| `header-distance-cm` | Number (`>= 0`) | Distance from top paper edge to header |
| `footer-distance-cm` | Number (`>= 0`) | Distance from bottom paper edge to footer |
| `compress-images` | Boolean | Set `false` to disable Word automatic image compression on save |
| `initial-header-style` | Style key string | Styles the first default header (creating a blank header if needed) |
| `header-style` | Style key string | Selects a paragraph style for headers (part > layout `header.style` > document default) |
| `page-numbering` | `{format, start}` | Document/part page numbering (`upperRoman`, `lowerRoman`, `decimal`, optional positive `start`) |
| `page-number-position` | `{relative-to: bottom-margin, offset-pt: N}` | Anchors a native Word footer frame (`w:framePr`) containing the `PAGE` field relative to the bottom margin (`+` down, `-` up), keeping it in the footer story |
| `defaults` | Mapping | Writes `w:docDefaults`: `reset`, `font-east-asian`, `font-latin`, `language`, `language-east-asian` |
| `grid` | Mapping | East Asian document grid: `type` (`default`, `lines`, `linesAndChars`, `snapToChars`), `line-pitch-pt` |
| `typography` | Mapping | `punctuation-compression` (bool), `balance-fullwidth-halfwidth` (bool), `compatibility-mode` (`11`, `12`, `14`, `15`) |
| `styles` | Mapping by Word style key | Overrides or creates paragraph, character, and table styles |

`parse` checks the top-level keys, mapping shapes and simple values. The built-in `layout::page-defaults` rule supplies the header and page numbering options. `render` and `publish` check the final Layout matches, open the reference document and resolve styles. Use a real render to test a new style or template.

- `defaults.reset: true` clears the reference document’s `w:docDefaults` before applying the supplied fallback fonts and languages. It leaves the `Normal` style intact.
- `grid.type` defaults to `lines` when a grid is supplied. A positive `line-pitch-pt` must round to at least one twip (1/20 pt).
- `page-number-position` requires `relative-to: bottom-margin`. The optional `offset-pt` defaults to `0` and must be finite. Choose a paper size, margins or a reference document as described [below](#paper-margins).

## Paper and binding margins {#paper-margins}

For two-sided printing, provide the top, bottom, inside and outside margins in centimetres. The larger inside margin changes sides on facing pages. Word stores this setting for the whole document. It is independent of odd and even headers.

```yaml
docx:
  page-size: A4
  margin-cm: {top: 2, bottom: 2.5, inside: 3, outside: 1.5}
```

For fixed left and right margins use `{top: 2, bottom: 2.5, left: 3, right: 1.5}`. That form turns mirroring off. Specify all four positive values in a single convention. A number such as `2` still applies the same margin on all sides. If one profile needs mirrored margins and another needs fixed sides, define the full mapping separately in each profile. A partial override merges with inherited keys.

The Writer resolves the printable area **before** Pandoc places images. If a Layout rule matches or you supply `page-size`, `margin-cm` or `reference-doc`, it takes each dimension from the explicit settings, then the first section of the reference DOCX. [Page defaults](/builtins/layout#paper-defaults) fill the remaining gaps. With no reference, these two examples illustrate the result.

| Only setting | Paper | Left and right margins | Printable width |
| --- | --- | --- | --- |
| `margin-cm: 5` | Letter | 5 cm each | 11.59 cm |
| `page-size: A4` | A4 | 3.175 cm each | 14.65 cm |

The defaults apply to missing values only. A zero margin in a reference DOCX stays zero. For landscape pages, set both dimensions in the template. Word fills in a missing width or height independently, even when the orientation is landscape. A Layout can call `ctx.document.add_table()` even if the entry omits the paper settings. With all three options unset and no matching Layout, Pandoc keeps its default behavior.

A Word gutter reserves extra space beyond the margins. For example, an A4 page with 2 cm margins on each side and a 2 cm side gutter has **15 cm** for content. Mirroring swaps the edges and keeps this width. A top gutter reduces height instead, leaving **17 cm** across the page. Pandoc fits wide images to that width. The built-in header tab and the page number frame use the same calculation for their section.

Typeast keeps the original template intact and preserves the Word gutter in the output. If the combined settings leave no width or height, the Writer reports `invalid_docx_option` before DOCX conversion. Check `docx.margin-cm` if supplied, otherwise check `docx.reference-doc` against the selected paper size. Changing margins later in Layout cannot resize an image Pandoc already placed.

## Local file names {#local-files}

In `docx.reference-doc` and the top-level fields `bibliography`, `csl` and `citation-abbreviations`, write a local filename exactly as it appears on disk. The same rule applies to each item in a bibliography list. Typeast decodes percent escapes once in a `file:` URI.

| `bibliography` value | File beside the entry Markdown file |
| --- | --- |
| `"data%20set.bib"` | `data%20set.bib` |
| `"file:data%20set.bib"` | `data set.bib` |
| `"file:data%2520set.bib"` | `data%20set.bib` |

The DOCX Writer resolves relative image targets in the AST and the metadata paths above against the entry directory. Pandoc runs in a private temporary directory, so restored snapshots can use relocated resources even when the manuscript directory is absent. Hyperlinks remain relative to the output location. If the specified reference document is missing, the Writer reports `invalid_resource` with the entry path and the `docx.reference-doc` field.

The snapshot fingerprints the file the DOCX writer reads. Typeast escapes literal percent signs only when passing filenames to Pandoc. The metadata in `parse -o` and the snapshot’s `pandoc` object keeps its original spelling.

### Citation files in Word properties {#citation-properties}

Pandoc needs a resolved filename to read a local citation file. It can also copy that filename into a Word custom property. Before Write, Layout and `post-render` run, the DOCX Writer checks `docProps/custom.xml` for `bibliography`, `csl` and `citation-abbreviations`. It changes a property only when its name and value match the file passed to Pandoc.

- Relative paths and relative `file:` URIs keep their spelling from the final AST. For example, `../refs/paper.bib` stays relative even when rendering a Git revision or restoring a snapshot in a new workspace.
- An explicit absolute local path or absolute local `file:` URI still works for citation processing. The Writer omits the corresponding property from the DOCX.
- A bibliography list still supplies all its files to Pandoc. The Writer preserves any empty property Pandoc generates for the list and leaves unrelated properties untouched.

Pandoc can also create an empty text property for a top-level mapping such as `build`. The Writer removes these placeholders. It keeps scalar values, including explicitly empty strings, and leaves the mapping available to Pandoc and plugins.

This applies to newly rendered documents. Rebuild an existing DOCX from source to update its properties. Review any absolute paths you supplied before sharing an AST or snapshot.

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

## Native Word charts {#chart-relationships}

A Write rule or a DOCX hook can insert an editable chart using the native document package. Give each chart an internal relationship from its containing part. If it declares `externalData`, create that relationship on the chart part itself. For example, a target of `../embeddings/Series.xlsx` on `word/charts/chart1.xml` resolves to `word/embeddings/Series.xlsx`.

During `render` and `publish`, Typeast follows these references in the main story and chart-bearing headers, footers, notes and comments. A missing chart, embedded target or content type, a malformed chart XML part or an ambiguous relationship fails with [`invalid_docx`](../extending/word-and-postprocess#docx-integrity). Inspect `field` for the affected part. A chart can use cached values alone. External workbook links are never fetched. Check the actual source values and the ability to refresh a sheet separately.

## Style definitions (`docx.styles.<key>`)

Configure existing styles by Word name (`Normal`, `Body Text`, `Heading 1`, `Header`, etc.) or create new ones by specifying `type: paragraph`, `type: character`, or `type: table`.

### Metadata & inheritance

| Field | Values | Meaning |
| --- | --- | --- |
| `type` | `paragraph`, `character`, `table` | Required to create a style. For an existing style, the declared type must match. |
| `built-in` | Boolean | `true` marks the style as a Word built-in and `false` marks it as custom. Omit the field to preserve the existing setting. |
| `inherit` | Boolean | `false` removes the base style. A new paragraph style otherwise inherits `Normal`. |
| `display-name` | String | Renames a custom style's display name in Word while keeping the stable YAML/Python key |
| `retain-name-alias` | Boolean | Set `true` to add the previous name to the Word style’s aliases when renaming it. |

If a style is missing and the only setting is `display-name`, Typeast skips it. This lets a shared preset rename an optional plugin style. A character style cannot set paragraph properties. Only a table style can use the `table` section.

Choose a nonempty `display-name` without surrounding whitespace, commas, double quotes, backslashes, tabs or line breaks. The name must be unique across style names and aliases, ignoring case. Word localizes built-in style names, so Typeast only renames custom styles.

When merging `docx.styles`, a later `font` clears earlier `font-latin` and `font-east-asian` unless the same layer sets them too. Switching units for line spacing, paragraph spacing or indentation replaces the earlier unit. A first-line indent also replaces a hanging indent and vice versa. Choose one alternative per layer.

### Font & text properties

| Field | Values | Meaning |
| --- | --- | --- |
| `font` | String | Sets both Western and East Asian fonts |
| `font-latin`, `font-east-asian` | String | Overrides Western or East Asian font independently |
| `size-pt` | Positive number | Font size in points for both regular (`w:sz`) and complex scripts (`w:szCs`). Omit to keep the style’s existing sizes. |
| `bold` | Boolean | Bold text |
| `small-caps` | Boolean | Display lowercase letters as small capitals, preserving the stored text |
| `letter-spacing-pt` | Signed number | Add or subtract a fixed gap between characters in points, rounded to 1/20 pt. Use zero to reset it. |
| `font-color` | Quoted 6-digit hex RGB (optional `#`) | Fixed text color overriding reference-doc color and theme tint/shade (e.g. `'000000'`) |
| `kerning-pt` | Nonnegative number | Minimum font size in points for kerning |

### Paragraph properties

Character styles cannot set paragraph layout.

| Field | Values | Meaning |
| --- | --- | --- |
| `alignment` | `left`, `center`, `right`, `justify` | Paragraph horizontal alignment |
| `tab-stops` | List | [Tab positions, alignment and leaders](#tab-stops) |
| `line-spacing` / `line-spacing-pt` | Positive number | Multiple line spacing or fixed points (choose one) |
| `space-before-pt` / `space-before-lines` | Number (`>= 0`) | Space before paragraph in points or lines (choose one unit) |
| `space-after-pt` / `space-after-lines` | Number (`>= 0`) | Space after paragraph in points or lines (choose one unit) |
| `first-line-chars` | Number (`>= 0`) | First-line indent in characters (`0` disables; includes pt fallback when font size is known) |
| `left-indent-pt` / `left-indent-chars` | Nonnegative number | Left indent in points or characters |
| `hanging-indent-pt` / `hanging-indent-chars` | Nonnegative number | Hanging indent (mutually exclusive with `first-line-chars`) |
| `outline-level` | `1`–`9` or `body` | Enables custom heading styles to appear in Word's automatic TOC |
| `numbering` | `false` | Clears inherited list/bullet numbering to avoid stale Pandoc numbering IDs |
| `page-break-before` | Boolean | Starts paragraph on a new page |
| `keep-with-next` | Boolean | Keeps paragraph on the same page as the following paragraph |
| `keep-together` | Boolean | Keeps all lines of the paragraph on one page |
| `widow-control` | Boolean | Word widow/orphan line control |
| `snap-to-grid` | Boolean | Snaps paragraph lines to the document grid |
| `border-bottom-pt` | Number (`>= 0`) | Bottom border width in points (`0` removes border) |
| `border-bottom-space-pt` | Integer `0`–`31` | Spacing between text and bottom border (used with `border-bottom-pt`) |

### Letter spacing and tab stops {#tab-stops}

```yaml
docx:
  styles:
    Issue Label:
      type: character
      small-caps: true
      letter-spacing-pt: 1.5
    Amount:
      type: paragraph
      tab-stops:
        - {position-pt: 34, alignment: decimal}
    Index Line:
      type: paragraph
      tab-stops:
        - {position-pt: 420, alignment: right, leader: dots}
```

Use a real tab between a label and its page number in an index paragraph. In a Word table a cell containing just a number can align to a decimal stop without a leading tab. Adding one can push the amount onto a second line.

Each stop needs a nonnegative `position-pt`. Word stores positions in twentieths of a point. Positions must remain distinct after rounding. Choose `left` (default), `center`, `right`, `decimal`, `bar` or `clear` for `alignment`. Choose `none` (default), `dots`, `dashes`, `lines`, `heavy` or `middle-dot` for `leader`. An explicit list replaces the style's own stops. Use `[]` to remove them, or `clear` at a specific position to cancel an inherited stop. Character styles cannot set tabs.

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
- `alignment` accepts `left`, `center` or `right`. `vertical-alignment` accepts `top`, `center` or `bottom`. Use a nonnegative `cell-padding-pt` and a positive `body-row-min-height-cm`. Minimum height applies to data rows only.
- Table border widths, including `header-border-bottom-pt`, must be `0` or between `0.25` and `12` pt inclusive.
- `borders` accepts `top`, `bottom`, `left`, `right`, `insideH`, and `insideV` in points (`0` means no border).
- The [`write::table-header` rule](../builtins/table-header) uses `header-border-bottom-pt` to place the rule below the last repeated header row and draws group rules for split subcolumns in multi-row headers while skipping vertical merge continuations.
- `allow-row-split: false` keeps table rows from splitting across pages.

The Writer records `body-row-min-height-cm` under the Word table style’s `style_id` before Write. After Write and Layout, it uses each table’s final style ID to fill in missing data row heights, including on newly added rows. Renaming a style keeps its minimum. Another style with a different ID can reuse the old name without inheriting that minimum. The Writer skips IDs that no longer exist.

The Writer preserves repeating headers, explicit heights and explicit `WD_ROW_HEIGHT_RULE.AUTO`. Setting `row.height = None` restores the style minimum unless automatic sizing is selected. To clear an explicit automatic rule too, set `row.height_rule = None`.

::: tip Raw OpenXML style names
Raw OpenXML blocks may reference style names in `w:pStyle` or `w:rStyle`; after writing, Typeast resolves names that are not already valid style IDs to the reference document's actual Word style IDs.
:::
