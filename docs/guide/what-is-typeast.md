# What is Typeast?

**Typeast** is an extensible Markdown rendering and configurable document build engine that turns plain-text Markdown manuscripts into editable Microsoft Word (`.docx`) documents—together with structured build reports (`.build.json`).

Instead of treating Word export as a one-shot file conversion, Typeast models document production like a software build:

- **Source files stay clean**: Write chapters, notes, tables, equations, and citations in Markdown, organized by folder and tracked in Git.
- **Formatting is declarative and centralized**: Maintain paper size, margins, typography, paragraph/character/table styles, headers, footers, and page numbering in shared YAML configs and reusable Python `StyleSet` definitions.
- **Assembly and build stages are explicit**: Compose multiple Markdown files into one manuscript, validate bindings before rendering, switch workflows with named profiles (`draft`, `preview`, `interactive`, `pdf`), and inspect every step in a JSON build report.
- **Domain rules live in plugins**: Keep the core engine generic while packaging organization-specific cover pages, numbering conventions, anonymization checks, or Word pagination rules as regular Python plugins.

## When Typeast shines

Typeast is designed for **long-form, strictly formatted Word deliverables** where hand-editing DOCX files breaks down:

- **Academic theses and dissertations**: Front matter with Roman page numbers, main chapters with Arabic page numbers, running headers derived from each section title, strict citation/cross-reference validation, blind-review variants, and Word-driven table-of-contents and split-table continuation passes.
- **Technical specifications and engineering reports**: Multi-chapter assemblies with embedded SVG diagrams rasterized to PNG at build time, consistent three-line tables, reusable callout blocks, and automated PDF export.
- **Collaborative and AI-assisted authoring**: Because chapters, styles, and build rules are plain text, multiple authors—and AI coding agents—can edit chapters, run `typeast check manuscript/main.md --json` to pinpoint configuration issues, and review diffs against Git history using `git-review` directly in Word.

## Example workflow at a glance

A real-world workspace typically separates shared formatting, chapter files, and entry files:

```text
my-document/
├── pyproject.toml           # dependencies, packaging and [tool.typeast] workspace settings
├── src/<package>/           # [optional] local plugin extensions, assets/, docs/
├── manuscript/              # [optional] manuscripts, defaults & chapter assets
│   ├── AGENTS.md            # authoring guidelines
│   ├── defaults.yml         # shared docx page setup, styles, build profiles
│   ├── main.md              # recommended main entry combining parts & layout scopes
│   └── chapters/
│       ├── cover.md
│       ├── abstract.md
│       ├── chapter-1.md
│       └── appendix.md
├── tests/                   # [optional] isolated plugin regression tests
└── output/                  # generated DOCX, .build.json, and optional PDF
```

An entry file can combine chapters and switch headers and page numbering per section:

````markdown
---
docx:
  page-size: A4
  margin-cm: 3
build:
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
  output-filename: "Annual Report"
---

[Cover](chapters/cover.md){.compose}

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: Annual Report
  right: {title: true}
page-numbering:
  format: upperRoman
  start: 1
```

[Executive Summary](chapters/abstract.md){.compose}

:::

::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: Annual Report
  right: {title: true}
page-numbering:
  format: decimal
  start: 1
```

[Chapter 1](chapters/chapter-1.md){.compose}

[Appendix](chapters/appendix.md){.compose}

:::
````

From the workspace root, pass the Markdown template to each command. If your workspace defines a `draft` profile, you can also produce a preview.

```sh
typeast check manuscript/main.md                      # Preflight bindings, cycles & queues
typeast publish manuscript/main.md --profile draft    # Fast preview without Word/diff
typeast publish manuscript/main.md                    # Full publication + build report
typeast publish manuscript/main.md --skip-hook git-review          # Clean final copy without Git markup
```

## Package overview

One wheel (`typeast`) ships three cleanly separated subpackages:

| Package | Responsibilities | Common entry points |
| --- | --- | --- |
| `typeast.engine` | Markdown & Pandoc AST processing, DOCX writing, extension contracts, execution traces | `RenderEngine`, `renderer`, `post_parse`, `layout` |
| `typeast.workspace` | Workspace config, plugin loading, preflight checks, publishing, build reports, Word automation, CLI | `inspect_pipeline`, `check`, `render`, `publish` |
| `typeast.builtins` | Built-in parsers, renderers, layouts, lifecycle hooks, and default registration bundles | `RENDER_EXTENSIONS`, `WORKSPACE_EXTENSIONS`, `assemble` |

## Next steps

- Follow the [Quick Start](./getting-started) to install Typeast and build your first document.
- Trace an editable Word document back to its Markdown, CSV and plugin code in the [journal article example](./article-example).
- Read [Workspace & Configuration](./workspace-and-config) to learn `[tool.typeast]`, YAML `include`, `profiles`, and `provide`/`inject`.
- Explore [Built-in Extensions](/builtins/) or jump straight into [Build a Plugin](/extending/plugin-tutorial).
