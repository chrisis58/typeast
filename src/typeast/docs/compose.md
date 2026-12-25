# Assemble files with composable-markdown

**English** · [简体中文](compose.zh-CN.md)

Set `parser: composable-markdown` in the entry's front matter to assemble templates in link order. The default `markdown` renderer receives the assembled content. You can select another renderer.

```markdown
---
parser: composable-markdown
---

- [Introduction](intro.md)
- [Results](results.md)
```

Each list item must contain one relative link to a Markdown template. Paths resolve from the containing template's directory. Link labels describe the list. Write headings in the child files. Each child retains its renderer and parameters. Only the entry's effective `build` queues run after defaults and profile overrides. A child uses its own queues when built independently. Assemblies may nest but must not form cycles.

Wrap a list in a separate `::: {layout="page-layout"}` Div for nested scopes and local options. Expansion retains [layout bindings](layout.md).

With `provide: {theme: {ink: blue}}` on an assembly, descendants can call `ctx.inject("theme.ink", default="black")`. Profiles can override `provide`. Expansion stores intermediate providers from outer to inner in each branch's generated `typeast.context.providers`. Handwritten templates use `provide`. Replacing a mapping with `null` clears inherited fields even if a deeper scope creates another mapping. Repeated leaves have independent scopes. Replay and embedding retain these scopes. Local parameters belong to their declaring template.

Each expanded leaf becomes a renderer-bound Div. Its leading `{.yaml .typeast-params}` block carries local parameters and `typeast.context.source`. Children can override local values for the selected profile. See [Local profiles and source paths](markdown.md#local-profiles-and-source-paths).

## Sections

Nested assemblies expand in place. Typeast assigns sections along the expanded renderer tree. A renderer with `section=True` shares one section with its descendants. Each uncovered leaf gets a continuous section. Repeated templates have independent data. See [Renderer sections and page breaks](layout.md#renderer-sections-and-page-breaks).

## Parsing and replay

Each `pre-parse` step takes and returns the entry `Template`. The parser then loads children recursively and detects cycles. Pandoc reads nested default assemblies and ordinary Markdown leaves together so footnotes and link definitions can span files. Other parsers produce independent subtrees. Keep cross-file definitions in a single joint read. `post-parse` sees the merged AST.

Expanded Markdown retains resolved bindings. Replay uses `markdown` and skips consumed source and AST queues. Run `typeast inspect pipeline entry.md` for parser and template origins. The build report's `parsers` array lists actual calls. The assembly parser counts each input occurrence in `report.sources`.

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
