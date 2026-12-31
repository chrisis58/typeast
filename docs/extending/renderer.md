# Renderer

The Renderer organizes rendering into Transform, Write and Layout stages. A plugin can register several rules in each stage. Each rule pairs a selector with a Python callback. Pandoc can still write an ordinary paragraph when no rule matches it.

Use `from typeast import renderer` to declare rules. `@renderer.transform` operates on the AST, `@renderer.write` edits matching Word objects, and `@renderer.layout` configures complete sections.

For example, [`transform::running-title`](/builtins/running-title) matches `:root` and chooses a running title when leaving the root. See [Choosing a plugin extension point](/extending/extension-points) for when to use a hook.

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

- `#id` and `.class` match the ID and class list. Attribute tests such as `[custom-style]` inspect the separate key–value pairs. Use `#methods` to match a heading’s native ID.
- ID and class selectors accept letters, digits, underscores and hyphens. In `#part.one`, the dot begins a class selector. For a literal dotted ID, select by node type and compare the ID in Python.
- A comma list uses the most specific matching branch. A node that matches two branches still triggers the rule only once.

`classes: [chapter]` wraps the entry blocks in a Div. When a file is composed, its instance Div carries the classes and optional link ID. An unmatched class is valid. A chapter keeps its own `.chapter` rules when built alone. A selector such as `.book .chapter` needs the surrounding book.

## Order of execution

1. The parser combines the document. The entry’s `post-parse` and `pre-render` hooks can edit the AST.
2. Typeast matches Transform rules before traversal. At each node it runs `when="enter"` rules, visits children in document order, then runs `when="leave"` rules. Each rule runs at most once on each visited node. Changing a class does not trigger another Transform match. New nodes are eligible for the later Write and Layout passes.
3. `ctx.defer(callback)` schedules a zero-argument callback after traversal. Deferred work runs in registration order. Typeast validates the final AST before conversion.
4. Typeast checks section marks on the final tree, groups exports and matches Write and Layout selectors. Pandoc converts the tree to DOCX. Typeast removes its temporary range markers and calls Write on native objects, descendants first.
5. The DOCX Writer creates the requested section breaks. Layout rules run from outside to inside on each complete Word section. `post-render` receives the completed DOCX.

### Transform

`when` accepts `"enter"` (the default) and `"leave"`. Use enter to initialize a chapter's state and leave to read the changes made by its descendants. Even `:root` leaves before any `defer` callback runs. [Type checking a plugin](../reference/python-api#extension-typing) shows how to catch a misspelled option. `ctx.closest(...)` can return `None`, so check for a match before accessing its state.

Edit `ctx.node` in place and return `None`, or replace a content node by returning a node or a list of nodes. Return `[]` to remove it. Blocks must stay blocks and inlines must stay inlines. Edit `:root` in place. Replacing a subtree on entry skips the removed descendants and their leave callbacks. A replacement must be the last Transform for that event. A later rule on that node and event raises `rule_conflict` even with a different key. Returning or reusing one mutable object in two positions is an error.

```python
from typeast import TransformContext, renderer

@renderer.transform("Div.chapter")
def start_chapter(ctx: TransformContext) -> None:
    ctx.local["tables"] = 0

@renderer.transform(".chapter Table")
def count_table(ctx: TransformContext) -> None:
    chapter = ctx.closest(".chapter")
    if chapter is not None:
        chapter.state["tables"] += 1

@renderer.transform("Div.chapter", when="leave")
def finish_chapter(ctx: TransformContext) -> None:
    ctx.report["tables"] = ctx.local["tables"]
```

For nested chapters each table increments the nearest chapter only. Add all three handlers to the [plugin](./plugin-tutorial). No parent rule needs to dispatch children.

### Write

```python
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.table import Table
from typeast import WriteContext, renderer

@renderer.write(".chapter Table", key="table.alignment")
def align(ctx: WriteContext) -> None:
    table = ctx.native
    if isinstance(table, Table):
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
```

