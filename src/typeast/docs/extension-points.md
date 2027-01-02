# Choosing a plugin extension point

**English** · [简体中文](extension-points.zh-CN.md)

Start with the object you need to change. Reading a revision, parsing a new syntax, editing content and formatting Word output call for different interfaces. One plugin can register several extensions.

## Choose in build order

| Extension point | When to use it | Result |
| --- | --- | --- |
| `@input_provider` | Select workspace files with [`filesystem`](filesystem.md) or a revision with [`git`](git-review.md) | A context manager yields a `BuildInput` locating the entry, configuration and resources. |
| `@hook.pre_parse` | Adjust the entry before composition, for example to append a bibliography link to a standalone chapter | Return the current `Template` or a replacement. |
| `@parser` | Interpret source syntax, as [`composable-markdown`](composable-markdown.md) does for [composition links](compose.md) | Return a Pandoc AST. |
| `@hook.post_parse` | Normalize the assembled document, for example by [filling in reference labels](numbered-references.md) | Edit the AST in place. The full parse snapshot retains the changes. |
| `@hook.pre_render` | Prepare current resources, for example by [converting SVG files to PNG](svg-rasterize.md) | Update the working copy of the AST before Transform matching. |
| `@renderer.transform` | Add captions, apply styles or [mark logical sections](section.md) on matching nodes | Use `when="enter"` or `when="leave"` to edit, replace or remove nodes. |
| `@renderer.write` | Adjust matched paragraphs or tables after Pandoc writes the DOCX, for example to [keep a group together](keep-together.md) | Modify native Word objects through `ctx.native` or `ctx.elements`. |
| `@renderer.layout` | Set [headers, page numbers or margins](layout.md) after the Writer creates section breaks | Format the complete Word section in `ctx.section`. |
| `@hook.post_render` | Process drafts and publishable documents alike, for example to inspect footnotes | Read `ctx.data` and return the complete DOCX bytes. |
| `@hook.pre_publish` | Check a document, [review changes](git-review.md) or [refresh Word fields](word-update.md) only at publication | Return DOCX bytes or perform the declared Word action. |
| `@hook.post_publish` | [Export a PDF](export-pdf.md) or [open the file](output.md) once the final path is known | Use `ctx.docx` and return `None` or a `PostPublishResult`. |

Declare a plugin factory in `[[tool.typeast.plugins]]` and call `engine.register(...)` in `Plugin.install(engine)`. Each kind of extension has its own trigger.

- The CLI option `--input` or Python argument `input=` selects a provider.
- The template's `parser` setting or a default selects a parser.
- The entry's `build` queues schedule hooks. For example, `@hook.post_parse` corresponds to `build.post-parse`.
- The engine dispatches Renderer rules by selector.

## When to implement an input provider

`@input_provider` is an advanced workspace interface. Working files and Git revisions work out of the box. Implement a provider when the same entry needs a different source for the entire set of files, including configuration and resources. The host workspace registers providers and selects the input. `RenderEngine` and `RenderPipeline` only receive the selected files. By `pre-parse` the profile, output settings and hook queues are already fixed.

You can register a provider alongside a hook in `Plugin.install(engine)`. A `pre-publish` hook that calls `ctx.render_bytes(input="edition::approved")` uses the same host registry even when the outer document uses an archived configuration. The host supplies the provider options. Each document keeps its own rendering options. Release resources in `finally`. A provider cannot suppress a build error. When writing a file or encoding the report fails and cleanup fails too, read `diagnostics` in order. The build error comes first. The cleanup error has `stage` set to `input` and names the provider in `extension`. Check `input.identity` on each item to identify the affected revision. For a nested `ctx.render_bytes(..., role="baseline")` call, the inner errors carry `input.role` set to `baseline`. An outer cleanup error keeps its own input.

If only cleanup fails, the command still exits with `1`. With `--json`, check `parse -o` for the saved AST’s `output` and `render` or `publish` for committed `outputs`. An inspection keeps `coverage.executed` and `warnings`, with `coverage.planned` empty. Do not replay callbacks just to recover that information.

Suppose you want to turn a CSV file from the current commit into a Word table. The `git` provider selects the files at that commit, the parser reads CSV into a Pandoc `Table` and a Write rule can style its header. To add CSV syntax alone, implement a parser.

```sh
typeast inspect inputs
typeast inspect inputs filesystem
typeast inspect inputs git
typeast render manuscript/main.md --input git::HEAD
```

Omitting `--input` is equivalent to `--input filesystem`. The workspace ships with the `git` provider. It opens a revision in a temporary directory and leaves the working tree in place. `--input git::HEAD` selects the build target. `--diff-base HEAD~1` selects a baseline for a scheduled `git-review` hook. You can use either option independently. See [Git input and change review](git-review.md).

## When to change the AST

Consider what should happen when rendering the same full parse snapshot twice.

