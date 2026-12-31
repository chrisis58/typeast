---
title: Page layout and numbering in the PackBox Studio manual
description: One Markdown manuscript produces two layouts. The print profile keeps a diagram with its caption, and both PDFs preserve 42 numbered steps across sections.
---

# Page layout and numbering in the PackBox Studio manual

One [English manuscript][manual-caption] and nine illustrations produce a 30-page Word edition and a 31-page print edition. The workspace switches layouts through a Typeast profile.

- **Figures stay with their captions in print.** In the [Word edition][manual-pdf], five views of a folding box appear on page 21 and the caption falls on page 22. The [print edition][manual-print] keeps the diagram and caption together on page 22.
- **Steps continue across sections.** The manual plugin assigns separate lists to one Word numbering sequence. Page 6 of both PDFs goes from step 4 to step 5, and the sequence continues through step 42.

<!-- @include: @/.vitepress/manual.inc#preview -->

[Editable DOCX][manual-docx] · [Word PDF, 30 pages][manual-pdf] · [Print PDF, 31 pages][manual-print]

This English manual and its artwork are by sbarrak. The [source and MIT notices][manual-notice] link to the original Markdown, DOCX and PDF. The example uses the original DOCX and PDF only for comparison.

## Compare the two layouts

| Profile | Preview | Where Part 6 starts |
| --- | --- | --- |
| `pdf` | [Word PDF][manual-pdf] | Page 24, as in the original DOCX opened in Word. |
| `print` | [Print PDF][manual-print] | Page 25, as in the original published PDF. |

The plugin assigns the `Manual Plate` style to picture paragraphs. The [print profile][manual-defaults] enables `keep-with-next` for that style so Word keeps each picture with the caption that follows it. The same setting keeps second- and third-level headings with their text. The profile also enables widow control for body text and reduces the bottom margin by two points. Fonts and Word versions can affect pagination.

The [`write::instructions` rule][manual-native] reuses one numbering ID across ordered lists. In [tests with this manual][manual-findings], exporting immediately after opening the DOCX in Word caused step 5 to restart at 1. Typeast’s [PDF export hook](../builtins/export-pdf) asks Word to repaginate before it exports the file.

## Build the editable manual

<!-- @include: @/.vitepress/manual.inc#versions -->

With Git, [uv](https://docs.astral.sh/uv/) and Python 3.10 or later, run these commands in an empty directory. The lockfile selects the PyPI release of Typeast. Building the DOCX works without Word.

```sh
<!-- @include: @/.vitepress/manual.inc#clone -->
uv sync --locked
uv run --locked typeast publish manuscript/main.md
```

The resulting `output/PackBox-Studio-User-Manual.docx` contains 16 native Word tables, including the three keyboard and mouse reference tables in Part 7.

On Windows with desktop Word, the following profiles create `PackBox-Studio-User-Manual.pdf` and `PackBox-Studio-Print.pdf` in `output/`.

```sh
uv sync --locked --extra word
uv run --no-sync typeast publish manuscript/main.md --profile pdf
uv run --no-sync typeast publish manuscript/main.md --profile print
```

## Change a caption without changing the alternative text

Find this pair in Part 3 of [main.md][manual-caption].

<!-- @include: @/.vitepress/manual.inc#manual-caption -->

Change only the bold line to `**Figure 13 — Workspace overview.**`. Close the DOCX and run the publish command again. On page 8 of the preview, the caption sits below the window diagram. In your new DOCX, check the updated caption and open the picture’s alternative text. It still reads `Figure 13`.

The [`transform::chapters` rule][manual-structure] takes a standalone bold paragraph immediately after a figure as the visible caption. It leaves the image description intact. This convention belongs to the manual plugin.

<!-- @include: @/.vitepress/manual.inc#links -->
