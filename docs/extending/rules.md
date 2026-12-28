# Selectors and rules

A plugin registers a collection of rules. Each rule combines a selector, an execution stage and a Python function. The same document can use all the built-in rules and several workspace plugins. An ordinary paragraph does not need a matching rule for Pandoc to write it.

## Select the content

```markdown
---
classes: [chapter]
---

# Methods {#methods}

::: {.note tone="quiet"}

Measure the sample twice.

:::
```

| Selector | Match |
| --- | --- |
| `:root` | The Pandoc document, once per build |
| `*` | All content nodes, excluding the document |
| `Header#methods` | A heading with this native ID |
| `Div.note[tone="quiet"]` | A Div with this class and string attribute |
| `.chapter Para` | Paragraphs anywhere under a chapter |
| `.chapter > Para` | Direct child paragraphs only |
| `Table[custom-style], Figure` | Either kind of node, once per rule |

Use Pandoc type names with their original case. Selectors support type, ID, class, attribute presence or equality, `:root`, descendant, child and comma lists. Only native Pandoc attributes participate. Metadata, YAML parameters and table geometry are outside the selector language. Use `ctx.meta` for values and Python conditions for richer tests.

`classes: [chapter]` wraps the entry blocks in a Div. When a file is composed, its instance Div carries the classes and optional link ID. An unmatched class is valid. A chapter keeps its own `.chapter` rules when built alone. A selector such as `.book .chapter` needs the surrounding book.

## Order of execution

1. The parser combines the document. The entry’s `post-parse` and `pre-render` hooks can edit the AST.
2. Typeast matches Transform rules before traversal. At each node it runs `when="enter"` rules, visits children in document order, then runs `when="leave"` rules. Each rule runs at most once on each visited node. Newly created nodes do not trigger another Transform pass.
3. `ctx.defer(callback)` schedules a zero-argument callback after traversal. Deferred work runs in registration order. Typeast validates the final AST before conversion.
4. Typeast checks section marks on the final tree, groups exports and matches Write and Layout selectors. Pandoc converts the tree to DOCX. Typeast removes its temporary range markers and calls Write on native objects, descendants first.
5. The DOCX Writer creates the requested section breaks. Layout rules run from outside to inside on each complete Word section. `post-render` receives the completed DOCX.

### Transform

Edit `ctx.node` in place and return `None`, or replace a content node by returning a node or a list of nodes. Return `[]` to remove it. Blocks must stay blocks and inlines must stay inlines. Edit `:root` in place. Replacing a subtree on entry skips the removed descendants and their leave callbacks. Put a replacement last among the rules for that event. Returning or reusing one mutable object in two positions is an error.

```python
from typeast import transform

@transform("Div.chapter")
def start_chapter(ctx):
    ctx.local["tables"] = 0

@transform(".chapter Table")
def count_table(ctx):
    chapter = ctx.closest(".chapter")
    chapter.state["tables"] += 1

@transform("Div.chapter", when="leave")
def finish_chapter(ctx):
    ctx.report["tables"] = ctx.local["tables"]
```

For nested chapters each table increments the nearest chapter only. Add all three handlers to the [plugin](./plugin-tutorial). No parent rule needs to dispatch children.

### Write

```python
from typeast import write

@write(".chapter Table", key="table.alignment")
def align(ctx):
    from docx.enum.table import WD_TABLE_ALIGNMENT
    ctx.native.alignment = WD_TABLE_ALIGNMENT.CENTER
```

Use `ctx.native` for one python-docx Paragraph (`Para`, `Plain`, `Header`) or the actual Table (`Table`, even with a caption). `ctx.elements` contains all paragraphs and tables in the matched range, in order. A `Figure` can include the image paragraph and its caption. Use the range for `Div`, `Figure`, `BlockQuote`, `BulletList`, `OrderedList`, `DefinitionList`, `LineBlock`, `CodeBlock` and `HorizontalRule`. A range can be empty.

