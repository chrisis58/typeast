# What is Typeast?

**Typeast** turns Markdown manuscripts into editable Word documents (`.docx`). Each published document comes with a structured build report (`.build.json`).

## Vision and design principles {#design-principles}

### Keep the focus on the content

We want to preserve what makes Markdown useful to authors and developers. The manuscript should be easy to read and edit as plain text. A heading like `## Methods` already conveys both the title and its level. A reusable renderer and [shared styles](./styling-and-layout) determine how that heading looks in Word. If a publisher changes the spacing above headings, one style change should cover every chapter.

### Authors are responsible for their content

Authors decide what to publish and are responsible for its accuracy, suitability and final review. Typeast applies the chosen rendering rules, preserves the author's material and reports technical problems. A successful build means the requested steps completed.

For example, a picture that Word can store may still display as an empty frame. Typeast keeps the embedded bytes and [warns the author](../reference/docx-options#picture-warnings). If a broken package relationship prevents the writer from identifying the intended picture, Typeast stops and explains which reference needs attention.

### Reuse familiar conventions and keep the core small

Keep domain rules in plugins and build on tools the community already knows. A plugin that numbers headings can work directly with `Header` nodes in Pandoc’s abstract syntax tree (AST). A plugin that bundles several hooks can ship a [YAML preset](./workspace-and-config#package-presets) that lists them in the existing build stages. Introduce a new concept only when a recurring need is hard to express clearly through the existing interfaces.

### Design for people and agents together (Agent Native)

Plan for collaboration from the start. Authors and agents should be able to reproduce a build from the same manuscript and configuration, trace changes back to the source and discuss the result. The author decides which edits to keep.

For example, an author can record writing conventions in `AGENTS.md` and run `typeast check manuscript/main.md` to read diagnostics in the terminal. An agent can add `--json` to the same command to get structured diagnostics and propose a fix. The author can review the changes in Git or [in Word with `git-review`](/builtins/git-review).

## When Typeast shines

Typeast is designed for **long-form, strictly formatted Word deliverables** where hand-editing DOCX files breaks down:

- **Academic theses and dissertations**: Front matter with Roman page numbers, main chapters with Arabic page numbers, running headers derived from each section title, strict citation/cross-reference validation, blind-review variants, and Word-driven table-of-contents and split-table continuation passes.
- **Technical specifications and engineering reports**: Multi-chapter assemblies with embedded SVG diagrams rasterized to PNG at build time, consistent three-line tables, reusable callout blocks, and automated PDF export.
- **Collaborative editing** — Contributors can revise separate chapters in Git while a reviewer compares the assembled document with an earlier version in Word.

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