Use `ctx.native` for one python-docx Paragraph (`Para`, `Plain`, `Header`) or the actual Table (`Table`, even with a caption). `ctx.elements` contains all paragraphs and tables in the matched range, in order. A `Figure` can include the image paragraph and its caption. Use the range for `Div`, `Figure`, `BlockQuote`, `BulletList`, `OrderedList`, `DefinitionList`, `LineBlock`, `CodeBlock` and `HorizontalRule`. A range can be empty.

Only selected blocks are tracked. Match a whole `Figure` to work with its native content. Use Transform for inlines, raw blocks, footnote content and children inside a figure. If a marker cannot be recovered safely, publication stops with a diagnostic. The document’s own bookmarks are preserved.

Edit the native objects in place and return `None`. Use Transform to change the AST. The [keep-together](/builtins/keep-together) and [table-header](/builtins/table-header) rules use this same interface.

### Logical sections

Call `ctx.section.mark()` once during Transform on `:root` or a document-level Div. The defaults are `exclusive=False` and `page_break="none"`. The Div may sit inside other Divs. A list, table cell or note cannot contain a section. For a chapter that starts on a new page, use `ctx.section.mark(page_break="before")`. Other choices are `"after"`, `"all"` (both edges) and `"none"` (continuous).

The [`section` Transform](/builtins/section) matches only `Div.section` and sets `exclusive=True`. A heading or span with the same class does not mark a section. Marking the same node twice or nesting a mark inside or around an exclusive range raises `section_overlap`. Adjacent chapters share a boundary. The Writer skips empty ranges and preserves existing Word sections.

Exports belong to the nearest surviving mark, or the document if there is none. `typeast inspect pipeline manuscript/main.md --final --json` lists these marks under `sections` after deferred edits. `typeast parse` stops before Transform.

#### Reuse a chapter in one document {#chapter-reuse}

Set `classes: [chapter]` in `manuscript/chapter.md`. The same `Div.chapter` selector matches when you publish the chapter on its own or [compose it](/builtins/compose) in `manuscript/main.md`. Wrap only the occurrence that needs its own section.

```markdown
Introduction.

[Excerpt](chapter.md){.compose}

::: {.section page-break="before"}

[Full chapter](chapter.md){.compose}

:::
```

The excerpt shares the introduction’s section. The full chapter starts on a new page. Setting `page-break="none"` on the wrapper would still create a continuous section.

### Layout

Use `:root` or a document-level Div to format one or more complete sections. Neither a Layout match nor local `docx` options create breaks. If the range cuts through a section, `partial_section` identifies the scope to move or mark. Declare `writes` to detect conflicting changes on a section. See [page layout and section exports](/builtins/layout).

## RENDER callback contexts {#render-contexts}

The workspace runs these callbacks in order. Each Hook or rule receives `ctx.meta` (a read-only snapshot), `ctx.log` (a logger) and `ctx.report` (a dictionary for this invocation). Use `ctx.meta.get("title")` for an ordinary field, `ctx.meta.param("size", 10)` for this extension’s option and `ctx.meta.inject("theme.ink", default="black")` for a value supplied by an enclosing scope.

