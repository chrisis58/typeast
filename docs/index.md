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
    details: Reorder chapters with .compose links. Switch profiles to produce a draft and a review copy from the same manuscript.
  - title: Built for Git & AI Agents
    details: Have an agent check a chapter edit. Review the source changes line by line in Git or read a marked copy in Word.
  - title: Cross-Platform Core, Optional Word Automation
    details: Generate DOCX files with bundled Pandoc. Use Windows desktop Word to refresh fields, check pagination or export a PDF.
  - title: Extensible Python Pipeline
    details: Use a Python plugin to turn CSV data into a formatted Word table or apply a journal’s header and page numbering rules across manuscripts.
---

## A six-page journal article

The same plugin builds this article and a [one-page math note][brief-pdf] from Markdown and CSV. The article also uses BibTeX for citations. Open page 4 for the numbered equations and page 5 for the results table. Both are editable in Word.

<!-- @include: @/.vitepress/article.inc#preview -->

[Full guide](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [All examples][examples]

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes][notice]

<!-- @include: @/.vitepress/article.inc#links -->
