# What is Typeast?

**Typeast** turns plain Markdown manuscripts into publication-ready, editable Word documents (`.docx`), paired with a structured build report (`.build.json`).

## Why Typeast?

When a Word document grows past a few dozen pages—or needs repeated revisions across a team—hand-formatting breaks down. Typeast brings software engineering ergonomics to Word publishing without forcing reviewers out of Word:

| Pain point in manual Word editing | How Typeast solves it |
| --- | --- |
| Formatting drifts across chapters | Write plain Markdown; centralize fonts, spacing, tables, headers, and page numbers in shared YAML presets. |
| Reordering sections breaks numbering | Compose chapters with `.compose` links; figures, tables, equations, and BibTeX/CSL citations renumber automatically. |
| Binary `.docx` files fight Git and AI tools | Track clean Markdown diffs in Git, let AI agents validate via `--json`, and review assembled changes inside Word with `git-review`. |
| Institutional templates are hard to automate | Extend any stage in Python—parse CSVs, style AST blocks, customize Word sections, or automate TOC updates and PDF export. |

Typeast shines for **theses and dissertations**, **technical specifications**, **research papers**, and **collaborative long-form reports** where the final deliverable must be an editable `.docx`.

## Vision and design principles {#design-principles}

### Keep the focus on the content

Plain Markdown should stay easy to read and edit. A heading like `## Methods` already conveys both its text and level; a reusable renderer and [shared styles](./styling-and-layout) decide how it looks in Word. If a publisher changes heading spacing, one style update covers every chapter.

### Authors are responsible for their content

Authors decide what to publish and remain responsible for accuracy, suitability, and final review. Typeast applies the chosen rules, preserves the author's material, and surfaces technical problems clearly—a successful build means the requested steps completed.

For example, an embedded picture that Word can store may still render as an empty frame; Typeast keeps the original bytes and [warns the author](../reference/docx-options#picture-warnings). Only when a broken package relationship prevents identifying the intended image does Typeast stop and pinpoint the reference.

### Reuse familiar conventions and keep the core small

Domain-specific rules belong in plugins built on tools the community already knows. Plugins work directly on Pandoc's abstract syntax tree (AST) and distribute hook bundles as standard [YAML presets](./workspace-and-config#package-presets). New abstractions are introduced only when recurring needs cannot be expressed cleanly through existing interfaces.

### Design for people and agents together (Agent Native)

Authors and AI agents should reproduce the same build from the same manuscript and configuration, trace every change to its source, and discuss the outcome—with the author deciding what to keep.

Authors record conventions in `AGENTS.md` and run `typeast check manuscript/main.md`; agents pass `--json` to get machine-readable diagnostics; authors review edits in Git or [directly in Word with `git-review`](/builtins/git-review). See [Working with AI Agents](./working-with-agents).

## How a workspace looks

A typical project keeps shared styles, chapters, and entry files cleanly separated:

```text
my-document/
├── pyproject.toml           # Dependencies and [tool.typeast] settings
├── manuscript/
│   ├── defaults.yml         # Shared page setup, styles, and build profiles
│   ├── main.md              # Entry file ordering chapters and layouts
│   └── chapters/
│       ├── overview.md
│       └── methods.md
└── output/                  # Generated DOCX, .build.json, and optional PDF
```

An entry file stays concise and readable:

```markdown
---
docx:
  page-size: A4
  margin-cm: 3
build:
  pre-render: [svg-rasterize]
  pre-publish: [git-review, word-update]
---

[Overview](chapters/overview.md){.compose}

[Methods](chapters/methods.md){.compose}
```

From the workspace root, validate, preview, or publish with a single command:

```sh
typeast check manuscript/main.md                      # Preflight links, bindings & queues
typeast publish manuscript/main.md --profile draft    # Fast draft without Word or Git diff
typeast publish manuscript/main.md                    # Full publication + .build.json report
```

## Next steps

- Follow the [Quick Start](./getting-started) to build your first Word document in two minutes.
- Explore the [Journal Article Example](./article-example) to see editable equations, citations, and CSV tables in action.
- Learn [Workspace & Configuration](./workspace-and-config), [Writing & Composition](./writing-and-composition), and [Styling & Page Layout](./styling-and-layout).
- Collaborating with coding agents? Read [Working with AI Agents](./working-with-agents).
- Ready to write extensions? Start with [Rendering Pipeline & Architecture](/extending/architecture) or [Build a Plugin](/extending/plugin-tutorial).