| Callback | Additional access | Result |
| --- | --- | --- |
| `pre-render` | `ctx.ast` contains the assembled document. `ctx.sources` lists inserted Divs with `source_path` and `params`. `ctx.resource_base` is the entry directory. `ctx.select(...)` returns raw nodes. [`ctx.view.select(...)`](./lifecycle-and-hooks#phase-example) returns matches with sources and scoped fields. `ctx.advance(name, current, total)` reports progress. | Edit the AST in place and return `None`. |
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
| `ctx.node`, `ctx.path` | Current node and its source path. Keep the path with values that a [later callback](./lifecycle-and-hooks#rule-origin) will check together. |
| `ctx.matches(selector)` | Test the current node with the ancestry for this pass |
| `ctx.select(selector)` | Snapshot of matching descendants in document order |
| `ctx.closest(selector)` | Nearest matching scope, starting with the current node, or `None` |
| `ctx.local` | Current node’s state, shared between rules on that node |
| `ctx.closest(...).state` | State of that particular ancestor occurrence |
| `ctx.state` | Shared across this build. Namespace keys to avoid collisions. |
| `ctx.meta`, `ctx.meta.param(...)`, `ctx.meta.inject(...)` | Document fields, rule parameters and inherited values |
| `ctx.styles`, `ctx.log`, `ctx.report` | Resolved styles, diagnostic logger and invocation report |

`ctx.root` is the document scope and `ctx.root.node` is the document. The standalone `typeast.select(tree, selector)` also considers the supplied root. Results contain the original mutable nodes.

For a static check, [`read_source(source, tree).select(selector)`](../reference/python-api#read-source) pairs each selected node with its source path and metadata without running rules.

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
from typeast import TransformContext, WriteContext, renderer

@renderer.transform("Div.note", when="leave")
def count_paragraphs(ctx: TransformContext) -> None:
    ctx.local["notes.count"] = len(ctx.select("Para"))
    ctx.node["c"][0][1].append("counted")

@renderer.write("Div.note.counted")
def report_count(ctx: WriteContext) -> None:
    if "notes.count" in ctx.local:
        ctx.report["paragraphs"] = ctx.local["notes.count"]
```

## Renderer identifiers {#identifiers}

A Renderer’s type determines when it runs. The decorator supplies that type. Give `name` only the short name. For example, a plugin can use `name="note"` on three different callbacks.

| Decorator | Full identifier | Parameter path |
| --- | --- | --- |
| `@renderer.transform` | `transform::note` | `params.transform.note` |
| `@renderer.write` | `write::note` | `params.write.note` |
| `@renderer.layout` | `layout::note` | `params.layout.note` |

The full identifier stays the same when a callback moves between plugins. In the [catalog](../reference/cli#renderer-identifiers), `plugin` gives the provider. A unique short name works for interactive lookup. If several types share it, `ambiguous_rule` lists the valid identifiers. Scripts should read `identifier` from JSON.

## Resolve competing rules

A [parameter namespace](./metadata-and-cli#rule-names) belongs to one Renderer. Within a type, names must be unique across all plugins and built-ins. A second callback with the same name triggers `duplicate_rule` even if its selector, `when` or `key` differs. Registering the same callback twice has no effect.

A rule with no explicit `key` is independent by default. To replace a built-in operation, use its key on a more appropriate selector. Resolution is per **node, stage, enter or leave event, and key**.

1. Workspace rules take precedence over built-ins for the same key.
2. Compare the number of IDs, then the combined count of classes, attributes and `:root`, then type names. Only matching branches of a comma list count. `*` adds no specificity.
3. At equal specificity the later plugin in `[[tool.typeast.plugins]]` wins. If the same plugin still has a tie, Typeast reports `rule_conflict`.

Distinct keys compose in registration order. Use a common key to express alternatives. Use separate keys for independent edits. Layout write targets add another check across nested scopes.

```sh
typeast inspect renderer
typeast inspect renderer write::keep-together
typeast inspect pipeline manuscript/main.md --explain "Div.keep-together" --json
typeast inspect pipeline manuscript/main.md --final --explain "Div.note" --json
```

Use `--explain` to inspect candidate `specificity`, `selected`, and `reason` (`only_match`, `highest_priority`, `builtin`, `lower_specificity`, `earlier_plugin`, or `equal_priority`). Preview conflicts appear in `warnings` and fail as `rule_conflict` / `layout_conflict` in `diagnostics` when confirmed with [`--final`](../reference/cli#inspection-diagnostics). See the [build report](../reference/build-report) for executed calls.
