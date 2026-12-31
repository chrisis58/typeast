# What is Typeast?

**Typeast** turns Markdown manuscripts into editable Word documents (`.docx`). Publishing also produces a [build report](../reference/build-report) (`.build.json`).

## Why Typeast?

When a team revises a long document, headings, references and page layouts need to stay consistent. Authors can manage those details in plain text while reviewers work in Word.

| Pain point in manual Word editing | How Typeast solves it |
| --- | --- |
| Formatting drifts across chapters | Write plain Markdown; centralize fonts, spacing, tables, headers, and page numbers in shared YAML presets. |
| Reordering sections changes references | Compose chapters with `.compose`. Enable [`numbered-references`](/builtins/numbered-references) for figure, table and equation links. Pandoc formats citations during DOCX conversion. |
| Binary `.docx` files fight Git and AI tools | Track clean Markdown diffs in Git, let AI agents validate via `--json`, and review assembled changes inside Word with `git-review`. |
| Institutional templates are hard to automate | Extend any stage in Python—parse CSVs, style AST blocks, customize Word sections, or automate TOC updates and PDF export. |

Typeast shines for **theses and dissertations**, **technical specifications**, **research papers**, and **collaborative long-form reports** where the final deliverable must be an editable `.docx`.

## Vision and design principles {#design-principles}

### Keep the focus on the content

A Markdown heading like `## Methods` conveys the text and its level. Reusable rules and [shared styles](./styling-and-layout) control how it appears in Word. A change to the spacing in one style reaches every chapter.

### Authors are responsible for their content

Authors decide what to publish and remain responsible for accuracy and final review. Typeast preserves author material and surfaces technical issues clearly—for example, keeping raw bytes and [warning on unreadable pictures](../reference/docx-options#picture-warnings), while stopping on missing sources or broken package relationships.

### Reuse familiar conventions and keep the core small

Domain-specific rules live in plugins built on Pandoc's AST and standard [YAML presets](./workspace-and-config#package-presets). New core concepts are added only when recurring needs cannot be expressed cleanly through existing interfaces.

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

Every build follows one path—`INIT → LOAD → PARSE → RENDER → PUBLISH`—and stops at the requested command boundary (`parse`, `render`, or `publish`). Shared phases run once with identical validation and fail fast; optional previews such as `inspect pipeline` stay separate so speculative checks never block a build.

For plugin development, see [Choosing a plugin extension point](/builtins/extension-points).

### Let the workspace select the input {#workspace-inputs}

The workspace prepares the build environment and selects the files to render. The rendering engine works with the resulting document and resources, independently of how they were obtained. A build and its nested renders share the host workspace's [input providers](../extending/metadata-and-cli#input-providers). Each render has its own document, settings and execution state.

### Pass data explicitly between phases {#phase-data}

A fresh process must be able to continue from the phase result with the same plugins and referenced resources available. Store cross-phase data in JSON-compatible AST nodes, metadata, or scoped parameters—never in plugin instance fields, globals, or closures (use `ctx.local` / `ctx.state` only within one `RENDER` run). Verify with [restoring a parsed document](../reference/python-api#restore-parse).

### Version each JSON format independently {#schema-versioning}

[CLI JSON responses, build reports and full PARSE snapshots](../reference/build-report) each have their own `schema_version`. Advance only the affected format. Never reuse or reset a number, even at the first stable release.

- **Increment the version by one** when adding a required field, removing or renaming a field, changing its type, or changing its meaning in a way that affects interpretation or rendering.
- **Keep the version** when reordering JSON object keys or fixing a serializer without changing the contract. Adding an optional field also leaves the version unchanged if existing data retains its meaning and supported readers accept the new field.

For example, a snapshot with no plugin dependencies still requires `typeast.dependencies`. An empty list is valid. Omitting the field prevents restoration.

| Release stage | Compatibility policy |
| --- | --- |
| Alpha | Allow breaking changes without keeping legacy readers. Report unsupported versions clearly and explain how to regenerate affected data. |
| Beta | Gradually freeze the formats. Prefer backward-compatible changes and test against data from previous releases. |
| Stable | Publish and honor the compatibility guarantees for each format. Document the impact and migration steps for breaking changes. |

### Rebuild full snapshots from source {#snapshot-lifecycle}

A [full PARSE snapshot](../reference/python-api#restore-parse) is an intermediate build artifact that lets another process resume at RENDER. Typeast may retire support for older snapshot formats. To regenerate a snapshot later, keep the Markdown, configuration, plugins and original resources under version control. Record the input revision, build options, tool versions and any edits made to the AST.

### Plugins manage temporary resources {#temporary-resources}

The plugin that creates a temporary file keeps it available through the last read and cleans it up afterward. If rendering may resume in a new process, keep a relative reference or the inputs needed to recreate the file in `post-parse`. A plugin can generate a picture in `pre-render` and keep it until the Writer has embedded it.

A [parsed snapshot](../reference/python-api#restore-parse) records references and fingerprints. Typeast does not cache temporary files, extend their lifetime or redirect expired references. If a fingerprinted file is missing on resume, Typeast warns with `resource_missing`. The Writer may still fail if the plugin cannot supply a required file.

### Give fast feedback {#fast-feedback}

Run [`typeast parse`](../reference/cli#parse) after editing a chapter to catch broken `.compose` links, invalid parameters, and parser errors before generating a DOCX. Keep `PARSE` hooks inexpensive.

### The engine tracks execution. Plugins track their data. {#diagnostic-sources}

The engine automatically attaches the active rule, matched node, and deferred-callback registration to diagnostics. Plugins own how values are collected across files and can retain each item's source path to [report the exact chapter](../extending/lifecycle-and-hooks#rule-origin).

### Design for people and agents together (Agent Native)

Authors record conventions in `AGENTS.md`, agents check edits with `typeast parse manuscript/main.md --json`, and authors review changes in Git or [directly in Word with `git-review`](/builtins/git-review). See [Working with AI Agents](./working-with-agents).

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

From the workspace root, choose one command. The example schedules `word-update` during publication, which needs Windows desktop Word and `typeast[word]`. To publish without this step, add `--skip-hook word-update`.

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
