# Composable Markdown parser

**English** · [简体中文](composable-markdown.zh-CN.md)

The built-in `composable-markdown` parser reads the entry and its linked templates into a single Pandoc abstract syntax tree (AST). It is the default for both single files and composed documents. To select it explicitly, set `parser: composable-markdown`. Rules can use the resulting structure to format the document. The [running title rule](running-title.md) is one example.

## Which layer handles a construct?

| In the manuscript | What happens |
| --- | --- |
| Headings, links, math, citations, tables, Divs and Spans | Pandoc reads native nodes and attributes. |
| `[Method](method.md){.compose}` | The Typeast parser discovers a dependency and inserts the child at the link's position. |
| HTML `<img>`, `<figure>` and `<table>` | The built-in parser converts supported elements to native Pandoc nodes before AST hooks, for both single and composed files. |
| `::: {.example level="high"}` | Pandoc preserves the class and attribute on a Div. A plugin can match `Div.example[level=high]`. |
| `[](#energy)` | The parser produces a link with an empty label. The optional [numbered-references](numbered-references.md) hook fills it. |
| A local SVG | The parser preserves the resource reference. [svg-rasterize](svg-rasterize.md) can convert it before rendering. |

The reader format is `markdown+fenced_divs`. The bundled reader enables `header_attributes`, `link_attributes`, `bracketed_spans`, `native_divs`, `native_spans`, `implicit_figures`, `pipe_tables`, `table_captions`, `table_attributes`, `tex_math_dollars`, `footnotes` and `citations`, among others. See [Pandoc’s Markdown](https://pandoc.org/MANUAL.html#pandocs-markdown) for the base syntax.

## Follow a figure from Markdown to Word

For a paragraph and an SVG inside `Div.keep-together`, the parser keeps `[](#flow)` as a link and preserves the SVG path. With [`numbered-references`](numbered-references.md) in `post-parse`, the snapshot contains the link label. [`svg-rasterize`](svg-rasterize.md) prepares PNG data in `pre-render`. [`write::keep-together`](keep-together.md) sets pagination on the Word paragraphs.

See [Choosing a plugin extension point](extension-points.md) for the full list of responsibilities.

## Inspect the tree

Save any single-file example below as `main.md`. Run this in the same directory to see exactly what a standalone parser returns.

```python
import json
from typeast import RenderEngine

tree = RenderEngine().parse("main.md")
print(json.dumps(tree["blocks"], ensure_ascii=False, indent=2))
```

The document has `pandoc-api-version`, `meta` and `blocks`. Each tagged node has a type `t` and, when needed, a payload `c`. The JSON examples below show one complete block. The tree diagrams omit unrelated fields.

For a workspace, run the following from the project root to load its defaults and plugins.

```python
from pathlib import Path
from typeast.workspace import WorkspaceEngine

source = Path("manuscript/main.md").resolve()
tree = WorkspaceEngine(Path.cwd(), source).parse(source)
```

| Operation | Where it stops |
| --- | --- |
| `engine.parse(source)` | Returns the parsed and assembled Pandoc tree with resolved IDs and resource paths, before AST hooks or rules. |
| `typeast parse manuscript/main.md` | Runs `pre-parse`, the parser and `post-parse`, validates the AST and source parameters, then stops before `pre-render`. By default it writes no file. |
| `typeast.workspace.parse(source)` | Returns the in-memory AST at the same point, with Python metadata, source paths and local scopes. |
| `engine.render(source)` | Runs through `pre-render`, Transform rules and deferred edits. Returns the final Pandoc tree without invoking Write or Layout. |
| `typeast render manuscript/main.md` | Continues through DOCX writing and `post-render`. Writes an intermediate DOCX to an unused path. |
| `typeast publish manuscript/main.md` | Continues through `post-publish`. Publishes the DOCX and build report. |

Each command runs the earlier phases once. `typeast parse` skips rule planning and DOCX writing. To inspect the assembled tree after hooks, choose an unused `.json` path.

```sh
typeast parse manuscript/main.md -o output/main.ast.json --json
pandoc -f json -t plain output/main.ast.json
```

The shell example requires a `pandoc` command on `PATH`. Typeast itself can use the bundled executable without adding it to `PATH`.

`-o` writes standard Pandoc JSON. `--json` sends diagnostics, the entry path, the effective profile and, on export, the output path to stdout. Resource paths are still relative to the entry directory. The file includes document metadata, IDs and classes. Typeast control fields and in-memory scope data stay out of the file.

To find the source of each image, keep the tree in Python. The workspace call below also runs `post-parse`, so it includes edits such as filled reference labels.

```python
from typeast import read_source
from typeast.workspace import parse

source = "manuscript/main.md"
tree = parse(source)
for image in read_source(source, tree).select("Image"):
    print(image.path, image.node["c"][2][0])
```

To render again without repeating composition or `post-parse`, pass the `ParsedDocument` straight to `render_bytes(tree)`. Across processes, keep both JSON members.

```python
import json
from typeast.workspace import ParsedDocument, parse, render_bytes

doc = parse("manuscript/main.md")
payload = doc.to_json()
pandoc_tree = json.loads(payload)["pandoc"]

restored = ParsedDocument.from_json(payload, config="pyproject.toml")
data = render_bytes(restored)
```

`pandoc` matches the CLI export. `typeast` preserves sources, scopes and typed options. Snapshot schema 5 (`typeast.schema_version`) stores the plan frozen at LOAD in `typeast.plan`. Plain `json.dumps(doc)` drops this information.

Before the input closes, `parse()` records SHA-256 digests and byte counts for local images, `docx.reference-doc`, `bibliography`, `csl` and `citation-abbreviations` without copying files. After edits to the in-memory AST, `doc.to_json()` retains existing fingerprints, drops unused ones and captures new targets. A later save retries unavailable files. Parse again to accept changed content at the same path.

In `pre-parse`, a Parser or `post-parse`, plugins can declare extra local files with `ctx.resources.add("values.csv")`. Relative paths use the current template’s directory or the entry directory in `post-parse`. Paths in `typeast.dependencies` survive removal of AST references. Declarations perform no I/O. Ordinary builds and CLI exports skip fingerprinting.

In `post-parse` and `pre-render`, `ctx.view` is a `SourceView` of the current AST that reuses its resolved scopes. `ctx.select()` returns raw nodes. Matches from `ctx.view.select()` also expose `hit.path`, `hit.meta`, `hit.meta_for("hook", name)` and `hit.closest(selector)`. Query before editing the tree. The next callback gets an updated view. Only PARSE callbacks can declare resources.

```python
from typeast import PostParseContext, hook


@hook.post_parse("chapter-data")
def chapter_data(ctx: PostParseContext) -> None:
    for hit in ctx.view.select("Div.chapter"):
        filename = hit.meta.get("data_file")
        if filename is not None:
            ctx.resources.add(filename, relative_to=hit.path, field="data_file")
```

For a chapter with `classes: [chapter]` and `data_file: values.csv`, `relative_to` names the declaring file. The resource path starts in its directory. An invalid path such as a remote URL raises `invalid_resource` with the stage, extension, chapter path, `data_file` and a hint. The default field is `resources`. If `relative_to` is invalid, the diagnostic points to the callback’s source file.

On restore, relative paths in `typeast.resources` follow the new workspace. Absolute paths and local absolute `file:` URIs keep pointing to the original files. In `typeast.absolute_resources` the stable ID is the SHA-256 of the normalized absolute path. The `sha256` in the value fingerprints the contents. An unavailable file has a `null` value. JSON object key order has no effect on matching.

Before `pre-render` the check covers current references and plugin declarations. It warns with `resource_changed`, `resource_missing` or `resource_unreadable` and lets rendering continue. The Writer may still require the file. CLI `parse -o` writes only the standard AST.

The DOCX Writer runs Pandoc in a private temporary directory. On local snapshot restore, relative images, reference documents and citation files still resolve from the entry’s location in the new workspace. With the required resources in place, rendering can proceed even when the manuscript directory is absent. A missing explicit reference document raises `invalid_resource` for `docx.reference-doc`.

Formulas retain their Pandoc `Math` nodes, inline or display type and TeX. Use `pandoc -f json -t plain+tex_math_dollars` to keep TeX in text output. For DOCX failures, check `pandoc_event` and the source path on `pandoc_conversion_failed`. Both `render` and `publish` print the primary error followed by all diagnostics in `error.related`, even with `--quiet`.

Edit the title or body freely. Set the profile, hook queues and output settings when parsing. Editing `doc["meta"]["build"]` afterwards triggers `frozen_entry_config` when saving or rendering. Use `copy.deepcopy(block)` to repeat a block. Sharing a content node between positions triggers `ambiguous_node` on both paths.

Restore with a trusted host configuration and keep assets, tools and plugins available. `render` and `render_bytes` bind hooks by name, starting at `pre-render`. Pass only `progress` and, for file output, `output` when resuming. `publish` always starts with a source path. Pass data between phases through JSON-compatible AST fields, metadata or scoped parameters. Keep instance state local to the run.

Use `typeast inspect pipeline manuscript/main.md --explain "Div.example" --json` to preview matches after `post-parse`. The JSON lists completed steps in `coverage.executed` and the remaining plan in `coverage.planned`. A tie for one rule key (`rule_conflict`) or overlapping Layout writes (`layout_conflict`) can disappear when the tree changes. Preview reports these in `warnings`. With only warnings the command succeeds.

Add `--final` to run `pre-render`, Transform and deferred callbacks. Plugins can have side effects. On success, compare `explain_post_parse` with the final Write and Layout candidates in `explain`. Neither mode writes a DOCX or runs native callbacks. On failure, read every item in `diagnostics`. Typeast groups independent errors and stops before running a step that needs invalid input.

## Front matter and document fields

`ParameterLoader().load(path)` reads the opening YAML and applies configuration without parsing the body or starting Pandoc. The returned `LoadedSource.declared` contains only fields written in the file. Its `params` hold the effective values after includes, defaults, profile selection and overrides. During a build the selected parser receives the remaining text as `ctx.template.body`.

- Open with `---` on the first nonblank line. Close with `---` or `...`. Put each delimiter on its own unindented line.
- The first line of data after blanks and comments should start a YAML mapping, such as `title: Field notes` or `{title: Field notes}`. Consecutive delimiters give an empty header. Once a header is recognized, malformed YAML and duplicate keys are errors.
- Share parameters with `include`. For a rejected YAML alias, check the one-based line and column in the source file. Inside a `typeast-params` fence the message counts lines from the start of the block content.
- If the closing delimiter is missing or the block starts with ordinary text, the parser receives the whole source. A time like `12:30` or a URL alone does not declare a key.

Here the Markdown parser produces two `HorizontalRule` blocks with a `Para` between them.

```markdown
---

Meet at 12:30 on Friday.

---
```

In the next example, the Pandoc title block starts on the first line of the body, immediately after the closing `---`.

```markdown
---
title: Field notes
---
% Draft
% A. Writer

Observations.
```

The title stays `Field notes`. Pandoc supplies the missing author `A. Writer`. A blank line before `% Draft` turns those lines into ordinary prose. Parser metadata fills missing fields in the resolved template, including gaps in nested mappings. Existing values from defaults, front matter, the selected profile or explicit overrides win. A child’s metadata stays local to that instance.

Use `include` to load configuration. For example, `include: typeast::presets/review.yml` adds a profile. A path such as `package::presets/book.yml::params.transform` selects one subtree. Use `.compose` to insert manuscript content.

## Markdown to AST

### Attributes, headings and inline text

A Pandoc attribute triple is `[identifier, classes, keyValuePairs]`. The braces can supply an ID, classes and string attributes together.

```markdown
# Setup {#intro .step level="basic"}
```

```json
{
  "t": "Header",
  "c": [1, ["intro", ["step"], [["level", "basic"]]], [{"t": "Str", "c": "Setup"}]]
}
```

A `Header` stores attributes after its level. A `Div` wraps blocks and a `Span` wraps inlines. Both store attributes first. In `[sensor]{#probe .term}` the Span owns the ID. In `[see sensor](#probe)` the Link points to it. An ID alone does not request numbering.

### Figures and images

```markdown
![Setup](assets/setup.png){#setup width=10cm}
```

```text
Figure #setup
├── Caption → Plain "Setup"
└── Plain → Image
    ├── alt "Setup"
    ├── width "10cm"
    └── src "assets/setup.png"
```

Pandoc's `implicit_figures` gives a standalone, captioned image a `Figure`. The figure owns the ID and the image retains the dimensions and alt text. With `![](assets/setup.png){#setup}` the paragraph contains an `Image` with its own ID. Transform rules decide how to display captions.

### Tables

```markdown
| Run | Time |
| --- | ---: |
| A   |    8 |

: Times {#runs}
```

```text
Table #runs
├── Caption → Plain "Times"
├── ColSpecs → AlignDefault, AlignRight
├── TableHead → Run, Time
└── TableBody → A, 8
```

The table owns `runs`. Use `: {#runs}` to set the ID without a caption. For merged cells, write an HTML table with `id="runs"` and use `rowspan` or `colspan`.

### Display equations

Prefer an HTML Div in editors such as VS Code. The built-in Markdown preview hides the tags. Leave a blank line between each tag and the formula.

```markdown
<div id="energy">

$$
E = mc^2
$$

</div>
```

This Pandoc fenced Div gives the same block. Choose one form per equation.

```markdown
::: {#energy}

$$
E = mc^2
$$

:::
```

```json
{
  "t": "Div",
  "c": [
    ["energy", [], []],
    [{"t": "Para", "c": [{"t": "Math", "c": [{"t": "DisplayMath"}, "\nE = mc^2\n"]}]}]
  ]
}
```

`Math` has a mode and a TeX string. The surrounding Div carries the ID. A single display expression can include a multi-line `aligned` or `cases` environment. With [numbered-references](numbered-references.md) enabled, a plain named Div containing only this expression is enough. Neither an ID prefix nor `.equation` is required. Inline `$x$` produces `InlineMath`.

## Compose files and reuse IDs

Save the following two files together. Only the entry schedules hooks.

**`main.md`**

```markdown
---
build:
  post-parse: [numbered-references]
---

[Main](parts/method.md){.compose #main}

[Appendix](parts/method.md){.compose #appendix}
```

**`parts/method.md`**

```markdown
See [](#energy).

<div id="energy">

$$
E = mc^2
$$

</div>
```

The parser builds a directed graph in source order. Each link creates an insertion point. A second visit to a completed source creates an independent instance. A link to a source on the active path reports a cycle. Pandoc reads the Markdown instances together, so footnote and link definitions can cross file boundaries. A child with a custom parser contributes its own subtree.

```text
blocks
├── Div #main
│   ├── Para → Link #energy
│   └── Div #energy → Para → Math
└── Div #appendix
    ├── Para → Link #appendix--energy
    └── Div #appendix--energy → Para → Math
```

| Instance | Local link after `engine.parse()` | Label after `engine.render()` |
| --- | --- | --- |
| `main` | `#energy` | Equation 1 |
| `appendix` | `#appendix--energy` | Equation 2 |

The labels remain empty after `engine.parse()`. With the hook queued, `typeast.workspace.parse()` and CLI `parse -o` already include the labels. The parser rewrites local targets along with repeated IDs. It reserves existing IDs before generating new ones. A duplicate ID from different files is an error. The hook numbers the combined tree in document order. See [composition links](compose.md) for layouts, inherited values and custom manifests.

## Classes and scope

```markdown
::: {#note .example level="high"}

Text.

:::
```

The node keeps its ID, class and string attribute. A rule such as `@renderer.transform("Div.example")` can read `ctx.meta.param("level")`. An unmatched Div keeps its contents and attributes.

- To apply classes to a file, write `classes: [chapter]` in its front matter. Both an entry and a composed chapter expose a `Div.chapter`.
- Start an authored Div with a `{.yaml .typeast-params}` code block for typed parameters. Only the first block is consumed. The next code sample remains visible.
- Each inserted source carries its own path and options in memory. Source paths and option dictionaries stay outside Pandoc’s block JSON. Use `provide` and `ctx.meta.inject()` for shared values.
- Use `::: page-layout` to group sections under a [page layout](layout.md). Composition links work inside other semantic Divs too.

Static checks with `typeast.read_source(source)` and builds use the same parameter loader. Both visit a Div before its children and resolve a nested `typeast.context.source` relative to the enclosing source. A duplicate parameter in a nested Div reports `invalid_params` at that source. The next sibling uses its own enclosing source. A `.compose` link still resolves relative to the Markdown file containing it.

### Check resource origins before a build

Save this example as `main.md`. The first link belongs to `parts/intro.md`. After the Div, the next link belongs to `main.md` again.

```markdown
---
title: Notes
profiles: {proof: {title: Review}}
---

::: {.example label="draft"}
~~~typeast-params
typeast: {context: {source: parts/intro.md}}
~~~

[Data](data.csv)

:::

[Overview](overview.md)
```

```python
from typeast import ParameterLoader, read_source

source = ParameterLoader().load("main.md", profile="proof")
print(source.declared["title"], source.params["title"])

view = read_source(source)
for hit in view.select("Image, Link"):
    owner = hit.closest("Div.example")
    label = owner.meta.get("label") if owner else None
    print(hit.path.name, hit.node["c"][2][0], label)
```

The first line is `Notes Review`. The links print `intro.md data.csv draft` and `main.md overview.md None` in order. The target strings stay as written. `view.parameters` returns the entry and local declarations. Repeating a query on `view` reuses the same tree and scopes. Use `hit.meta.inject(...)` for inherited values or `hit.meta_for("transform", "note").param("level")` to inspect a rule's options without running it.

`SourceMatch.closest(selector)` tests the current node, then walks up to the nearest match. The first link finds `Div.example` with that Div’s `path` and `meta`. The second link is outside it, so the result is `None`. The lookup reuses the ancestor chain without parsing again.

## HTML and resource paths

A standalone HTML image becomes a paragraph with an `Image`. Here the width in the AST is `6cm`. The HTML preview can still use `320` pixels.

```markdown
<img id="profile" src="assets/profile.png" width="320" data-docx-width="6cm" alt="Profile">
```

`data-docx-width` and `data-docx-height` accept positive lengths in `cm`, `mm`, `in`, `pt` or `px`. Complete HTML figure and table blocks become `Figure` and `Table` nodes. Typeast preserves supported Markdown content such as math, citations and links in cells. Literal HTML in code blocks stays code.

During one Markdown read, ordinary `<table>` and `<figure>` blocks share one Pandoc JSON → HTML → JSON round trip, even across chapters parsed together with `.compose`. Blocks with headings, `<base>` or HTML footnotes are converted separately to keep their effects local. If Pandoc warns or the parser cannot match each block and its inline content to the original input, it retries one block at a time to locate the source of the error.

Relative paths and relative file URIs such as `file:logo.png` start from the file that declares them. In `parts/method.md`, `assets/plot.png` expands to `parts/assets/plot.png` relative to `main.md`. Local image targets become encoded absolute paths before Transform rules. The DOCX writer adjusts local attachment links for the output directory.

For example, `assets/plot%231.png?v=2#detail` refers to the local file `assets/plot#1.png`. The fingerprint check and DOCX Writer strip the query and fragment before decoding the filename. The standard Pandoc AST retains the full target. Remote URLs stay intact.

For `docx.reference-doc`, `bibliography`, `csl` and `citation-abbreviations`, plain paths are literal. Both `data%20set.bib` and `file:data%2520set.bib` select the file named `data%20set.bib`. Use `file:data%20set.bib` for `data set.bib` with a space. The snapshot and the DOCX writer use the same file.

For `bibliography`, `csl` and `citation-abbreviations`, the DOCX Writer keeps the original relative path or relative `file:` URI in Word custom properties (`docProps/custom.xml`). For example, `../refs/paper.bib` stays relative. If you supply an absolute local path or an absolute local `file:` URI, Pandoc still reads the file and the Writer omits that property. `parse -o` and full snapshots keep the input metadata.

## Reuse Markdown in a plugin

Choose the entry point by how much of the document you have.

| Task | API |
| --- | --- |
| Use only the composable parser | `from typeast import RenderPipeline` and `from typeast.builtins import composable_markdown` let you create `RenderPipeline(composable_markdown)` without registering the default rules. |
| Visit the payloads in an AST | Use `from typeast import nodes` to iterate over `nodes(tree, "Header")`. For complete nodes, import `select` from `typeast` and call `select(tree, "Header")`. |
| Read a Markdown string | `typeast.builtins.parse_markdown(text, directory)` returns a Pandoc document and processes supported HTML. Relative targets stay relative even if the resource directory is absent. A `.compose` link stays a `Link` because the fragment reader does not load templates. |
| Call Pandoc from a plugin | Use `from typeast import pandoc` and call `pandoc(args, source_dir, data)`. The process runs in `source_dir`. Input and output are bytes. Warnings fail the command by default. Pass `fail_on_warnings=False` to allow them. |
| Find the scope of each node | `typeast.read_source(source, tree).select("Image, Link")` returns matches with `node`, `path` and `meta`. Omit `tree` to read the Markdown body once. Supply it to skip Pandoc. |
| Load entry parameters only | Create `loader = ParameterLoader(defaults="defaults.yml")`, then call `source = loader.load(path)`. Omit `defaults` to check a file on its own. Read the selected profile and explicit parser from `source.profile` and `source.parser`. |
| Load child parameters | `loader.load_child(child_path, profile=source.profile)` applies the entry’s selected profile locally. It omits entry defaults and child build queues. |
| Validate resolved parameters | `engine.validate_parameters(source)` takes a `LoadedSource` without rereading the file, running the parser or starting Pandoc. It runs registered parameter checks. For one declaration from `view.parameters`, call `engine.validate_parameters(path, params)`. |
| Read all local declarations | `typeast.read_source(source).parameters` returns the entry and local Div declarations as `(path, fields)` pairs in order. Pass a `LoadedSource` to reuse its parameters. Use `read_source(source, tree)` to skip body parsing too. A static read preserves parameter blocks and composition links and runs no build callbacks. |
| Parse a complete manuscript | Use `engine.parse(path)` to load the entry, apply the selected parser and inspect the assembled blocks. |
| Parse one child in a custom parser | Call `child = ctx.load_template("parts/method.md")` and `ctx.parse(child)`. The child runs its selected parser. Its own build queues stay inactive. |
| Assemble a list of chapters | Return `assemble(ctx, children)` from your parser. Import `assemble` from `typeast.builtins`. It retains the children’s scopes, resources and layout. See [custom lists](compose.md#custom-lists). |
| Inspect or edit all assembled blocks | Register a `@hook.post_parse` hook and use `ctx.ast["blocks"]`. This also works for input from other parsers. |

### Use `toolkit` in a plugin

Import the stateless helpers with `from typeast import toolkit`. When validating an option, pass its field name as the second argument so errors identify the setting.

| Task | Example |
| --- | --- |
| Check a switch or label | `toolkit.bool(value, "note.enabled")` accepts only booleans. `toolkit.text(value, "note.label", nonempty=True)` accepts nonblank strings and numbers. |
| Check the shape of an option | `toolkit.mapping(options, "note", keys={"label", "tags"})` checks a dictionary and its allowed keys. `toolkit.list(tags, "note.tags")` checks the list. Validate its items separately. |
| Merge metadata | `toolkit.merge_metadata(defaults, overrides)` merges dictionaries recursively and replaces lists as a whole. |
| Read a template or plugin asset | In a Parser or `pre-parse`, use `toolkit.resource_path(ctx.template.path, "plot.png")`. For plugin assets, pass `__file__` as the first argument. |
| Handle assets in the whole AST | In `post-parse` and `pre-render`, use `ctx.resource_base / "figures/plot.png"` for the entry directory. Keep targets relative in `post-parse` so they can move with the workspace. |
| Add a local image in a Renderer rule | Resolve `path = toolkit.resource_path(ctx.path, "plot.png")` from the matched node’s source. Encode the absolute path with `toolkit.image_target(path)` for the `Image` node. |

Plugins create and clean up their own temporary resources. Recreate files in `pre-render` when needed and keep them until the Writer has read them. Typeast does not retain temporary files or redirect expired paths.

Use `toolkit.plain` to read a heading without changing its inline formatting in the AST. Encode values with `toolkit.to_meta` when writing Pandoc metadata and decode them with `toolkit.from_meta`. This example prints `Field notes`.

```python
from pathlib import Path

from typeast import toolkit
from typeast.builtins import parse_markdown

tree = parse_markdown("# Field *notes*", Path.cwd())
title = toolkit.plain(tree["blocks"][0])
tree["meta"]["title"] = toolkit.to_meta(title)
print(toolkit.from_meta(tree["meta"]["title"]))
```

A custom parser with existing Pandoc blocks can `return ctx.document(blocks=blocks)`. Use `ctx.document()` for an empty document. Both ordinary child templates and joint reads supply the Pandoc API version for later `ctx.document()` calls during the same parse.

A custom `@parser` returns a complete Pandoc document with tagged metadata. Keep `build`, `parser`, `classes` and other control fields on the template. Use `typeast inspect renderer --builtins` to see which rules can consume the result. For table headers, run `typeast inspect renderer write::table-header`. You can omit the prefix for a unique name. If several types share the name, `ambiguous_rule` lists the full identifiers.

## Troubleshooting

When reporting a Pandoc error, Typeast reads each line as UTF-8 and falls back to the system encoding for undecodable lines. UTF-8 takes precedence if both encodings are valid. This also applies to joint reads and DOCX conversion. The input and output of `pandoc()` remain bytes.

| Symptom | What to check |
| --- | --- |
| Parameter loading fails | Check the file or package YAML in `path`. For a missing target, look at the referring `include` or `include[i]`. Profile errors identify fields such as `profiles.<name>.build.<key>`. |
| `invalid_parser_result` on `pandoc-api-version` | Check the parser and file in the diagnostic. A composed child must match the first two API version numbers of the joint read. Use `ctx.document()` for native blocks and regenerate incompatible inputs. |
| A chapter stays a link | Use `[Title](chapter.md){.compose}`. The label helps readers of the source. Put the heading in the child. |
| A composition is rejected | Put the link alone in a paragraph at document level or inside a Div. Leave blank lines around the link. Lists, quotes and table cells cannot host a composition. |
| An invalid path or attribute is reported | Use a relative `.md` path without a scheme, query or fragment. Put the optional instance ID inside the braces. Only `.compose` and an optional `#id` belong there. |
| An anchor is ambiguous | Give distinct objects unique IDs. Check both instance IDs and IDs inside the files. |
| A reference has no number | Inspect the target node with `engine.parse()`. Check the entry’s `post-parse` queue and the target shape in [numbered references](numbered-references.md). |
