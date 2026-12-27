# Compose Markdown files

**English** · [简体中文](compose.zh-CN.md)

The default [Markdown parser](markdown-parser.md) replaces each `.compose` link with the referenced template at that position. You can mix prose, headings and chapters in one file. The link label helps readers of the source. Write the actual heading in the child.

```markdown
# Annual report

[Introduction](chapters/intro.md){.compose #opening}

The next chapter presents the results.

[Results](chapters/results.md){.compose}
```

- Give each link its own paragraph. Leave blank lines between links and surrounding text. Inline links, list items, quotes and table cells cannot host a composition.
- Use a relative `.md` path from the containing file, without a URL scheme, query or fragment. An optional `#id` inside the braces names the instance. Keep IDs unique.
- An ordinary `[Introduction](chapters/intro.md)` link stays clickable. A list of ordinary links stays a list. Code examples never load templates.
- To migrate a chapter list, remove the parser declaration and list markers, add `{.compose}` after each link and separate paragraphs with blank lines.

Children can compose other files. Cycles are reported with the path chain. Each child keeps its renderer and parameters. Only the entry's effective `build` queues run after defaults and profile overrides. A child uses its own queues when built independently.

Pandoc title blocks and document metadata in a child stay local to that instance. A chapter's title can reach its renderer through `ctx.meta.get("title")` without replacing the book title. A `#part` ID on a composition remains a link target when the child groups several files under a layout.

Use a `::: {layout="page-layout"}` Div to group paragraphs and composition links. Expansion retains nested [layout bindings](layout.md).

With `provide: {theme: {ink: blue}}` on an assembly, descendants can call `ctx.meta.inject("theme.ink", default="black")`. Profiles can override `provide`. Expansion stores intermediate providers from outer to inner in each branch's generated `typeast.context.providers`. Handwritten templates use `provide`. Replacing a mapping with `null` clears inherited fields even if a deeper scope creates another mapping. Repeated leaves have independent scopes. Exported Markdown and nested compositions retain these scopes. Local parameters belong to their declaring template.

Each expanded leaf becomes a renderer-bound Div. Its leading `{.yaml .typeast-params}` block carries local parameters and `typeast.context.source`. Children can override local values for the selected profile. See [Local profiles and source paths](markdown.md#local-profiles-and-source-paths).

## Sections

Nested assemblies expand in place. Typeast assigns sections along the expanded renderer tree. A renderer with `section=True` shares one section with its descendants. Each uncovered leaf gets a continuous section. Repeated templates have independent data. See [Renderer sections and page breaks](layout.md#renderer-sections-and-page-breaks).

## Dependency graph and Markdown export

`pre-parse` transforms the entry before the parser discovers links. Each `.compose` occurrence creates a directed edge in document order. A reference back to an active file reports the full cycle. A reference to a completed file reuses the source and its outgoing links, with a fresh binding for each occurrence.

Pandoc reads all Markdown instances together. Links and notes can use definitions from other files in the same read. Other parsers produce independent subtrees. Typeast inserts each subtree at its original slot and runs the entry's `post-parse` queue once on the complete AST.

`expanded_markdown()` exports the assembled Markdown before AST hooks. It retains pending queues and local bindings. The file is an ordinary input and uses the current defaults, profile and explicit overrides when built.

`typeast inspect pipeline entry.md` lists loaded templates and ordered parts. The build report's `parsers` array records parser invocations. `report.sources` counts leaf instances, including repeated references.

## Custom lists

```python
from typeast import parser, template_alias
from typeast.builtins import assemble

@parser("chapters", summary="Assemble two chapters in a fixed order.")
def chapters(ctx):
    return assemble(ctx, ["intro.md", "results.md"])

book = template_alias("book", parser="chapters")
```

Call `engine.register(chapters, book)` inside the plugin's `install(engine)`. Select `parser: chapters` or `renderer: book`. `assemble(ctx, children)` takes relative paths or generated `Template` objects and returns Pandoc JSON. For a single subtree you can call `child = ctx.load_template("intro.md")` and `ctx.parse(child)`. Use `assemble` to retain child renderers, parameters, source paths and layouts.
