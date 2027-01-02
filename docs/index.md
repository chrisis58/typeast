---
layout: home

hero:
  name: Typeast
  text: Write in Markdown. Share an editable Word document.
  tagline: Combine chapters, reuse styles and number references. Review Git changes in Word or add your own formatting rules in Python.
  image:
    src: /logo.svg
    alt: Typeast logo
  actions:
    - theme: brand
      text: Quick Start
      link: /guide/getting-started
    - theme: alt
      text: Browse Examples
      link: /examples/
    - theme: alt
      text: Build a Plugin
      link: /extending/plugin-tutorial

features:
  - title: Pure Markdown, Editable Word
    details: Keep chapters clean and readable in plain text while delivering native DOCX files where collaborators can edit prose, equations, and tables directly in Word.
  - title: Reusable Styles & Section Layouts
    details: Centralize paper size, fonts, three-line tables, running headers, and Roman/Arabic page numbering in YAML presets—update one style to restyle every chapter.
  - title: Multi-File Composition & Profiles
    details: Reorder chapters with .compose links. Switch profiles to produce a draft and a review copy from the same manuscript.
  - title: Built for Git & AI Agents
    details: Have an agent check a chapter edit. Review the source changes line by line in Git or read a marked copy in Word.
  - title: Cross-Platform Core, Optional Word Automation
    details: Generate DOCX files with bundled Pandoc. Use Windows desktop Word to refresh fields, check pagination or export a PDF.
  - title: Extensible Python Pipeline
    details: Use a Python plugin to turn CSV data into a formatted Word table or apply a journal’s header and page numbering rules across manuscripts.
---

## A six-page journal article

Three equations sit centered on page 4 with their numbers aligned at the right margin. The results table on page 5 shares its formatting rule with both tables in the [math note][brief-pdf]. The equations and tables remain editable in Word.

<!-- @include: @/.vitepress/article.inc#preview -->

[Equation and table layout](./examples/article) · [DOCX][paper-docx] · [PDF][paper-pdf] · [All examples](./examples/)

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes][notice]

<!-- @include: @/.vitepress/article.inc#links -->

## A community library bid

One manuscript supplies a 26-page bid, a commercial offer and a technical response without prices. Each edition numbers the chapters it includes, so all 20 links in the response matrix lead to the right clauses.

<!-- @include: @/.vitepress/tender.inc#preview -->

[Editions and references](./examples/tender) · [Combined DOCX][Bid-docx] · [Combined PDF][Bid-pdf] · [Response matrix][matrix]

The project, organizations and prices are fictional. The manuscript, diagrams and code use the [MIT License][tender-license].

<!-- @include: @/.vitepress/tender.inc#links -->

## A software user manual

In the PackBox Studio manual, a folding diagram and its caption span pages 21 and 22 of the Word edition. The print profile brings them together on page 22 using the same Markdown.

<!-- @include: @/.vitepress/manual.inc#preview -->

[Pagination and numbering](./examples/manual) · [DOCX][manual-docx] · [Word PDF, 30 pages][manual-pdf] · [Print PDF, 31 pages][manual-print]

The original manual and illustrations are by sbarrak. [Source and MIT notices][manual-notice]

<!-- @include: @/.vitepress/manual.inc#links -->

## A monthly report with editable charts

One observation feeds the opening paragraph, a chart and a table in the June issue of *Real Earnings*. The chart carries its own worksheet, so an editor can inspect the plotted values in Word.

<!-- @include: @/.vitepress/report.inc#preview -->

[From data to Word](./examples/report) · [June DOCX][report-06-docx] · [June PDF][report-06-pdf] · [May PDF][report-05-pdf] · [BLS sources and reprint notes][report-notice]

<!-- @include: @/.vitepress/report.inc#links -->

## One arithmetic paper in three layouts

The same question gets a grid in the standard booklet, a full page in large print and a single row in the teacher key. The workspace keeps all 36 questions in one Markdown file.

<!-- @include: @/.vitepress/exam.inc#preview -->

[Question layout](./examples/exam) · [Standard DOCX][exam-standard-docx] · [Large-print PDF][exam-large-pdf] · [Teacher key PDF][exam-key-pdf] · [Source and licence][exam-notice]

© Crown copyright 2024. Contains material developed by the Standards and Testing Agency for 2024 national curriculum assessments and licensed under [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)

<!-- @include: @/.vitepress/exam.inc#links -->
