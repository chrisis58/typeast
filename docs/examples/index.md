---
title: Examples
description: Explore editable Word equations, live references, page layout, chart data and answer spaces across five Typeast workspaces.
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

## Monthly earnings report

- **One value reaches three places.** The [June report][report-06-pdf] uses the same monthly change in the opening paragraph, the last bar of Chart 1 and Table A-1. Open the [DOCX][report-06-docx] to edit the chart’s embedded worksheet.
- **Earlier issues keep their figures.** The [May issue][report-05-pdf] preserves its original numbers even where the June release revised them. Each profile selects the data for its issue.

<!-- @include: @/.vitepress/report.inc#preview -->

[Follow one number](./report) · [June DOCX][report-06-docx] · [May DOCX][report-05-docx] · [BLS sources and reprint notes][report-notice]

## Arithmetic exam

- **Give pupils room to work.** Question 20 shares [page 10 of the standard paper][exam-standard-pdf] with a fraction question. In [large print][exam-large-pdf] the multiplication gets all of page 11.
- **Keep the key separate.** All three editions share 36 questions. Only the teacher profile reads the answers and places them next to the calculations and marks.

<!-- @include: @/.vitepress/exam.inc#preview -->

[Compare the editions](./exam) · [Standard DOCX][exam-standard-docx] · [Large-print DOCX][exam-large-docx] · [Teacher key PDF][exam-key-pdf] · [Source and licence][exam-notice]

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/article.inc#links -->
<!-- @include: @/.vitepress/tender.inc#links -->
<!-- @include: @/.vitepress/manual.inc#links -->
<!-- @include: @/.vitepress/report.inc#links -->
<!-- @include: @/.vitepress/exam.inc#links -->
