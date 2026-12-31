# Vision and design principles {#design-principles}

Use these principles when proposing a change to Typeast or reviewing a pull request. Start with a manuscript that shows the need. Decide what authors should be able to write, which component owns the behavior and how you will verify it. The [contribution guide](https://github.com/chrisis58/typeast/blob/main/CONTRIBUTING.md#design-review) turns these decisions into review questions.

## Writing and collaboration

### Keep the focus on content {#content-first}

Preserve the readability of Markdown. When the publisher changes heading spacing, authors should be able to keep `## Methods` in each chapter. Put the change in a [shared style](../guide/styling-and-layout) or a reusable rendering rule.

### Leave content decisions to the author {#author-responsibility}

Authors decide what to publish and are responsible for accuracy and final review. Preserve their material and report technical problems with enough context to investigate. If an embedded picture cannot be decoded, [warn and keep its bytes](../reference/docx-options#picture-warnings). If the source cannot be read or the DOCX package has broken relationships, stop the build.

### Design for people and agents together (Agent Native) {#agent-native}

An agent should be able to discover workspace conventions in `AGENTS.md`, run a focused check and explain a failure. The author should be able to inspect the change in Git or [review it in Word](/builtins/git-review) and decide whether to accept it. Test this [collaboration workflow](../guide/working-with-agents) when changing diagnostics or starter files.

## Core and plugin responsibilities

### Reuse familiar conventions {#reuse-conventions}

Prefer Pandoc nodes and attributes, [YAML presets](../guide/workspace-and-config#package-presets) and existing [extension points](/extending/extension-points). Keep institution and journal policies in plugins. Before adding a core abstraction, show a recurring need and explain where the current interfaces fall short.

### Keep the public API independent of the implementation {#public-api}

1. **Group public imports by role.** Export the common contracts, `renderer`, `hook` and `toolkit` from `typeast`. Keep specialized helpers in [`typeast.builtins` and `typeast.workspace`](../reference/python-api#public-imports).
2. **Keep the core independent.** `typeast.engine` handles pipeline execution, selector dispatch, section planning and the DOCX Writer. It must not import the root API, built-ins or workspace. A custom parser must run on an empty `RenderPipeline` without loading the defaults.
3. **Let the caller select defaults.** `RenderEngine` assembles the standard extensions. The core executes the supplied pipeline and respects the caller’s choice of parser and rules. Built-ins register through the same public interface as other extensions.
4. **Recommend one import path per name.** Keep imports stable when implementation files move. Use the same path in examples, offline help and workspace templates.

### Let plugins define their policies {#plugin-autonomy}

The plugin that consumes a setting owns its meaning. A layout plugin can fall back to a default, warn or fail for invalid caption spacing. A citation plugin can make the same choice for a missing reference. Keep these decisions close to the rule that uses the value.

## Build guarantees

### Accept unfamiliar markup {#open-markup}

A manuscript may carry classes and attributes for several tools. Preserve `.editor-note` on the Pandoc node even if no rule matches it. A later plugin can use it. Reserved configuration fields and AST structure still have defined contracts.

### Enforce execution contracts {#execution-contracts}

The engine owns rule order, node mapping and DOCX integrity. Stop if a callback raises an exception, a Transform returns an invalid tree or two exclusive [sections](/builtins/section) overlap. A callback may already have modified the document. Continuing could publish a partial edit.

### Use one build lifecycle {#single-build-lifecycle}

`parse`, `render` and `publish` follow [one pipeline](../extending/architecture#five-stage-pipeline). Each invocation runs the shared stages once, with the same checks, and stops at the requested stage or the first failure. Keep `inspect pipeline` independent so a speculative conflict in a preview cannot block a build.

### Let the workspace select the input {#workspace-inputs}

The workspace selects and prepares the input. The rendering engine consumes the resulting document and resources without knowing which storage or version control system supplied them. Nested renders reuse the host workspace’s [input providers](../extending/metadata-and-cli#input-providers). Each render owns its document, configuration and execution state.

### Give fast feedback {#fast-feedback}

After a chapter edit, [`typeast parse`](../reference/cli#parse) should catch broken composition links, invalid parameters and parse errors without creating a DOCX. Reuse the normal build checks and keep PARSE hooks inexpensive.

### Distinguish execution context from data provenance {#diagnostic-sources}

The engine adds the active rule, matched node and deferred-callback registration site to a diagnostic. A plugin collecting values across files keeps the source of each value so it can [identify the chapter to edit](../extending/lifecycle-and-hooks#rule-origin). The file that registered the callback and the file containing the error may differ.

## Data and resource lifetimes

### Pass data explicitly between phases {#phase-data}

With the same plugins and resources, a fresh process must be able to resume rendering from the PARSE result. Store data needed by RENDER in JSON-compatible AST nodes, metadata or scoped parameters. Plugin instance fields, globals and closures cannot carry this contract across processes. `ctx.local` and `ctx.state` last only for one RENDER run. Compare a direct render with one from a [restored snapshot](../reference/python-api#restore-parse).

### Plugins manage their temporary resources {#temporary-resources}

A plugin keeps files it creates available through the last read and cleans them up afterward. If a picture may need to be recreated in another process, keep its relative reference or generation inputs in `post-parse`. Generate it in `pre-render` and keep it until the Writer embeds it.

A snapshot records [references and fingerprints](../extending/lifecycle-and-hooks#snapshot-dependencies). Typeast does not cache temporary files, extend their lifetime or redirect stale references. A missing fingerprinted file produces a `resource_missing` warning on resume. The Writer may still fail if a required file remains unavailable.

## Versioning and compatibility

### Version each JSON format independently {#schema-versioning}

[CLI JSON responses, build reports and full PARSE snapshots](../reference/build-report) each have their own `schema_version`. Advance only the affected format. Never reuse or reset a number, even at the first stable release.

- **Increment by one** for a new required field, a removed or renamed field, a type change or a change in meaning that affects interpretation or rendering.
- **Keep the version** when reordering object keys or fixing serialization without changing the contract. An optional field qualifies only if existing data retains its meaning and supported readers accept the new field.

For example, a snapshot without plugin dependencies still requires `typeast.dependencies`. An empty list is valid. Omitting the field prevents restoration.

| Release stage | Compatibility policy |
| --- | --- |
| Alpha | Allow breaking changes without retaining legacy readers. Report unsupported versions clearly and explain how to regenerate affected data. |
| Beta | Gradually freeze the formats. Prefer backward-compatible changes and test with data from released versions. |
| Stable | Publish and honor the compatibility guarantees for each format. For breaking changes, document the impact and migration steps. |

### Keep full snapshots reproducible {#snapshot-lifecycle}

A [full PARSE snapshot](../reference/python-api#restore-parse) is a regenerable intermediate build artifact that lets another process resume at RENDER. Support for older formats may end. Preserve the Markdown, configuration, plugins and original resources in version control. Record the input revision, build options, tool versions and any edits made to the AST so the snapshot can be rebuilt.
