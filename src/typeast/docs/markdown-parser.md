# Markdown parser

**English** · [简体中文](markdown-parser.zh-CN.md)

The built-in `markdown` parser reads an entry and its linked templates into one Pandoc abstract syntax tree (AST). You can omit `parser: markdown`. Selecting another [renderer](markdown.md) changes how the blocks are presented while keeping the same input syntax.

## Which layer handles a construct?

| In the manuscript | What happens |
| --- | --- |
| Headings, links, math, citations, tables, Divs and Spans | Pandoc reads native nodes and attributes. |
| `[Method](method.md){.compose}` | The Typeast parser discovers a dependency and inserts the child at the link's position. |
| HTML `<img>`, `<figure>` and `<table>` | Typeast normalizes supported elements into native Pandoc nodes before AST hooks. |
| `renderer="markdown"` or `layout="page-layout"` | The engine binds the Div to the named extension. The parser retains its attributes. |
| `[](#energy)` | The parser produces a link with an empty label. The optional [numbered-references](numbered-references.md) hook fills it. |
| A local SVG | The parser preserves the resource reference. [svg-rasterize](svg-rasterize.md) can convert it before rendering. |

The reader format is `markdown+fenced_divs`. The bundled reader enables `header_attributes`, `link_attributes`, `bracketed_spans`, `native_divs`, `native_spans`, `implicit_figures`, `pipe_tables`, `table_captions`, `table_attributes`, `tex_math_dollars`, `footnotes` and `citations`, among others. See [Pandoc’s Markdown](https://pandoc.org/MANUAL.html#pandocs-markdown) for the base syntax.

## Inspect the tree

Save any single-file example below as `main.md`. Run this in the same directory to see exactly what a standalone parser returns.

```python
import json
from typeast import RenderEngine

tree = RenderEngine().expand("main.md")
print(json.dumps(tree["blocks"], ensure_ascii=False, indent=2))
```

The document has `pandoc-api-version`, `meta` and `blocks`. Each tagged node has a type `t` and, when needed, a payload `c`. The JSON examples below show one complete block. The tree diagrams omit unrelated fields.

For a workspace, run the following from the project root to load its defaults and plugins.

```python
from pathlib import Path
from typeast.workspace import WorkspaceEngine

source = Path("manuscript/main.md").resolve()
tree = WorkspaceEngine(Path.cwd(), source).expand(source)
```

| Operation | Where it stops |
| --- | --- |
| `engine.expand(source)` | After source preprocessing, parsing, composition and binding discovery. IDs and resource paths are resolved. AST hooks have yet to run. |
| `expanded_markdown(source, directory)` | Serializes that stage as ordinary Markdown bytes, with resources relative to `directory`. Rebuilding the file uses the current configuration. |
| `typeast check manuscript/main.md` | Also runs the entry’s `post-parse` queue and validates bindings. It writes no DOCX. |
| `engine.render(source)` | Continues through `pre-render`, renderer callbacks and deferred edits. Returns the rendered Pandoc tree. |

Use `typeast inspect pipeline manuscript/main.md --json` to see template paths, selected extensions and queues. Use `expand()` for the actual blocks.

## Front matter and document fields

Typeast reads the opening YAML front matter before passing the body to Pandoc. Put build settings, extension selections, profiles and `include` there. In the following example, the Pandoc title block starts on the first line of the body, immediately after the closing `---`.

```markdown
---
title: Field notes
---
% Draft
% A. Writer

Observations.
```

The title stays `Field notes`. Pandoc supplies the missing author `A. Writer`. A blank line before `% Draft` turns those lines into ordinary prose. Parser metadata fills missing fields in the resolved template, including gaps in nested mappings. Existing values from defaults, front matter, the selected profile or explicit overrides win. A child’s metadata stays local to that instance.

Use `include` to load configuration. For example, `include: typeast::presets/review.yml` adds a profile. A path such as `package::presets/book.yml::params.renderer` selects one subtree. Use `.compose` to insert manuscript content.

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

Pandoc's `implicit_figures` gives a standalone, captioned image a `Figure`. The figure owns the ID and the image retains the dimensions and alt text. With `![](assets/setup.png){#setup}` the paragraph contains an `Image` with its own ID. Renderers decide how to display captions.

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
├── Div #main       renderer="markdown"
│   ├── CodeBlock .yaml .typeast-params
│   ├── Para → Link #energy
│   └── Div #energy → Para → Math
└── Div #appendix   renderer="markdown"
    ├── CodeBlock .yaml .typeast-params
    ├── Para → Link #appendix--energy
    └── Div #appendix--energy → Para → Math
```

| Instance | Local link after `expand()` | Label after `render()` |
| --- | --- | --- |
| `main` | `#energy` | Equation 1 |
| `appendix` | `#appendix--energy` | Equation 2 |

The link labels are still empty at expansion. The parser rewrites local targets along with repeated IDs. It reserves existing IDs before generating new ones. A duplicate ID from different files is an error. The hook numbers the combined tree in document order. See [composition links](compose.md) for layouts, inherited values and custom manifests.

## Bindings and scope

```markdown
::: {#note .example renderer="markdown" level="high"}

Text.

:::
```

At expansion the Div has the ID `note`, class `example` and both string attributes. At dispatch the engine consumes `renderer`. The renderer can read `ctx.meta.param("level")`. The returned Div retains `note`, `example` and `level`. A class alone never selects a renderer.

- For typed parameters, start a bound Div with a `{.yaml .typeast-params}` code block. The engine consumes this block before the callback. Ordinary code examples stay in the body.
- A composed leaf uses the same mechanism to carry local parameters and `typeast.context.source`. The selected profile can override matching child defaults. Use `provide` and `ctx.meta.inject()` for values shared by descendants. See [renderer bindings](markdown.md).
- Use a [layout Div](layout.md) such as `::: {layout="page-layout"}` to group document-level content. Composition links may appear directly in that flow.

## HTML and resource paths

A standalone HTML image becomes a paragraph with an `Image`. Here the width in the AST is `6cm`. The HTML preview can still use `320` pixels.

```markdown
<img id="profile" src="assets/profile.png" width="320" data-docx-width="6cm" alt="Profile">
```

`data-docx-width` and `data-docx-height` accept positive lengths in `cm`, `mm`, `in`, `pt` or `px`. Complete HTML figure and table blocks become `Figure` and `Table` nodes. Typeast preserves supported Markdown content such as math, citations and links in cells. Literal HTML in code blocks stays code.

Relative paths start from the file that declares them. In `parts/method.md`, `assets/plot.png` expands to `parts/assets/plot.png` relative to `main.md`. Local image targets become encoded absolute paths before renderer callbacks. The DOCX writer adjusts local attachment links for the output directory.

## Reuse Markdown in a plugin

Choose the entry point by how much of the document you have.

| Task | API |
| --- | --- |
| Read a Markdown string | `typeast.engine.parse_markdown(text, directory)` returns a Pandoc document. It processes supported HTML. A `.compose` link stays a `Link` because the fragment reader does not load templates. |
| Expand a complete manuscript | Use `engine.expand(source)` to load the entry, apply the selected parser and inspect the assembled blocks. |
| Parse one child in a custom parser | Call `child = ctx.load_template("parts/method.md")` and `ctx.parse(child)`. The child runs its selected parser. Its own build queues stay inactive. |
| Assemble a list of chapters | Return `assemble(ctx, children)` from your parser. Import `assemble` from `typeast.builtins`. It retains the children’s bindings, resources and layout. See [custom lists](compose.md#custom-lists). |
| Inspect or edit all assembled blocks | Register a `@post_parse` hook and use `ctx.ast["blocks"]`. This also works for input from other parsers. |

A custom `@parser` returns a complete Pandoc document with tagged metadata. Keep `build`, `parser`, `renderer` and other Typeast controls in template configuration. For the next stage, run `typeast inspect renderers markdown`.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A chapter stays a link | Use `[Title](chapter.md){.compose}`. The label helps readers of the source. Put the heading in the child. |
| A composition is rejected | Put the link alone in a paragraph at document level or inside a layout. Separate it with blank lines. Lists, quotes, table cells and renderer-bound Divs cannot host a composition. |
| An invalid path or attribute is reported | Use a relative `.md` path without a scheme, query or fragment. Put the optional instance ID inside the braces. Only `.compose` and an optional `#id` belong there. |
| An anchor is ambiguous | Give distinct objects unique IDs. Check both instance IDs and IDs inside the files. |
| A reference has no number | Inspect the target node with `expand()`. Check the entry's `post-parse` queue and the target shape in [numbered references](numbered-references.md). |
