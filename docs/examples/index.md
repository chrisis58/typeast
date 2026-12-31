---
title: Examples
description: See how Typeast keeps equations editable, updates links across editions and controls where captions fall in Word.
featuredOnly: true
---

# Examples

Typeast applies a workspace’s formatting rules each time it builds a Word document. The PDFs show the layout. The matching DOCX files let you edit the equations, tables and illustrations in Word.

## Journal article and math note

- **Centered equations, right-aligned numbers.** On [page 4 of the article][paper-pdf], three equations of different lengths are centered between the text margins. Their numbers line up at the right margin. Each equation is still editable in Word.
- **One table style for CSV and Markdown.** In the [math note][brief-pdf], Table 1 comes from CSV and Table 2 from Markdown. One formatting rule draws the same three horizontal lines on both tables.

<!-- @include: @/.vitepress/article.inc#preview -->

[How the layout works](./article) · [Article DOCX][paper-docx] · [Math note DOCX][brief-docx] · [Source and attribution][notice]

## Community library bid

- **References follow the chapter order.** The same response appears as clause 6.1 in the [combined bid][Bid-pdf] and 1.1 in the [technical response][Technical-pdf]. The plugin recalculates the clause number for each edition. The link in row R01 of each response matrix leads to the same passage.
- **Landscape tables, continuous page numbers.** The [response matrix][matrix] occupies its own Word section. Portrait page 24 flows into landscape pages 25–26, with continuous page numbers and a repeated header row.

<!-- @include: @/.vitepress/tender.inc#preview -->

[How the editions work](./tender) · [Combined DOCX][Bid-docx] · [Commercial PDF][Price-pdf] · [Technical PDF][Technical-pdf] · [MIT license][tender-license]

The project and organizations are fictional.

## PackBox Studio user manual

- **The caption follows the diagram.** The [Word edition][manual-pdf] splits them across pages 21 and 22. The [print edition][manual-print] changes the figure style so both fit on page 22. The Markdown stays the same.
- **Numbering continues across sections.** The manual plugin shares a numbering sequence across lists. Typeast asks Word to repaginate before PDF export, preserving steps 1–42 in both editions.

<!-- @include: @/.vitepress/manual.inc#preview -->

[Compare the layouts](./manual) · [Editable DOCX][manual-docx] · [Word PDF][manual-pdf] · [Print PDF][manual-print] · [Source and MIT notices][manual-notice]

<!-- @include: @/.vitepress/article.inc#links -->
<!-- @include: @/.vitepress/tender.inc#links -->
<!-- @include: @/.vitepress/manual.inc#links -->