Only selected blocks are tracked. Match a whole `Figure` to work with its native content. Use Transform for inlines, raw blocks, footnote content and children inside a figure. If a marker cannot be recovered safely, publication stops with a diagnostic. The document’s own bookmarks are preserved.

Edit the native objects in place and return `None`. Use Transform to change the AST. The [keep-together](/builtins/keep-together) and [table-header](/builtins/table-header) rules use this same interface.

### Logical sections

Call `ctx.section.mark()` once during Transform on `:root` or a document-level Div. The defaults are `exclusive=False` and `page_break="none"`. The Div may sit inside other Divs. A list, table cell or note cannot contain a section. For a chapter that starts on a new page, use `ctx.section.mark(page_break="before")`. Other choices are `"after"`, `"all"` (both edges) and `"none"` (continuous).

The [`section` Transform](/builtins/section) matches only `Div.section` and sets `exclusive=True`. A heading or span with the same class does not mark a section. Marking the same node twice or nesting a mark inside or around an exclusive range raises `section_overlap`. Adjacent chapters share a boundary. The Writer skips empty ranges and preserves existing Word sections.

Exports belong to the nearest surviving mark, or the document if there is none. `typeast inspect pipeline manuscript/main.md --final --json` lists these marks under `sections` after deferred edits. Static `check` does not execute Transform.

### Layout

Use `:root` or a document-level Div to format one or more complete sections. Neither a Layout match nor local `docx` options create breaks. If the range cuts through a section, `partial_section` identifies the scope to move or mark. Declare `writes` to detect conflicting changes on a section. See [page layout and section exports](/builtins/layout).

## RENDER callback contexts {#render-contexts}

The workspace runs these callbacks in order. Each Hook or rule receives `ctx.meta` (a read-only snapshot), `ctx.log` (a logger) and `ctx.report` (a dictionary for this invocation). Use `ctx.meta.get("title")` for an ordinary field, `ctx.meta.param("size", 10)` for this extension’s option and `ctx.meta.inject("theme.ink", default="black")` for a value supplied by an enclosing scope.