- **`post-parse` determines what the document contains.** Keep reusable results in the AST, metadata or scope parameters. Typeast reuses these results on resume.
- **`pre-render` prepares what this render needs.** Prepare the working copy from current resources. This step runs again on resume.
- **Renderer determines how the document looks.** The engine dispatches rules to matching AST nodes, Word objects or complete sections.

Both AST hooks can query a single chapter with `ctx.view`. A Renderer rule can match the entire document with `:root`. For a cross-reference, keep the target ID in the parse result. If its number depends on the final order of transformed nodes, collect targets in Transform and resolve forward references with `ctx.defer(...)`. Deferred callbacks run after all transforms and before Write and Layout matching.

## Supporting interfaces

These interfaces attach to plugin registration or an existing stage. They require no extra hook queue.

| Task | Interface and timing |
| --- | --- |
| Validate source parameters | Register a lightweight check with `engine.register_parameter_check(...)`. Call `engine.validate_parameters(...)` to run checks separately. Use `root_layout=` to tie a check to a winning root layout. |
| Supply shared styles | Define styles with `StyleSpec` and `StyleSet`. Pass a set to `engine.register(...)` or individual styles and sets to `engine.register_styles(...)`. Rules can declare dependencies with `styles=`. |
| Expose options and help | Parsers, Renderer rules and hooks declare options with `cli=` and `CliOption`, then read them through `ctx.meta.param(...)`. All decorators support `summary=` and `docs=`. |
| Compose sources | A parser can load a child with `ctx.load_template(...)` and invoke its parser with `ctx.parse(...)`. |
| Declare extra snapshot resources | In `pre-parse`, a parser or `post-parse`, call `ctx.resources.add(...)` for files such as a bibliography database used at render time. |
| Coordinate Renderer rules | Use the same `key=` for competing rules. During one render, keep node state in `ctx.local` and share data across rules with `ctx.state`. |
| Pass chapter data to Layout | In Transform use `ctx.section.mark()` to mark a section and `ctx.section.export(...)` to pass a title. Layout reads `ctx.exports`. Use `validate=`, `writes=`, `style_keys=` and `docx_keys=` to declare checks, write targets, styles and options. |
| Choose how to prepare a publication | Byte checks can declare `read_only=True`. Use `requires_word=True` for desktop Word and add `layout=True` for a pagination callback. In `pre-publish`, `ctx.render_bytes(...)` can render a separate input through `post-render`. |

### Synchronous callbacks and reports {#synchronous-callbacks}

Use synchronous functions for plugin factories, `install(engine)`, parameter checks, Renderer rules, hooks, parsers and `ctx.defer()`. If a callback hands back a coroutine or generator for work it was meant to finish, Typeast stops and identifies the extension. A deferred failure names the registering Transform. Layout options such as `writes=` can still supply iterables. Input providers use synchronous context managers.

Use string keys in every `ctx.report` object. Store UTF-8 text, finite numbers and other JSON values. For a filename, write `ctx.report["source"] = ctx.path.name`. Before replacing the publication, Typeast checks the statistics collected so far and reports the source and field of any invalid data, such as `report.rows[0].size`. Option choices and style values also require finite numbers.

In schema 3 of `.build.json`, `hooks` lists calls by stage and keeps repeated names in order. A `post-publish` result stores `message` and `outputs` alongside the plugin’s `report`. Use full identifiers in `renderer.definitions` to look up the calls in `renderer.transform`, `renderer.write` and `renderer.layout`. Renderer calls omit an empty `report`.

An `@hook.post_publish` callback can return `None` or a `PostPublishResult`. Use `PostPublishResult("Checked")` for a message alone. After saving one file, return `PostPublishResult("Saved", (path,))`. Use a string for `message` and a tuple of `pathlib.Path` objects for `outputs`, which defaults to `()`. The message and paths must be encodable as UTF-8. Paths cannot contain a null character (`NUL`).

An `invalid_post_publish_result` diagnostic points to `result`, `result.message`, `result.outputs` or an item such as `result.outputs[1]`. Typeast registers none of the paths from an invalid result. If only `ctx.report` is invalid, the call fails but the [registered outputs](output.md) remain visible.

The installed wheel includes type hints. Pass an entry path to `workspace.publish()`. Reuse a `ParsedDocument` with `workspace.render()` or `workspace.render_bytes()` and set the profile and input at parse time.

### Using compiled plugins

`@parser`, `@renderer.*`, `@hook.*` and `@input_provider` can decorate compiled callbacks directly. The callable must accept declaration attributes and can have only one declaration. Each decorator returns the original object. Supply `name=` for Renderer callbacks without `__name__`. For example, use Python-visible `def` methods and `binding=True` when compiling a plugin class with Cython.

Install a wheel matching your Python and platform in the environment running Typeast. Set `factory = "demo_notes.plugin::Plugin"` under `[[tool.typeast.plugins]]` and omit the local `path`. The plugin still registers callbacks in `install(engine)`. Include any YAML presets and Markdown help in the wheel. Check registration with `typeast inspect renderer transform::guide-note --json`. If the runtime cannot report a signature, `detail.signature` is `null` and `summary` and `docs` remain available.

