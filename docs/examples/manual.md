---
title: Rebuild the PackBox Studio user manual
description: Build an illustrated Word manual from one Markdown file. Edit a caption, follow the numbered steps across pages and compare two PDF layouts.
---

# Rebuild the PackBox Studio user manual

Open page 21 of the [Word edition][manual-pdf]. The five views of the folding box fill the rest of the page, and the caption starts on page 22. In the [print edition][manual-print], the illustration and its caption appear together on page 22. Both editions use the [same manuscript][manual-caption] and nine PNGs.

<!-- @include: @/.vitepress/manual.inc#preview -->

[Editable DOCX][manual-docx] · [Word PDF, 30 pages][manual-pdf] · [Print PDF, 31 pages][manual-print]

This English manual and its artwork are by sbarrak. The [source and MIT notices][manual-notice] link to the original Markdown, DOCX and PDF. The example uses the original DOCX and PDF only for comparison.

## Build the editable manual

<!-- @include: @/.vitepress/manual.inc#versions -->

With Git, [uv](https://docs.astral.sh/uv/) and Python 3.10 or later, run these commands in an empty directory. The lockfile selects the PyPI release of Typeast. Building the DOCX works without Word.

```sh
<!-- @include: @/.vitepress/manual.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
```

Open `output/PackBox-Studio-User-Manual.docx`. Try editing a shortcut in the Part 7 reference. Its three tables are among the 16 native Word tables in the manual. Save lasting edits in Markdown so they survive the next build.

## Change a caption without changing the alternative text

Find this pair in Part 3 of [main.md][manual-caption].

<!-- @include: @/.vitepress/manual.inc#manual-caption -->

Change only the bold line to `**Figure 13 — Workspace overview.**`. Close the DOCX and run the publish command again. On page 8 of the preview, the caption sits below the window diagram. In your new DOCX, check the updated caption and open the picture’s alternative text. It still reads `Figure 13`.

The [`transform::chapters` rule][manual-structure] takes a standalone bold paragraph immediately after a figure as the visible caption. It leaves the image description intact. This convention belongs to the manual plugin.

## Compare the two layouts

On Windows with desktop Word, run both profiles from the same directory. To compare against the published previews, undo the caption edit first.

```sh
uv sync --locked --extra word
uv run --no-sync typeast publish manuscript/main.md --profile pdf
uv run --no-sync typeast publish manuscript/main.md --profile print
```

| Profile | PDF in `output/` | What to look for |
| --- | --- | --- |
| `pdf` | `PackBox-Studio-User-Manual.pdf` | Part 6 starts on page 24, as in the original DOCX opened in Word. |
| `print` | `PackBox-Studio-Print.pdf` | Part 6 starts on page 25, as in the original published PDF. |

The [print settings][manual-defaults] keep figures and selected headings with the following paragraph, enable widow control for body text and reduce the bottom margin by two points. Pagination can vary with fonts and Word versions.

The [`write::instructions` rule][manual-native] keeps a single numbering sequence for all 42 steps. The built-in [PDF export hook](../builtins/export-pdf) asks Word to repaginate before export. Check that page 6 continues with steps 4 and 5 in both files. The [comparison notes][manual-findings] explain how the two layouts were checked against their originals.

<!-- @include: @/.vitepress/manual.inc#links -->