| Callback | Additional access | Result |
| --- | --- | --- |
| `pre-render` | `ctx.ast` contains the assembled document. `ctx.sources` lists inserted Divs with `source_path` and `params`. `ctx.resource_base` is the entry directory. `ctx.select(...)` searches the whole tree. `ctx.advance(name, current, total)` reports progress. | Edit the AST in place and return `None`. |
| Transform | The rule API below, `ctx.defer(callback)`, `ctx.section.mark(...)` and `ctx.section.export(key, value)`. | Edit in place, replace or remove a node as described [above](#transform). |
| Deferred callback | Takes no arguments. A closure can still use the original context. Registration, section marks and exports have closed. | Complete pending AST edits before final matching. The return value is ignored. |
| Write | The rule API and the mapped python-docx objects in `ctx.native` or `ctx.elements`. Pandoc has already converted the document. | Edit native content in place and return `None`. |
| Layout | The rule API, python-docx `ctx.document` and `ctx.section`, and read-only `ctx.exports` for this section. | Edit section formatting in place and return `None`. Preserve section count and order. |
| `post-render` | `ctx.data` holds the complete DOCX as bytes. | Return the resulting DOCX bytes, including when unchanged. |

In Layout, `ctx.section_index` counts physical sections from zero. `ctx.is_first` marks the first call for this matched scope. For example, if a title occupies section 0, a chapter can have `ctx.is_first == True` at index 1. `ctx.created` marks a section created by Typeast and `ctx.continuation` indicates the same logical section as the previous one.

`ctx.docx`, `ctx.section_options` and `ctx.previous_options` expose document defaults and the current and previous section options. `ctx.targets` lists all declared writes for this section, while `ctx.written` lists those of earlier Layout callbacks on it.

## State and parameters

Transform, Write and Layout share the following rule API. The two RENDER Hooks receive document-wide contexts. Use `ctx.report` for diagnostics and `ctx.state` for data shared across rules.

| API | Lifetime and visibility |
| --- | --- |
| `ctx.node`, `ctx.path` | Current node and its source path |
| `ctx.matches(selector)` | Test the current node with the ancestry for this pass |
| `ctx.select(selector)` | Snapshot of matching descendants in document order |
| `ctx.closest(selector)` | Nearest matching scope, starting with the current node, or `None` |
| `ctx.local` | Current node’s state, shared between rules on that node |
| `ctx.closest(...).state` | State of that particular ancestor occurrence |
| `ctx.state` | Shared across this build. Namespace keys to avoid collisions. |
| `ctx.meta`, `ctx.meta.param(...)`, `ctx.meta.inject(...)` | Document fields, rule parameters and inherited values |
| `ctx.styles`, `ctx.log`, `ctx.report` | Resolved styles, diagnostic logger and invocation report |

`ctx.root` is the document scope and `ctx.root.node` is the document. The standalone `typeast.select(tree, selector)` also considers the supplied root. Results contain the original mutable nodes.

For a private option, Typeast starts with the entry’s defaults, including runtime overrides. It merges outer `params` from the outside in, then the current source’s or Div’s shorthand fields, then its own `params.<stage>.<name>`. A nested `label="Local"` wins over a parent’s default label. Unchanged settings such as `size` still come from the parent.

### Replacing and copying nodes {#node-lifetime}

Within one build, `ctx.local` belongs to a specific Pandoc node object. Transform, deferred callbacks, Write and Layout on that object share one dictionary. An enclosing Layout sees the same dictionary each time it runs for another physical section. The next build starts fresh. Composing a file twice creates independent occurrences.

| Operation | Result on the final AST |
| --- | --- |
| Edit in place, return `ctx.node` or move the object | Local state, section marks and exports follow it. Write and Layout use the new ancestry, parameters and matches. |
| Wrap the original node in a new Div | The wrapper starts empty. The original keeps its state. |
| Return a new object or `deepcopy(ctx.node)` | Each new object starts empty, even at the same position with identical content and ID. Any original children reused in a replacement keep their own state. |
| Return `[]` | The node leaves the tree. Already scheduled `defer` callbacks still run and can read the old state through their closure. Detached nodes contribute no Write, Layout, section marks or exports. |

If `enter` returns `[before, ctx.node, after]`, traversal continues into the original node and calls its `leave` rules. A replacement or deletion on `leave` affects only that node. Both new siblings survive. If `enter` returns only a new Div wrapping the original, traversal skips the original node’s descendants and `leave`. Wrap on `leave` to process the subtree first.

Reusing an object in two positions raises `ambiguous_node`. Use `copy.deepcopy` on the subtree because a shallow copy can share children. To transfer values to a replacement explicitly, use `ctx.state` with keys specific to the plugin and occurrence. Pandoc JSON contains no `ctx.local` data.

These two rules share a paragraph count on one Div. Write matches after Transform adds `counted`. If another rule later copies the Div, the copy matches too, with no saved count.

```python
from typeast import transform, write

@transform("Div.note", when="leave")
def count_paragraphs(ctx):
    ctx.local["notes.count"] = len(ctx.select("Para"))
    ctx.node["c"][0][1].append("counted")

@write("Div.note.counted")
def report_count(ctx):
    if "notes.count" in ctx.local:
        ctx.report["paragraphs"] = ctx.local["notes.count"]
```

## Resolve competing rules

A rule with no explicit `key` is independent by default. To replace a built-in operation, use its key on a more appropriate selector. Resolution is per **node, stage, enter or leave event, and key**.

1. Workspace rules take precedence over built-ins for the same key.
2. Compare the number of IDs, then classes, attributes and `:root`, then type names. Only matching branches of a comma list count. `*` adds no specificity.
3. At equal specificity the later plugin in `[[tool.typeast.plugins]]` wins. If the same plugin still has a tie, Typeast reports `rule_conflict`.

Distinct keys compose in registration order. Use a common key to express alternatives. Use separate keys for independent edits. Layout write targets add another check across nested scopes.

```sh
typeast inspect rules
typeast inspect rules keep-together
typeast inspect pipeline manuscript/main.md --explain "Div.keep-together" --json
typeast inspect pipeline manuscript/main.md --final --explain "Div.note" --json
```

The default query previews matches after `post-parse`. [`--final`](../reference/cli#inspect-final) also runs `pre-render`, Transform and deferred callbacks before planning Write and Layout. Plugins can have side effects. With the example above, compare `explain_post_parse` and `explain`. The same `Div.note` gains the `counted` class and its `post_parse_index` points back to the original node. Each tree numbers its nodes independently.

Read `specificity`, `selected` and `reason` on each candidate. A rule can lose to a workspace rule (`builtin`), a more specific selector (`lower_specificity`) or a later plugin (`earlier_plugin`). The winner is the sole match for the key (`only_match`) or has `highest_priority`. A tie (`equal_priority`) has no winner. A tie during actual planning raises `rule_conflict`. See the [build report](../reference/build-report) for actual Write and Layout calls.

## Migrating a workspace {#migration}

Replace `renderer: chapter` and `layout: page-layout` with `classes: [chapter, section, page-layout]` for a chapter with its own section. The equivalent fenced Div starts with `::: {.chapter .section .page-layout}`. For an inline excerpt, keep just `chapter`. Ordinary Markdown needs no class.

`@layout` no longer accepts `section` or `page_break`. Move the break request to Transform. To start a new page on both sides, use `ctx.section.mark(page_break="all")`. Keep header, footer and margin changes in Layout.

| Existing task | How to migrate |
| --- | --- |
| Load a collection of callbacks | List the package factory in [`[[tool.typeast.plugins]]`](../guide/workspace-and-config#local-plugins). Register the functions together in `install(engine)`. File and directory scanning has been removed. |
| Select a parser and formatting together | Set `parser` when needed and put semantic names in `classes`. Remove template aliases. |
| Change chapter blocks after processing children | Use `@transform("Div.chapter", when="leave")`. Edit `ctx.node["c"][1]` to keep the Div’s ID, classes and attributes. Remove pass-through callbacks. |
| Set table borders for one chapter | Use `@write(".chapter Table")` and edit `ctx.native`. Matching automatically tracks the table. |
| Start each chapter on a new page | Add `.section` with `page-break="before"`, or call `ctx.section.mark(page_break="before")` from `@transform("Div.chapter")`. Export titles with `ctx.section.export(...)` and read `ctx.exports` in Layout. |
| Configure a private option | Move it to `params.transform.NAME`, `params.write.NAME` or `params.layout.NAME`. Update CLI flags and Python overrides to use the new path. |

### Reuse one chapter in two ways

Keep `classes: [chapter]` on `manuscript/chapter.md`. Remove the old Layout break options. In `manuscript/main.md`, wrap only the occurrence that needs a separate section. The first copy shares a section with the introduction. The second starts a new page.

```markdown
Introduction.

[Excerpt](chapter.md){.compose}

::: {.section page-break="before"}

[Full chapter](chapter.md){.compose}

:::
```

Run `typeast inspect pipeline manuscript/main.md --final --json`. Both occurrences keep the chapter rules. Only the wrapper contributes a mark. When comparing versions with [Git review](/builtins/git-review), use a baseline that already follows these rules so that a change of section structure does not obscure text edits.

Use `typeast inspect rules` to confirm registration. Run `inspect pipeline` and `publish` on a single chapter and on the assembled entry. Check that styles, per-chapter counts and section headers agree where the same selectors apply.
