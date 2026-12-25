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
      text: What is Typeast?
      link: /guide/what-is-typeast
    - theme: alt
      text: Build a Plugin
      link: /extending/plugin-tutorial

features:
  - title: Separation of Content & Layout
    details: Author chapters in plain Markdown while centralizing page geometry, fonts, tables, running headers, and page numbering in YAML and reusable style sets.
  - title: Multi-File Composition & Profiles
    details: Assemble chapters in list order with composable-markdown, share configuration via YAML includes and scoped provide/inject, and switch between draft, preview, interactive, and release builds with --profile.
  - title: Built for Collaboration & Git Review
    details: Plain-text manuscripts work seamlessly with Git and AI coding agents. Compare working-tree changes against any Git commit directly inside Word as comments or strikethroughs.
  - title: Extensible 5-Stage Pipeline
    details: Plug in custom parsers, Pandoc AST renderers, native python-docx section layouts, six lifecycle hook stages, and Windows desktop Word automation for fields, TOCs, and PDF export.
  - title: Machine-Readable Diagnostics
    details: Preflight checks, pipeline inspection, and built-in help all support --json output with stable error codes, file paths, and field hints for CI and agent workflows.
  - title: Single Wheel, Packaged Help
    details: One Python package bundles the engine, workspace CLI, built-in extensions, and bilingual offline documentation accessible via typeast inspect.
---
