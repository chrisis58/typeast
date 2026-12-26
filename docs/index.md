---
layout: home

hero:
  name: Typeast
  text: Markdown to Editable Word, Built for Real Documents
  tagline: Compose multi-chapter Markdown manuscripts into publication-ready DOCX files with reusable styles, section-scoped headers, Git diff review, and Python plugins.
  image:
    src: /logo.svg
    alt: Typeast logo
  actions:
    - theme: brand
      text: Quick Start
      link: /guide/getting-started
    - theme: alt
      text: See Examples
      link: /guide/article-example
    - theme: alt
      text: Build a Plugin
      link: /extending/plugin-tutorial

features:
  - title: Separation of Content & Layout
    details: Author chapters in plain Markdown while centralizing page geometry, fonts, tables, running headers, and page numbering in YAML and reusable style sets.
  - title: Multi-File Composition & Profiles
    details: Insert chapters anywhere in Markdown with .compose links, share configuration via YAML includes and scoped provide/inject, and switch between draft, preview, interactive, and release builds with --profile.
  - title: Built for Collaboration & Git Review
    details: Plain-text manuscripts work seamlessly with Git and AI coding agents. Compare working-tree changes against any Git commit directly inside Word as comments or strikethroughs.
  - title: Extensible 5-Stage Pipeline
    details: Plug in custom parsers, Pandoc AST renderers, native python-docx section layouts, six lifecycle hook stages, and Windows desktop Word automation for fields, TOCs, and PDF export.
  - title: Machine-Readable Diagnostics
    details: Preflight checks, pipeline inspection, and built-in help all support --json output with stable error codes, file paths, and field hints for CI and agent workflows.
  - title: Single Wheel, Packaged Help
    details: One Python package bundles the engine, workspace CLI, built-in extensions, and bilingual offline documentation accessible via typeast inspect.
---

## A six-page journal article

This article was built from Markdown and CSV. Explore the equations on page 4 and the results table on page 5, then download the DOCX to edit them in Word.

<!-- @include: @/.vitepress/article.inc#preview -->

[Full guide](./guide/article-example) · [DOCX][paper-docx] · [PDF][paper-pdf] · [All examples][examples]

Adapted from a [JOSS paper](https://doi.org/10.21105/joss.07110) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Credits and changes][notice]

<!-- @include: @/.vitepress/article.inc#links -->
