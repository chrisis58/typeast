# Typeast rendering engine

**English** · [简体中文](README.zh-CN.md)

Typeast uses Python 3.10+ and Pandoc to parse Markdown, expand templates, process citations and write DOCX. Word styles and sections require `python-docx>=1.1` in the same environment.

The [core pipeline](engine/pipeline.py), `RenderPipeline`, registers only the supplied extensions. Provide both a parser and a renderer, for example the `markdown` parser from `typeast.builtins` and your own renderer. [`RenderEngine`](engine/__init__.py) includes built-in rendering extensions for standalone use. Use [`typeast.workspace`](workspace/__init__.py) for `workspace.yml`, workspace plugins and publication. Browse the [built-ins](builtins/) by category.

Import extension decorators from `typeast`. See the [quick start](../../README.md#quick-start) for installation.

Save the following mixed-language example as `source.md` to see how Chinese and English spacing differs.

```markdown
---
build:
  post-parse: [blank-compact]
---

# 排版 示例

使用 Demo Model 处理数据。Let $x$ be positive.
```

Run these commands in the same directory.

```powershell
python -m typeast.engine source.md -o example.docx
python -m typeast.engine source.md -o example-expanded.md
```

Choose unused output paths. The spacing hook removes ordinary spaces between Chinese characters in the title and next to Chinese characters in the body. It preserves spaces between English words and around the formula in the English sentence. The source remains unchanged. Export the expanded file directly or include it in another `composable-markdown` list.

## Rendering pipeline

The diagram follows `typeast publish`. With the same workspace settings, `check` stops after parsing and `render` stops after rendering. See the [CLI reference](../../CLI.md).

```mermaid
flowchart TD
    Source["workspace.yml, entry Markdown, CLI options"] --> Init["INIT initialize and register"]
    Init --> Load["LOAD merge settings and resolve aliases"]
    Load --> PreParse["pre-parse transform the entry template"]
    PreParse --> Parse["PARSE create the Pandoc AST"]
    Parse --> PostParse["post-parse transform the Pandoc AST"]
    PostParse --> PreRender["pre-render prepare the AST and resources"]
    PreRender --> Render["RENDER dispatch renderers and write DOCX with Pandoc"]
    Render --> PostRender["post-render process intermediate DOCX"]
    PostRender --> PrePublish["pre-publish process DOCX or run Word"]
    PrePublish --> Publish["PUBLISH write DOCX and report"]
    Publish --> PostPublish["post-publish act on the published output"]
```

| Stage | Processing | Boundary |
| --- | --- | --- |
| INIT | Read the workspace, locate the entry and check Pandoc. Register built-ins, then let plugins call `install(engine)` to register parsers, renderers, aliases, styles and hooks | Validate references after registration |
| LOAD | Merge includes, front matter, workspace defaults and profile. Resolve aliases, output settings and queues | `parser: composable-markdown` selects the composition parser and `markdown` renderer |
| PARSE | Pass the entry `Template` through `pre-parse`, parse the last result and process the complete Pandoc AST in `post-parse` | `check` finishes after workspace AST preparation |
| RENDER | Run `pre-render` for resources such as SVG. Create a `RendererContext` for each call. Render children before parents, then run deferred callbacks. CONTENT tracks boundaries. Pandoc runs Citeproc, embeds resources and packages DOCX. WRITE applies styles and creates physical sections. LAYOUT runs layout extensions before `post-render` | `render` writes the intermediate DOCX |
| PUBLISH | Pass the DOCX through `pre-publish` for Git comparison or Word processing. Write the document and report, then pass actual paths to `post-publish` | Intermediate bytes stay in memory unless `--keep-intermediate` is set |

The engine manages INIT and LOAD. The six [hook queues](#register-lifecycle-hooks) let extensions participate. PARSE selects [one parser](#register-parsers-and-template-aliases) per template and composition parsers can dispatch child parsers. Part order determines `render(ctx)` calls. Effective queues determine hook order.

The [built-in registry](builtins/__init__.py) uses `engine.register(...)`. `RenderEngine` loads `RENDER_EXTENSIONS`, including both Markdown parsers, the `markdown` renderer, `page-layout`, `blank-compact` and `svg-rasterize`. `WorkspaceEngine` adds `WORKSPACE_EXTENSIONS` with `git-review`, `word-update`, `close-output`, `export-pdf` and `open-output`. Templates, aliases and queues select which registered extensions run.

Markdown reference definitions can cross files. If `a/use.md` contains `![Figure][fig]` and `b/defs.md` defines `[fig]: plot.png`, the image comes from `b/plot.png`.

The first instance of a repeated template keeps explicit anchors such as `#intro`. Later instances prefix conflicting anchors with the part ID, e.g. `#part-chapter-2--intro`, and update internal links. Other templates linking to `#intro` still reach the first instance. Duplicate global IDs across distinct templates produce an error listing both sources.

## Expanded Markdown

Generated and hand-written Markdown share the [Div binding syntax](docs/markdown.md). This part behaves like a child template bound to `markdown`. The Div ID and source path are optional.

````markdown
::: {renderer="markdown"}

```{.yaml .typeast-params}
typeast:
  context:
    source: chapters/intro.md
docx:
  page-numbering: {format: decimal, start: 1}
```

Body text

:::
````

Only `renderer` triggers block dispatch. Classes, IDs and YAML examples alone have no effect. The report records bindings and logical section ownership as a tree. Children run before parents and the entry runs last. `composable-markdown` expands to the same explicit Divs and supports repeated references and nested lists.

`ctx.blocks` holds the body after removal of the leading parameter block. `ctx.params` combines ordinary attributes, YAML and the selected local profile. Each renderer, including the entry, sees its own parameters. Template, include and parameter strings are plain text, so `"**example**"` retains the asterisks. Booleans, numbers, lists, mappings and `null` use Python native values. Quote identifiers to preserve their spelling.

### Shared values and scope

Declare `provide` in workspace defaults, entries, child templates or a binding's YAML block. Selecting `draft` here makes gray the default for descendants while keeping the size at 11.

```yaml
parser: composable-markdown
provide:
  theme: {ink: black, size: 11}
profiles:
  draft:
    provide:
      theme: {ink: gray}
```

A renderer must pass a keyword `default` on every lookup. It may explicitly pass `None`.

```python
from typeast import renderer

@renderer("note")
def note(ctx):
    ink = ctx.inject("theme.ink", default="black")
    ctx.report["ink"] = ink
    return ctx.blocks
```

- Workspace defaults and entry settings merge in normal order. The entry selects the profile. Matching child and Div profiles may override their own `provide`.
- Declarations cover the current instance and descendants. Mappings merge recursively. Lists, scalars and `null` replace earlier values. Parent and sibling scopes remain intact. Each repeated instance is evaluated separately.
- Use dotted paths through mappings with nonempty string keys containing no dots. Only a missing path returns the default. `false`, `0`, empty strings, empty lists and `null` are valid. Returned mappings are read-only and lists become tuples.
- The engine passes scope down before rendering from the leaves up. Renderers cannot write shared configuration at runtime. AST hooks can edit declarations beforehand. Expanded Markdown retains `provide`, which is removed before final Pandoc output.

Move shared fields previously read from `part.document_meta` into `provide` and use `ctx.inject`. Read local fields from `ctx.params`, resolved styles from `ctx.styles[key]` and display names from `ctx.styles.display_name(key)`, which also accepts a `StyleSpec`. Use `ctx.state` for mutable cross-part references.

Register validators with `engine.register_parameter_check(callback)`. The signature `callback(name, params, path, *, renderers)` receives the renderer name, current parameters, source path and renderer names used by the entry. The set includes nested bindings during entry validation and is empty when checking one binding or an intermediate template removed by expansion. Raise `ValueError` for conflicts. Change shared values or structure in parsing hooks.

### Expansion and replay

Expanded Markdown stores effective parameters. `typeast.expanded` marks a processed document and records its profile. Omit the name on replay or specify the same one. Replay skips consumed source and AST queues and ignores `parser`, `renderer`, `provide`, `pre-parse`, `post-parse` and `pre-render` from defaults and their profiles. Explicit nonempty source or AST queues cause an error. Publication queues still follow entry settings. Regenerate from the original entry after changing source steps or profiles, or when migrating files with the removed `part-params` and `part-sources` tables.

## Resource references

Use `::` to separate a resource from a member. A plain YAML path imports the whole file.

| Location | Example | Meaning |
| --- | --- | --- |
| Template or YAML `include` | `identity.yml::profile.codes` | Select a subtree and retain its parent keys |
| Workspace `plugins[].factory` | `example.plugin::Plugin` | Import a plugin factory |
| Workspace `validator` | `example.word::verify` | Import a verification callback |
| Extension `docs` | `example::docs/note.md` | Load Markdown from a Python package |

Update single-colon workspace and extension references to double colons. Git review converts factories and validators from historical snapshots in memory. Python packaging entry points in `pyproject.toml` retain their standard syntax.

## YAML includes

Top-level `include` accepts one `.yaml` or `.yml` path or an ordered list in any template.

```yaml
---
include:
  - config/common.yml
  - config/print.yaml
parser: composable-markdown
build:
  pre-publish: [git-review, word-update]
docx:
  styles:
    Body Text:
      size-pt: 12
---
```

For a single file use `include: format.yml`. Files must contain YAML mappings. Empty files, UTF-8 BOMs and standard YAML document markers are accepted. Included files can have their own includes.

Append `::` and a dotted path to select fields. This imports all of `defaults.yml` and only `profile.codes` from `identity.yml`, leaving out its sibling `profile.name`.

```yaml
include:
  - defaults.yml
  - identity.yml::profile.codes
```

Typeast resolves nested includes before selecting subtrees and merging them in order. Selecting `profile.codes` gives `profile: {codes: ...}` with a mapping, list, scalar or `null`. Repeat the file to select other fields. Paths traverse mapping keys only. List indices and literal dots in keys are unsupported. Empty paths or components, absent fields and traversal through non-mappings fail. Selections apply only to the current import.

Paths are relative to the Markdown or YAML file declaring the include. Later files override earlier files, and the current file has final priority. Mappings merge recursively. Lists and scalars replace previous values, including `false` and empty lists. A YAML file may specify `renderer`, resolved after merging. The loader consumes `include` and stores merged settings in the standalone expansion.

Other resource paths keep their original base. For example, `docx.reference-doc` remains relative to the entry Markdown. Errors identify missing files, wrong suffixes, non-mappings, invalid include types and cycles. Use Markdown lists to include body templates.

## Build settings

The effective entry `build` sets hook queues, output paths and read-only status. `docx` controls layout. Div attributes and `typeast-params` cannot override build options. Typeast strips `build`, `profiles`, `docx` and `provide` from renderer `ctx.params`. Give extensions their own parameter names.

This entry schedules Git review before Word updates and chooses a filename.

```yaml
build:
  pre-publish: [git-review, word-update]
  output-filename: "My report"
```

### Build profiles

Define overrides under top-level `profiles`. Here the default runs Git review and Word updates. The draft skips both, writes to `output/preview/` and opens the result.

```yaml
build:
  post-parse: [blank-compact]
  pre-publish: [git-review, word-update]
profiles:
  draft:
    build:
      output-subdir: preview
      pre-publish: []
      post-publish: [open-output]
```

Run `typeast publish layout.md --profile draft`. Omit `--profile` for defaults. Every requested name must exist, including `draft`.

Typeast merges workspace defaults, includes and entry fields, applies the selected profile, then resolves the renderer and aliases. Mappings merge by key. Lists and scalars replace existing values. An empty list clears an inherited queue. Profiles can change `renderer`, `docx` or extension fields. Children and embedded renderers may apply [matching local overrides](docs/markdown.md#local-profiles-and-source-paths) or retain their own parameters when absent. Local overrides cannot select `renderer` or `include` or nest `profiles`. Only the entry controls the build.

To append missing steps, use `build.pre-publish-append`. For example, `profiles.interactive.build.pre-publish-append: [close-output]` closes previous output windows after the entry queue. Existing steps keep their position.

`build.output-subdir` is relative to `output-dir`. Defaults are `<output-dir>/intermediate/` for `render` and `<output-dir>/` for `publish`. Both retain the entry subdirectory relative to `source-root`. `build.output-filename` defaults to the entry name with a DOCX extension. Missing extensions receive `.docx`. A profile may override these settings, then `-o` overrides the complete path.

DOCX files receive a read-only filesystem flag by default before placement. Set `build.read-only: false` in the template, defaults or profile to allow edits. Reports record the flag and checksum. On Windows a prior read-only result verified by its report can be replaced. Busy targets get numbered filenames.

Profile names do not automatically become part of output paths. Set the directory and name explicitly.

```yaml
profiles:
  preview:
    build:
      output-subdir: preview
      output-filename: report.docx
```

For `layout.md` at the source root and `output-dir: output`, `typeast render layout.md --profile preview` writes `output/preview/report.docx`. Rendering requires a fresh path. Publishing can choose a numbered copy if busy.

Both commands run `build.post-render`. Only publication continues into `build.pre-publish`. `check` and `publish` validate publication queues. `render` and `render_bytes` skip publication hook resolution. Place `git-review` and steps using the builder's Word session in `pre-publish`. Consecutive ordinary Word actions share a session and save between steps. `word-update` and layout drivers update directories, fields and pagination until stable.

Import `render_bytes(source, *, config=None, profile=None, progress=None, historical=False)` from `typeast.workspace` to get post-render bytes in memory without publication, files or reports. `historical=True` permits fallback to historical defaults for missing profiles and skips output queue validation. Use these bytes for comparison only.

`git-review` resolves HEAD for a clean working tree while rendering from the tree. Matching target and baseline hashes skip comparison when no previous step could have changed the target. Otherwise it loads the snapshot at its queue position, calls `render_bytes(..., historical=True)` and compares structured XML against the current target. It returns a marked-up DOCX and writes statistics to `ctx.report`. The baseline skips publication. Place review first so both inputs reflect `post-render`.

`--no-diff` removes review for this run. Explicit comparison options require `git-review`. Snapshots can use prior merged queues or historical `build.preprocess` and `build.postprocess`. Removed settings in an automatic baseline produce migration guidance and `skipped: legacy-configuration` while publication continues. An explicitly selected incompatible baseline fails. Plugins can flag removed fields with `typeast.engine.metadata.LegacyConfigurationError`. Low-level `RenderEngine` and `render_docx` handle rendering only.

### Keep an intermediate DOCX

`render` writes post-render output to the configured path. `typeast publish layout.md --keep-intermediate` also saves that version before `pre-publish`.

The retained file goes under `<output-dir>/intermediate/` with the entry's relative directory and effective filename. `-o` controls the final destination only. Conflicts with existing files or the final destination receive numbered names. After successful publication, `intermediate_output` records the path. The intermediate file remains available if pre-publication fails.

### Template preflight

```text
typeast check layout.md
typeast check layout.md --profile draft
```

`check` resolves workspace settings, plugins, includes and profiles like a build and accepts `--config`. It checks entry, part and Div renderers, child readability, cycles and effective queues. Success returns 0 and failure returns 1.

Preflight loads configuration, runs `pre-parse`, parses templates and dynamic children, then runs `post-parse`. Rendering adds `pre-render` steps such as SVG rasterization. Preflight skips DOCX generation, Git comparison and Word.

Use `check --json` for errors and [`inspect pipeline`](../../CLI.md#extension-discovery-and-pipeline-inspection) for aliases, templates, queues and planned output. Each instance of a repeated `Template` passed to `typeast.builtins.assemble` has separate parameters. The entry AST queues run once regardless of repetitions.

### Close previous Word windows

The built-in `close-output` pre-publication step tries to close saved Windows Word documents for the planned `engine.publish_destination` and numbered copies. Windows with unsaved edits stay open. Busy destinations get numbered copies. Select it in `build.pre-publish` or append it with `build.pre-publish-append: [close-output]`.

### Post-publication actions

The entry or selected profile sets `build.post-publish`. Clear it with `[]`. [`export-pdf`](docs/export-pdf.md) uses desktop Word to write a matching PDF and `open-output` opens the published DOCX. See the [interactive profile](../../CLI.md#check-render-and-publish) for use with `close-output`.

Declare `requires_word=True` for discovery when a post-publication action needs Word. Actions manage their own sessions and keep the same callback signature.

Declare `@post_publish("name")` and call `engine.register(callback)` in `install(engine)`. `PostPublishContext` provides `workspace`, `profile` and absolute `docx` and `build_report` paths, including any numbered filenames. Return `PostPublishResult(message, outputs=())` to report a message and derived artifacts, or `None`.

Publication and cleanup share `.typeast/locks/outputs.lock`. A normalized absolute output path maps to a 31-bit offset for a nonblocking one-byte lock without extending the file. Collisions count as busy. The publisher holds the lock through the final report write. The OS releases it on process exit.

Use JSON-compatible `ctx.report` values, string paths and finite numbers. Typeast validates data before replacing the DOCX. If the initial report write fails, it tries to restore the old document or remove a newly created one under the lock. Cleanup skips active files and reports.

A failed action stops the queue with nonzero status. The DOCX and report remain available. `post_publish` records attempted actions and failures. Opening a file records an open request. The validator determines acceptance.

### Standalone verification

`typeast verify <DOCX>` requires `validator: module::callable` in the workspace. It passes the input and proposed paths for `*-word.docx`, `*-word-check.json` and `*-word.pdf`. The callback controls checks and artifacts.

## Configuration

### Style sets and automatic registration

Define each Word style with `StyleSpec` and group related styles in a named `StyleSet`. Renderers reference these objects directly. Registration collects dependencies automatically, and several renderers can share the same imported object.

```python
from typeast import StyleSet, StyleSpec, renderer

BODY = StyleSpec("Example Body", "paragraph", display_name="Sample body",
                 options={"size-pt": 12, "line-spacing-pt": 20})
BODY_STYLES = StyleSet("example.body", styles=(BODY,))

@renderer("example", styles=(BODY_STYLES,))
def render_example(ctx):
    return [BODY.wrap(ctx.blocks)]

def install(engine):
    engine.register(render_example)
```

- Each set has a unique name such as `example.body`. Use letters, digits, underscores and hyphens, with dots between segments. Pass a sequence of `StyleSet` objects to `styles`. Strings are invalid. Each set must contain at least one `StyleSpec`.
- Typeast resolves all styles before rendering the first part. It follows resolved aliases and the renderers and layouts retained after expansion. A parent renderer removed by composition contributes no dependencies. Once active, a style set applies across the document.
- `engine.register(BODY_STYLES)` activates the set globally, even in a batch with a renderer. Global scope wins. Repeated references to one object merge their scopes. Distinct objects conflicting on a set name or Word style key reject the whole batch. Import the original objects across modules.
- `engine.register_styles(BODY, renderers={"example"})`, `engine.register(styles=(BODY,))` and `scoped_styles` can register individual styles without a set ID. Manual associations via `engine.register_styles(BODY_STYLES, renderers={"example"})` appear in both catalogs.
- An explicit entry `docx.styles` override or header selection activates all sets containing the key, even if the renderer never runs. This supplies the complete defaults behind shared overrides.
- Precedence rises from Python defaults through workspace defaults, entry includes and entry declarations. YAML refers to `BODY.key` (`Example Body`) under `docx.styles`. Set IDs support discovery and reporting. The reference document or writer determines internal Word style IDs.

Run `typeast inspect styles` for counts and renderer associations, including `global`. Check Python defaults with `typeast inspect styles example.body --json` and dependencies with `typeast inspect renderers example`. After a build, read `engine.active_style_sets` or `style_sets` in the report.

Rename custom Word styles with `docx.styles.<key>.display-name`. Configuration and renderers keep using the key and Word retains the internal ID. Set `retain-name-alias: true` for lookups by the old name. Word may display aliases and localizes built-in names. A display-name-only entry renames an optional style only if it exists.

Set document typography and compatibility under `docx.typography` in the entry. This works for standalone files, assemblies and replay.

```yaml
docx:
  typography:
    punctuation-compression: true
    balance-fullwidth-halfwidth: true
    compatibility-mode: 15
```

`punctuation-compression` selects `compressPunctuation` or `doNotCompress`. `balance-fullwidth-halfwidth` switches `balanceSingleByteDoubleByteWidth` on or off. `compatibility-mode` accepts 11, 12, 14 or 15, including quoted numbers during DOCX writing. Typeast updates existing nodes after Pandoc generation, preserving unspecified settings and unrelated compatibility options.

### Renderer outputs

`@renderer("chapter", section=True)` creates a section for the renderer and descendants. Uncovered leaves start continuous sections. Unowned containers have `ctx.section is None`. `page_break` accepts `"before"`, `"after"`, `"all"` or `"none"`. Isolated sections default to breaks on both sides. Use `render-disable-section=true` when embedding a part without its section. Renderers return Pandoc blocks and write section data with `ctx.section.export(key, value)`. Layouts read a snapshot via `ctx.exports`. Share configuration with `provide` and `inject`. See [Read renderer output](docs/layout.md#read-renderer-output).

### Layout extensions

Bind a template with `layout: page-layout` in front matter to share local parameters with its renderer. In an assembly, wrap a child list in `::: {layout="page-layout"}` and declare `header` and `page-numbering` in the first `.yaml .typeast-params` block. Replace former `docx.layout-groups` tables and ordinary Div classes with explicit bindings. Use `LayoutTarget` for standard write targets alongside custom paths. See [Layout scopes](docs/layout.md).

The composition parser preserves containers, parameters and nesting so replay can reconstruct scopes. A separate empty 1 pt paragraph carries section properties to avoid stretching the last line of justified body text.

### Pages and document defaults

Use this configuration in the entry or an included YAML file.

```yaml
docx:
  page-size: A4
  margin-cm: 3
  header-distance-cm: 2.2
  footer-distance-cm: 2.2
  compress-images: false
  defaults:
    font-east-asian: SimSun
    font-latin: Times New Roman
    language: en-US
    language-east-asian: zh-CN
  grid:
    type: lines
    line-pitch-pt: 15.6
  styles:
    Normal:
      widow-control: false
      kerning-pt: 1
    Header:
      type: paragraph
      built-in: true
      snap-to-grid: false
      border-bottom-pt: 0.5
      border-bottom-space-pt: 1
```

- `page-size` accepts A4, A3 or Letter. `margin-cm` sets a positive uniform margin. `header-distance-cm` and `footer-distance-cm` measure distances from the top and bottom paper edges and may be zero. Header tabs use the available text width.
- When a paper size is set without `reference-doc`, Typeast applies dimensions and margins to a temporary copy of Pandoc's blank reference for image and table sizing. The build cleans up the copy. With an explicit reference, layout applies declared page properties later.
- `initial-header-style` gives the first default header an existing paragraph style and creates a blank header when needed. `header-style` selects a style for existing headers. `compress-images: false` asks Word to disable automatic image compression on save.
- `defaults` writes Western and East Asian fonts and languages to `w:docDefaults`. Unspecified values persist unless `reset: true` clears existing defaults first. Named styles can override them.
- `grid.type` accepts `default`, `lines` (the default), `linesAndChars` or `snapToChars`. Set a positive `line-pitch-pt` in points.
- `built-in: true` marks Word built-ins to prevent duplicate directory or header styles. `inherit: false` removes the parent. `kerning-pt` sets the minimum font size for kerning. Paragraphs support `snap-to-grid` and `widow-control`. Use `border-bottom-space-pt` with `border-bottom-pt` and an integer spacing from 0 to 31 points.

Configure `docx.styles` by Word name, e.g. `Normal`, `Body Text` or `Heading 1`, including Pandoc `custom-style` paragraph and character styles. To create a missing style, declare `type: paragraph` or `type: character` explicitly.

`docx.page-number-position: {relative-to: bottom-margin, offset-pt: 0}` anchors the top of the number box to the start of the bottom margin. Positive offsets move down and negative offsets move up. The native DrawingML anchor uses the page width and margins from page settings or the reference document. Word 2010+ supports the borderless box with no padding, an editable PAGE field and the Footer style. The setting applies across numbered sections and formats. Font metrics can leave space between the box and the visible glyphs.

The unlocked compound PAGE field specifies Arabic, ROMAN or roman. Typeast avoids forced `dirty=true`, document-wide field refresh and external link updates on open. The layout application computes actual page numbers. Initial caches cannot predict pagination. Update the table of contents manually in Word if needed.

| Style field | Meaning |
| --- | --- |
| `font` | Set both Western and East Asian fonts |
| `font-latin`, `font-east-asian` | Override the respective `font` in the same declaration |
| `size-pt`, `bold` | Font size in points and bold for paragraph or character styles |
| `alignment` | `left`, `center`, `right` or `justify` |
| `line-spacing` or `line-spacing-pt` | Choose a multiple or fixed points |
| `space-before-pt`, `space-after-pt` | Paragraph spacing in points, including zero |
| `space-before-lines`, `space-after-lines` | Spacing in lines. Choose one unit per side |
| `first-line-chars` | First-line indent in characters, zero to disable. Includes a point fallback when size is known |
| `left-indent-pt` or `left-indent-chars` | Choose points or characters for the left indent |
| `hanging-indent-pt` or `hanging-indent-chars` | Choose one unit. Mutually exclusive with first-line indent |
| `outline-level` | 1–9 or `body`. Custom headings can appear in the automatic table of contents |
| `numbering: false` | Disable inherited numbering to avoid stale IDs pointing to bullets after Pandoc rebuilds numbering |
| `page-break-before`, `keep-with-next`, `keep-together` | Boolean page break, keep with following paragraph and keep lines together |
| `border-bottom-pt` | Bottom border width, zero to remove |

Character styles accept text properties only. Word inheritance still applies. Use named styles so entries can configure them centrally.

`type: table` creates a native Word table style. Under `table`, configure `borders` for `top`, `bottom`, `left`, `right`, `insideH` and `insideV` in points, with zero for no line. Other fields include `header-border-bottom-pt`, `cell-padding-pt`, `body-row-min-height-cm` (positive, expandable and excluding repeated headers), `vertical-alignment` (top, center, bottom) and `alignment` (left, center, right).

Reference the style using Pandoc Table `custom-style`. Cell paragraphs can have their own styles. The header keeps the `firstRow` conditional style and places the actual rule below the last repeated header row. Multi-row headers get group rules of the same width where a cell splits into subcolumns. Rules skip vertical merge continuations. Set `table.allow-row-split: false` to keep rows on one page or omit it to inherit the reference behavior.

Raw OpenXML can use style names in `w:pStyle` or `w:rStyle`. After writing, Typeast resolves names that are not already valid IDs to the reference document's IDs. This lets native field results use entry styles.

`docx.reference-doc` selects a DOCX relative to the entry Markdown. Pandoc takes styles and page settings from it. Typeast applies entry styles, margins and layouts afterward. Renderers supply body content. Expansion recalculates the reference path.

Set `docx.page-numbering` on the entry or a child that changes numbering. Entry defaults yield to regional layouts, then explicit child fields. A part declaration starts a section. Following parts continue it until another declaration. Omit `start` for continuous numbering and `format` to retain the current format. Options are `upperRoman`, `lowerRoman` and `decimal`. The footer centers a Word PAGE field.

```yaml
docx:
  page-numbering:
    format: upperRoman
    start: 1
```

Use `docx.page-numbering` for document defaults. Root `page-numbering` is a local parameter for a bound layout such as `page-layout`. Includes, workspace defaults and expanded `typeast-params` use the same structure. Any Markdown file can become an entry. Children control their own numbering while other document-wide settings come from the entry.

## Custom rendering

Declare a content renderer with `@renderer("name")`. It receives one positional `RendererContext` argument, `ctx`, and returns a list of Pandoc blocks. Replace old `Part` imports with `RendererContext`. This example in `extensions/notes.py` wraps the body in a block quote.

```python
from typeast import RendererContext, renderer

@renderer("note")
def render_note(ctx: RendererContext):
    return [{"t": "BlockQuote", "c": ctx.blocks}]
```

Set `renderer: note` in front matter and run from the project root.

```powershell
python -m typeast.engine note.md --extension extensions/notes.py -o note.docx
python -m typeast.engine note.md --extension extensions/ -o expanded.md
```

Repeat `--extension` as needed. Directory loading visits public top-level `.py` files in filename order and skips names starting with `_` or `.`. A file may declare multiple parsers, renderers and hooks. Duplicate names fail. For renderers that once returned child templates, use `@parser` and return `typeast.builtins.assemble(ctx, children)`. A `template_alias` can select the parser and renderer together. Declare styles on the renderer or layout that uses them.

Renderers can be functions, bound plugin methods or no-argument classes implementing `render(ctx)`. Decorate `def render_note(self, ctx)` and register `self.render_note` to preserve instance state. The engine creates one instance per registered class. LOAD merges configuration and `pre-parse` prepares source text.

### Extension metadata and packaged help

`@parser`, `@renderer`, `@layout`, `template_alias` and all six hook decorators accept two optional descriptive fields. Section and page break settings, hook stages, execution flags and alias targets still control behavior.

| Field | Meaning |
| --- | --- |
| `summary` | One line. Defaults to the first docstring line. Renderer classes prefer the `render` method, then the class |
| `docs` | `importable_package::relative/path.md`. Without it, detail uses the full docstring |

This renderer and hook share one help file. Handlers in the same module may also use separate files.

```python
from typeast import pre_parse, renderer

@renderer("callout", summary="Format a note as a block quote.", docs="my_plugin::docs/callout.md")
def render_callout(ctx):
    return [{"t": "BlockQuote", "c": ctx.blocks}]

@pre_parse("trim-note", summary="Trim leading and trailing blank lines.", docs="my_plugin::docs/callout.md")
def trim_note(ctx):
    ctx.template.body = ctx.template.body.strip("\n")
    return ctx.template
```

Register with `engine.register(render_callout, trim_note)` in `install(engine)`. Put syntax, parameters, limits and runnable examples in `src/my_plugin/docs/callout.md`. For setuptools, add package data in `pyproject.toml`.

```toml
[tool.setuptools.package-data]
my_plugin = ["docs/*.md"]
```

Use the importable package name even when the distribution name differs. Use UTF-8 and forward slashes relative to the package root. Absolute paths, empty components, `.` and `..` are invalid. `importlib.resources` reads installed files without a source directory.

Keep English in `callout.md`. Add `callout.zh-CN.md` beside it for Simplified Chinese. Run `typeast inspect renderers callout --lang zh-CN` to request it. If the translation is absent, the declared file remains available.

```text
typeast inspect
typeast inspect renderers callout
typeast inspect hooks trim-note --json
```

Registration validates resource syntax. Builds and catalogs skip the Markdown body. Named queries read only the selected help and return `documentation_error` if the resource is missing or unreadable. Test the actual wheel in a separate environment with the plugin configured. Confirm `detail.documentation` contains the expected examples. See [Inspection](../../CLI.md#extension-discovery-and-pipeline-inspection).

### Register parsers and template aliases

`parser` converts source to a Pandoc AST. `renderer` processes blocks during rendering. Both default to `markdown`. An entry profile may select the parser. Child templates select it in top-level front matter and local profiles override parameters only. Divs bind after parsing and must name a real renderer.

```python
from typeast import parser, template_alias
from typeast.builtins import assemble

@parser("chapter-list", summary="Read one chapter path per line.")
def chapter_list(ctx):
    paths = [line.strip() for line in ctx.template.body.splitlines() if line.strip()]
    return assemble(ctx, paths)

chapters = template_alias("chapters", parser="chapter-list", renderer="markdown")
```

Call `engine.register(chapter_list, chapters)` during plugin installation. Use `parser: chapter-list` or `renderer: chapters`. An alias selects both the parser and renderer. A conflicting explicit parser fails. See [Composition](docs/compose.md).

`ParserContext` supplies `template`, entry `profile`, `log` and `report`. `ctx.load_template(source)` resolves a path relative to the current template or loads a dynamic `Template`. Pass `relative_to=other_path` for another base. `ctx.parse(child)` invokes the child parser and checks cycles. The entry alone controls queues. Return a Pandoc dictionary with an integer `pandoc-api-version` array and a `blocks` list. Each block needs a `t` tag. The pipeline fills `meta` from entry parameters. To parse ordinary Markdown, call `typeast.engine.parse_markdown(ctx.template.body, ctx.template.path.parent)`.

### Register lifecycle hooks

Import all six decorators and contexts from `typeast`. In `install(engine)`, register handlers, renderers and aliases together with `engine.register(*handlers)`. Register each hook name once. The entry or profile selects order. Preflight identifies the correct field for a misplaced step.

| Decorator | Queue | Input and result | Example |
| --- | --- | --- | --- |
| `@pre_parse(name)` | `build.pre-parse` | `PreParseContext` → updated `Template` | `trim-note` |
| `@post_parse(name)` | `build.post-parse` | `PostParseContext` → edit assembled blocks and parameters in place | `blank-compact` |
| `@pre_render(name)` | `build.pre-render` | `PreRenderContext` → prepare AST and resources before dispatch | `svg-rasterize` |
| `@post_render(name)` | `build.post-render` | `PostRenderContext` → read `ctx.data` and return intermediate DOCX bytes | DOCX formatting |
| `@pre_publish(name, requires_word=False, layout=False, read_only=False)` | `build.pre-publish` | `PrePublishContext` → process bytes or Word per the [postprocessor contract](#register-postprocessors) | `git-review`, `word-update`, `close-output` |
| `@post_publish(name, requires_word=False)` | `build.post-publish` | `PostPublishContext` → read actual paths and optionally return `PostPublishResult` | `export-pdf`, `open-output` |

Each hook takes one positional argument `ctx`. Queues run in array order and time repeated items separately. `RenderEngine.render(...)` produces a Pandoc AST dictionary and `render_docx(...)` returns DOCX bytes. Workspace commands handle `post-render` onward. `engine.load_extensions(...)` uses the same registration mechanism.

Parsers and aliases never insert steps into `build.pre-parse`. Pre-publication callbacks can read `ctx.entry_metadata`, a native Python snapshot of merged defaults, includes and profile settings. Treat it as read-only. Later AST edits are separate.

`PreParseContext` exposes only `template`, `log` and `report`. Return the current or a new `Template` for the next step and eventually the parser. Composition entries receive list source. Use `post-parse` for the assembled body.

```python
from dataclasses import replace
from typeast import pre_parse

@pre_parse("trim")
def trim(ctx):
    return replace(ctx.template, body=ctx.template.body.strip())
```

Migrate `ctx.reader` to `@parser` and use `typeast.builtins.assemble(ctx, children)` for custom composition. Replace `renderer_alias` with `template_alias` to select a parser directly.

Each `@post_parse` and `@pre_render` queue item runs once on the whole document. `ctx.ast["blocks"]` includes explicit bindings and parameter blocks. `ctx.ast["meta"]` uses native YAML values and can be replaced with a dictionary. Import `edit_bindings` from `typeast` and use `with edit_bindings(ctx) as bindings:` to iterate over top-level `(renderer, params, blocks)` tuples or the entry if none exist. Normal exit writes changes back. Edit nested bindings via the AST. Avoid editing the same field through both views in one step. `ctx.resource_base` is the entry directory. [`svg-rasterize`](docs/svg-rasterize.md) reuses conversions across parts during `pre-render`.

```python
from typeast import post_parse

@post_parse("count-blocks")
def count_blocks(ctx):
    count = len(ctx.ast["blocks"])
    ctx.log.info(f"Top-level blocks {count}")
    ctx.report["blocks"] = count
```

Parsers, renderers, layouts and hooks share `ctx.log` and `ctx.report`. The standard `logging.Logger` supports `ctx.log.info("Processed %d items", count)` and forwards through the progress callback without configuring the root logger. Each invocation has a separate JSON-compatible dictionary. The [build report](../../CLI.md#build-report) groups hook calls by stage in execution order. Inspect `engine.trace.parsers`, `engine.trace.hooks` and `engine.trace.renderers` in memory. For DOCX output, `engine.trace.layouts` [groups calls by binding](docs/layout.md#build-report), keeping each nonempty section report.

`engine.trace.renderers` mirrors the report tree. Parts follow document order and Div bindings appear in `children`. Children run first. Parent `elapsed_seconds` excludes child calls and deferred work. The engine tracks structure, timings and `exports`, defaulting to `{}`. `ctx.report` stores extension statistics. Avoid sensitive data in both.

After an exception, inspect the trace before the next render. Failed nodes keep `error` and partial reports. Unstarted ancestors are marked `failed` with zero time and empty reports.

Enable `blank-compact` in `build.post-parse` to remove ordinary spaces beside Chinese characters or Chinese punctuation in visible text and standard `keywords` entries across assembled parts. It preserves English word spacing, soft breaks, nonbreaking spaces, math, code, link targets, citations and structure.

For one source, `engine.source_parameters(template, tree)` takes a `Template` and a body parsed with `parse_markdown`. It returns `(source_path, parameters)` pairs for the entry and bindings in order and rebases resources in place to the entry directory without calling hooks or renderers.

`ctx.path` identifies the current source. `typeast.context.source` resolves relative to the immediate parent's directory or inherits the parent path when omitted. The entry uses its own file as the base. This field supplies a path without reading a file.

In expanded files, `part-style-defaults` marks generated default keys shared with inactive sets. Replay avoids treating those as explicit overrides. Retained renderers and layouts determine dependencies. [Layouts](docs/layout.md) manage scopes independently of `RendererContext`.

Use a plugin-specific key in `ctx.state` for temporary data shared across one render. State stays out of metadata and expires after rendering. `ctx.defer(callback)` runs a zero-argument function once all parts finish, for example to validate references or fill returned AST nodes. Exceptions abort export.

Distribute layout assets with the extension. Resolve defaults at module scope with `resource_path(__file__, "assets/logo.png")`. Resolve alternate layout assets against the extension directory even when selected in front matter. For author-supplied files use `resource_path(ctx.path, plain(value))`. Use the resulting absolute `Path` for file operations.

Pandoc `Image` nodes returned by extensions must have absolute local targets. Encode them with `image_target(path)`. Markdown image paths resolve during dispatch, so handlers can return, copy or wrap `ctx.blocks`. Errors identify the renderer and unresolved image.

Reuse an engine instance in Python.

```python
from pathlib import Path
from typeast import RenderEngine, render_docx

engine = RenderEngine()
engine.load_extensions("extensions")
output = Path("example.docx")
output.write_bytes(render_docx("note.md", engine=engine, output_dir=output.parent))
```

Workspace `render` and `publish` and standalone `python -m typeast.engine` rebase local attachment links to each output directory. `--keep-intermediate` adjusts links without rerunning extensions. Historical targets link to the corresponding workspace files, which must still exist. Pass `output_dir` to `render_docx` or it uses the entry directory. Images are embedded from their sources.

## HTML table input

HTML `<table>` elements become native Pandoc `Table` blocks before renderer dispatch. The reader handles `rowspan`, `colspan`, `thead`, percentage widths in `colgroup` such as `<col style="width: 40%" />` and ordinary unclosed `<col>` elements. Code examples stay intact. Renderers control captions and styles.

The reader parses Markdown first and uses Pandoc's HTML reader for table structure. It preserves citations, math, footnotes, links and images inside cells and resolves resources relative to each source. Standalone, assembled and expanded Markdown follow the same process.

## Register postprocessors

Use `@post_render` to process intermediate bytes and `@pre_publish` for byte or Word processing before publication. This example registers a handler for `build.post-render`.

```python
from typeast import PostRenderContext, post_render

@post_render("example")
def edit_docx(ctx: PostRenderContext):
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data

def install(engine):
    engine.register(edit_docx)
```

Both stages receive DOCX `bytes` in `ctx.data`. Byte handlers return processed `bytes`. `post-render` exposes only `ctx.data`, `ctx.log` and `ctx.report`. Use `pre-publish` for entry settings and Word access.

| Stage | Context fields |
| --- | --- |
| `pre-publish` | `ctx.entry` is the entry `Path`, `ctx.entry_metadata` a per-call dictionary copy and `ctx.profile` the selected name or `None` |
| `pre-publish` | `ctx.destination` is the planned output and `ctx.config_path` the workspace configuration. `ctx.writers` lists writers in order as a tuple, keeping duplicates and excluding `read_only=True` steps |
| Ordinary Word actions | `ctx.document` is the open Word COM document. Other pre-publication steps receive `None` |
| `post-publish` | `ctx.docx` and `ctx.build_report` are actual paths, which may differ from the plan if busy |

A byte handler such as `close-output` can declare `@pre_publish(name, read_only=True)`. Returning different bytes fails publication. Word steps cannot use this flag. `build.read-only` controls the file attribute separately.

An ordinary `@pre_publish(name, requires_word=True)` step receives saved bytes and the open document. Return replacement bytes or edit in place and return `None`. The builder saves before continuing.

For repeated pagination checks, declare `requires_word=True, layout=True`. This factory reads `ctx.data` and returns a callback accepting `(saved_bytes, document)` or `None`. The callback can return new bytes to reopen a private document, `AppliedWordLayout(data)` for an in-place edit or `None` for no change. The next step waits for field refresh, saving and verification after reopening. With no directory and no pagination callback, Word need not open.
