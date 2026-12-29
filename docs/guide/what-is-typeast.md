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

A Markdown heading like `## Methods` conveys the text and its level. Reusable rules and [shared styles](./styling-and-layout) control how it appears in Word. A change to the spacing in one style reaches every chapter.

### Authors are responsible for their content

Authors decide what to publish and remain responsible for accuracy, suitability, and final review. Typeast applies the chosen rules, preserves the author's material, and surfaces technical problems clearly—a successful build means the requested steps completed.

For example, an embedded picture that Word can store may still render as an empty frame; Typeast keeps the original bytes and [warns the author](../reference/docx-options#picture-warnings). Only when a broken package relationship prevents identifying the intended image does Typeast stop and pinpoint the reference.

### Reuse familiar conventions and keep the core small

Domain-specific rules belong in plugins built on tools the community already knows. Plugins work directly on Pandoc's abstract syntax tree (AST) and distribute hook bundles as standard [YAML presets](./workspace-and-config#package-presets). New abstractions are introduced only when recurring needs cannot be expressed cleanly through existing interfaces.

### Keep the public API easy to find {#public-api}

1. **Use a common entry point.** Plugins import `renderer` for selector rules and `hook` for lifecycle callbacks from `typeast`, alongside context types and the [`toolkit` helpers](../reference/python-api#toolkit). The [Python API reference](../reference/python-api#public-imports) also covers the two specialized packages.
2. **Keep the core independent.** A custom parser can run on an empty `RenderPipeline` without loading the built-in extensions or a workspace.
3. **Let the caller choose defaults.** `RenderEngine` registers the standard extensions. The core runs the pipeline it receives, including a caller's choice of parser.
4. **Recommend one import path per name.** A plugin can keep the same imports when the implementation moves. Use the same paths in examples, offline help and starter projects.

### Accept unfamiliar markup

A manuscript can carry classes and attributes for several tools. If no rule matches `.editor-note`, Typeast leaves that class on the Pandoc node. A plugin can use it later. Reserved build fields and the shape of the AST still follow their documented contracts.

### Enforce execution contracts

The engine owns rule order, node mapping and DOCX integrity. It stops the build if a callback raises an exception, a Transform returns an invalid tree, or two exclusive [sections](/builtins/section) overlap. A callback may already have changed the document, so silently skipping a failed step could publish a partial edit.

### Let plugins decide how to handle their own options

A plugin defines its own parameters and content policies. For an invalid caption spacing value, the plugin can apply a default, issue a warning or raise an error. The same choice belongs to the citation plugin when a reference is missing. Keep these decisions close to the rule that uses the value.

### A single build lifecycle {#single-build-lifecycle}

A build follows one path, `INIT → LOAD → PARSE → RENDER → PUBLISH`. The command chooses where to stop. Given the same input, profile and overrides, `parse`, `render` and `publish` run the same steps up to that point. Each invocation starts at `INIT`. A longer build continues with the result in memory, without repeating the earlier phases.

Validate each result as soon as the required information is available. A failed phase stops the build. Keep optional previews such as `inspect pipeline` separate so a prediction about a later phase cannot block the current one.

### Pass data explicitly between phases {#phase-data}

A later phase must be able to start in a fresh process with the same inputs. Put the content and decisions it needs in the phase result. For example, a `post-parse` hook can write resolved labels into the AST. A Renderer can then use those labels without sharing a plugin instance with the hook.

Keep cross-phase values JSON-compatible. Use Pandoc nodes and attributes for document structure, metadata for document fields and scoped parameters for local options. Rebuild indexes and bind callback names in the receiving workspace. Plugin instance fields, module globals, callback closures and Python object identities are unreliable across phases. Renderer rules can use `ctx.local` and `ctx.state` for work within a single RENDER run.

Test [restoring a parsed document](../reference/python-api#restore-parse) with unchanged plugins, resources and tools. Compare content, formatting, sections and links. File creation times may differ.

### Give fast feedback {#fast-feedback}

Run [`typeast parse`](../reference/cli#parse) after editing a chapter to catch broken composition links, invalid parameters and parser errors. It finishes `post-parse` and parameter checks without generating a DOCX. Keep those steps inexpensive. Renderer matches, native Word objects and pagination each need a later stage. A successful parse covers only the work completed so far.

### The engine tracks execution. Plugins track their data. {#diagnostic-sources}

The engine knows which rule ran, which node it matched and where a deferred callback was registered. It adds that context to diagnostics automatically. Plugins decide how long to keep values and how to combine them. When a plugin collects citations from several chapters, it can keep each key with its source path and [report the chapter that contains the error](../extending/lifecycle-and-hooks#rule-origin). The engine cannot infer that relationship from a shared list.

### Design for people and agents together (Agent Native)

Authors and AI agents should reproduce the same build from the same manuscript and configuration, trace every change to its source, and discuss the outcome—with the author deciding what to keep.

Authors record conventions in `AGENTS.md`. Agents can run `typeast parse manuscript/main.md --json` for structured diagnostics. Authors review edits in Git or [directly in Word with `git-review`](/builtins/git-review). See [Working with AI Agents](./working-with-agents).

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

From the workspace root, choose the command that reaches the result you need.

```sh
typeast parse manuscript/main.md      # Assemble the AST and validate parameters
typeast render manuscript/main.md     # Write an intermediate DOCX to an unused path
typeast publish manuscript/main.md    # Publish the DOCX and .build.json report
```

## Next steps

- Follow the [Quick Start](./getting-started) to build your first Word document in two minutes.
- Explore the [Journal Article Example](./article-example) to see editable equations, citations, and CSV tables in action.
- Learn [Workspace & Configuration](./workspace-and-config), [Writing & Composition](./writing-and-composition), and [Styling & Page Layout](./styling-and-layout).
- Collaborating with coding agents? Read [Working with AI Agents](./working-with-agents).
- Ready to write extensions? Start with [Rendering Pipeline & Architecture](/extending/architecture) or [Build a Plugin](/extending/plugin-tutorial).
