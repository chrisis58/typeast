---
layout: home

hero:
  name: Typeast
  text: Write in Markdown, Deliver Editable Word
  tagline: Turn multi-chapter Markdown manuscripts into publication-ready DOCX files with reusable styles, automated numbering, Git diff review in Word, and Python plugins.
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
    details: Combine chapters anywhere with .compose links and switch between fast drafts, review copies, and final releases with --profile.
  - title: Built for Git & AI Agents
    details: Plain-text manuscripts, deterministic builds, structured --json diagnostics, and Word-native Git diff comments let humans and AI agents collaborate safely.
  - title: Cross-Platform Core, Optional Word Automation
    details: Build DOCX files anywhere with bundled Pandoc; opt into Windows desktop Word automation only when you need TOC field updates, pagination passes, or PDF export.
  - title: Extensible Python Pipeline
    details: Plug in custom parsers, Pandoc AST renderers, section layouts, and lifecycle hooks through one clean Python API—packaged with offline bilingual help.
---

## A six-page journal article

This article was built from Markdown, BibTeX, and CSV. Explore the numbered equations on page 4 and the results table on page 5, then download the DOCX to edit them directly in Word.

<!-- @include: @/.vitepress/article.inc#preview -->

[Full guide](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [All examples][examples]

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes][notice]

<!-- @include: @/.vitepress/article.inc#links -->
