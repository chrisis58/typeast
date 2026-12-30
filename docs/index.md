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
      text: See Journal Example
      link: /guide/article-example
    - theme: alt
      text: Build a Plugin
      link: /extending/plugin-tutorial

features:
  - title: Pure Markdown, Editable Word
    details: Keep chapters clean and readable in plain text while delivering native DOCX files where collaborators can edit prose, equations, and tables directly in Word.
  - title: Reusable Styles & Section Layouts
    details: Centralize paper size, fonts, three-line tables, running headers, and Roman/Arabic page numbering in YAML presets—update one style to restyle every chapter.
  - title: Multi-File Composition & Profiles
    details: Arrange chapters with .compose links. Define profiles for drafts and review copies, then select one with --profile.
  - title: Built for Git & AI Agents
    details: Check edits with parse --json, preview rule matches with inspect pipeline and review changes in Word with the git-review hook.
  - title: Cross-Platform Core, Optional Word Automation
    details: Generate DOCX files with bundled Pandoc. Use Windows desktop Word to refresh fields, check pagination or export a PDF.
  - title: Extensible Python Pipeline
    details: Select Pandoc nodes with CSS-style selectors. Transform the AST, edit native Word objects and lay out sections with Python.
---

## A six-page journal article

This article was built from Markdown, BibTeX, and CSV. Explore the numbered equations on page 4 and the results table on page 5, then download the DOCX to edit them directly in Word.

<!-- @include: @/.vitepress/article.inc#preview -->

[Full guide](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [All examples][examples]

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes][notice]

<!-- @include: @/.vitepress/article.inc#links -->
