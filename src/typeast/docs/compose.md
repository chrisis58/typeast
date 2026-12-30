# Compose Markdown files

**English** · [简体中文](compose.zh-CN.md)

The default [Composable Markdown parser](composable-markdown.md) replaces each `.compose` link with the referenced template at that position. You can mix prose, headings and chapters in one file. The link label helps readers of the source. Write the actual heading in the child.

```markdown
# Annual report

[Introduction](chapters/intro.md){.compose #opening}

The next chapter presents the results.

[Results](chapters/results.md){.compose}
```

- Give each link its own paragraph. Leave blank lines between links and surrounding text. Inline links, list items, quotes and table cells cannot host a composition.
- Use a relative `.md` path from the containing file, without a URL scheme, query or fragment. An optional `#id` inside the braces names the instance. Use only `.compose` and the optional ID on the link. Put other classes and attributes on a surrounding Div or set `classes` in the child.
- An ordinary `[Introduction](chapters/intro.md)` link stays clickable. A list of ordinary links stays a list. Code examples never load templates.

When inserting the same file twice, use distinct instance IDs. The parser rewrites repeated anchors and links to those anchors within each copy. Explicit IDs from different files must be unique. See [the two-instance example](composable-markdown.md#compose-files-and-reuse-ids).

Children can compose more files. The entry's effective `build` queues apply to the whole document. A child uses its own queues when built independently.

Each insertion becomes a Pandoc Div. A link with `#opening` identifies that occurrence. The child’s `classes: [chapter]` puts `.chapter` on its Div so that the same rules match the chapter on its own and inside a book. A child title is available from `ctx.meta.get("title")` without replacing the book title.

Place `provide: {theme: {ink: blue}}` on an assembly and read `ctx.meta.inject("theme.ink", default="black")` in a descendant. A nearer provider can override part of a mapping. A null value clears inherited fields at that path. Repeated insertions have independent scopes and local parameters. The selected profile can override local options.

## Sections

Use `::: page-layout` around whole sections for a shared [page layout](layout.md). File boundaries and layouts do not split the document. For independent chapters, set `classes: [chapter, section]` in each chapter’s front matter or wrap each unmarked chapter in [`.section`](section.md) at the composition site. See the [running title example](running-title.md).

## Dependency graph and joint parsing

The entry’s `pre-parse` hooks run before link discovery. Each `.compose` creates a directed edge. An edge back to an active file reports the full cycle. A completed file can be reused without carrying state from another occurrence.

Pandoc reads all Markdown instances together. Links and notes can use definitions from other files in the same read. Other parsers produce independent subtrees. Typeast inserts each subtree at its original slot and runs the entry's `post-parse` queue once on the complete AST.

Use `RenderEngine.parse()` to inspect the assembled Pandoc AST before the entry’s `post-parse` queue runs. To check the result after those hooks in a workspace, run `typeast parse entry.md -o output/assembled.json --json` with a new file path.

`typeast inspect pipeline entry.md` lists loaded templates and ordered parts. The build report's `parsers` array records parser invocations. `report.sources` counts leaf instances, including repeated references.

## Custom lists

Import the parser contract from `typeast` and the Markdown-specific helper from `typeast.builtins`. The helper uses the current parser context so child sources keep their parameters and paths.

```python
from typeast import ParserContext, parser
from typeast.builtins import assemble

@parser("chapters", summary="Assemble two chapters in a fixed order.")
def chapters(ctx: ParserContext) -> dict[str, object]:
    return assemble(ctx, ["intro.md", "results.md"])
```

Call `engine.register(chapters)` inside the plugin’s `install(engine)`. Select `parser: chapters`. `assemble(ctx, children)` accepts relative paths or generated `Template` objects. It preserves the local parameters, classes and resource paths of each source. For a single subtree, call `child = ctx.load_template("intro.md")` and `ctx.parse(child)`.