### Report a recoverable issue {#callback-warnings}

In a Parser, Renderer or lifecycle Hook, call `ctx.warn(code, message, *, path=None, field=None, hint=None, line=None, column=None)` when the callback can continue. For example, a Transform that falls back to the document style can call `ctx.warn("unknown_tone", "Using the document style", field="tone", hint="Choose info or caution.")`. Supply a stable code and a readable message. Use positive, one-based positions when known.

Typeast adds the stage, extension and source path. For a rule it captures the matched node in `origin`. In `ctx.defer(...)` the stage becomes `defer` and the registration still identifies the Transform. Pass `path=` to point at a specific asset. In `post-publish` the default is the published DOCX.

Use `ctx.log.warning(...)` for a log line, `ctx.report` for per-call measurements and `raise DiagnosticError(...)` to stop. Only executed callbacks can contribute warnings. Compare `typeast inspect pipeline manuscript/main.md --final --json` with `typeast publish manuscript/main.md --quiet --json`. The latter also runs the DOCX and publication steps. Look for `warnings` even on success. Progress events carry the same structured warning in `event.diagnostic`.

### Create a document from existing nodes

Use `ctx.document()` for an empty document or `ctx.document(blocks=[table], meta=metadata)` for native Pandoc blocks and tagged metadata. Each entry parse reuses the first available Pandoc API version. A joint read or a validated `ctx.parse(child)` result supplies it to the parent and later children. The pipeline probes once on demand if the version is still unknown.

Within one parse the first two numbers of `pandoc-api-version` must match. Patch differences are allowed. On a conflict, `invalid_parser_result` identifies the parser, file and both versions. Use compatible readers to regenerate the blocks.

### Printable width

Set `docx.page-size` and `docx.margin-cm` before conversion for a specific paper and text width. The Writer fills missing values from the first section of `docx.reference-doc`, then uses [the page defaults](layout.md#paper-defaults). For facing pages use `{top: 2, bottom: 2.5, inside: 3, outside: 1.5}`. For fixed margins replace `inside` and `outside` with `left` and `right`. The Writer accounts for the reference document’s gutter when fitting images. See [page layout](layout.md) for its effect on header tabs and page numbers. Changing a section later in Layout does not resize existing images.

### Formatting a matched paragraph {#native-formatting}

Use `docx.styles` for shared defaults. A Write rule can set a Word property directly on the matched object, even when YAML has no key for that property. For example, turn off spelling and grammar checks for part numbers while keeping the surrounding prose and the shared paragraph style unchanged.

```markdown
::: {.part-number}

AX-2048 **Rev B**

:::
```

```python
from docx.text.paragraph import Paragraph
from typeast import WriteContext, renderer


@renderer.write("Div.part-number > Para", name="part-number")
def part_number(ctx: WriteContext) -> None:
    paragraph = ctx.native
    if isinstance(paragraph, Paragraph):
        for run in paragraph.runs:
            run.font.no_proof = True
```

Register the rule with `engine.register(part_number)`. Pandoc creates the DOCX before Write runs. Use `ctx.native` for one paragraph or table and `ctx.elements` for a range.

**What changes when a rule matches?** The selector determines when Typeast calls the rule. The Word object you edit determines how far the change reaches.

| Edit | Effect |
| --- | --- |
| `run.font.no_proof = True` | Skips proofing for that run. Other runs keep their own settings. |
| `paragraph.paragraph_format.keep_together = True` | Keeps the lines of this paragraph together. |
| `paragraph.style = "Parts"` | Assigns the existing Parts style to this paragraph. |
| `paragraph.style.font.no_proof = True` | Changes the shared style. Other paragraphs that inherit this setting can be affected, even outside the selector. |

For a reusable definition, set `docx.styles` or edit the reference DOCX. For a whole section, use `@renderer.layout` with `ctx.section`. Its `ctx.document` gives access to the entire document.

### Editable charts and shared styles

In Write, attach an editable chart to its owning Word part and relate any embedded data to the chart itself. Typeast checks charts at the DOCX boundary. A broken internal target or missing content type produces `invalid_docx` with the affected part in `field`. Cached charts can omit `externalData`. The engine never fetches linked workbooks or verifies their values.

Use `docx.styles` or `StyleSpec` for `small-caps` and signed `letter-spacing-pt`. Set paragraph `tab-stops` to a list such as `[{position-pt: 120, alignment: right, leader: dots}]`. Use `decimal` for numbers in table cells. Set `[]` to remove the style's direct stops.

### Table styles and row heights

Before Write, the Writer records `body-row-min-height-cm` by Word `style_id`. After Layout, it uses each table’s final style ID. A rename keeps the minimum. Reusing a name with a different ID does not transfer it. The Writer skips deleted IDs. It preserves repeating headers, explicit heights and explicit automatic sizing. Set both `row.height` and `row.height_rule` to `None` to restore the style default.
