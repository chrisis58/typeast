# Python API Reference

## Public imports {#public-imports}

Choose the import path by the work you want to do. Each package lists its public names in `__all__`.

| Task | Example |
| --- | --- |
| Write a plugin, query an AST or render a file | `from typeast import RenderEngine, TransformContext, hook, nodes, renderer` |
| [Validate options, extract text or resolve assets](#toolkit) | `from typeast import toolkit` |
| [Call the same Pandoc as the engine](#pandoc) | `from typeast import pandoc` |
| Use the built-in Markdown reader or compare DOCX files | `from typeast.builtins import parse_markdown, compare_docx` |
| Load project settings or publish an entry | `from typeast.workspace import WorkspaceEngine, publish` |
| [Save a parse result and resume rendering](#restore-parse) | `from typeast.workspace import ParsedDocument, parse, render_bytes` |

Importing `typeast` provides the contracts without loading the default extensions, workspace or DOCX Writer. See [Choose a pipeline](../extending/architecture#package-architecture) to load a project’s configuration or select your own extensions.

## Choose a return value {#entry-points}

Use `typeast.workspace` for a project configured in `pyproject.toml`. The lower-level engine methods let you examine an AST directly.

| Call | Last operation | Return value |
| --- | --- | --- |
| `engine.parse(path)` | Parser, before AST hooks | Pandoc dictionary |
| `workspace.parse(path)` | Post-parse hooks and parameter validation | `ParsedDocument` |
| `engine.render(path)` | Transform and deferred edits | Transformed AST |
| `render_docx(path, engine=engine)` | Native DOCX writing and package validation | `bytes` |
| `workspace.render(source)` | Post-render hooks and intermediate file write | `Path` |
| `workspace.render_bytes(source)` | Post-render hooks in memory | `bytes` |
| `workspace.publish(path)` | Full publication, including the report and post-publish actions | Actual DOCX `Path` |

The installed wheel provides type hints for these calls. A type checker can catch `publish(tree)` or `render_bytes(tree, profile="draft")` when `tree` is a `ParsedDocument`. Choose the profile, input, configuration, overrides and skipped hooks at parse time. On a resumed render you can supply `progress=` and, for `render()`, `output=`. To publish, pass the entry path.

`inspect_pipeline()` and `inspect_extensions()` return ordinary dictionaries with typed keys. For example, `plan["coverage"]["executed"]` is a list of stage names. Only a final inspection includes `transforms` and `sections`. Check for optional keys before reading them.

## Workspace API (`typeast.workspace`)

The examples below show separate operations. Only `render_bytes(tree)` reuses the first parse. Each `inspect_pipeline(source, ...)` and `publish(source, ...)` starts from the entry. For a final document, call `publish` directly.

```python
from typeast.workspace import (
    init_workspace,
    inspect_extensions,
    inspect_pipeline,
    parse,
    publish,
    render_bytes,
)

# Run once in an empty project directory
workspace_dir = init_workspace(".")
source = workspace_dir / "manuscript/main.md"
config = workspace_dir / "pyproject.toml"

# Run the build through post-parse and parameter validation
tree = parse(source)
print(len(tree["blocks"]))

# Pipeline plan without rendering
plan = inspect_pipeline(source, explain="Table")

# Run AST callbacks and inspect the final Write and Layout matches
final_plan = inspect_pipeline(source, final=True, explain="Table")

# Catalog / packaged help inspection
detail = inspect_extensions("renderer", name="write::table-header", lang="zh-CN", config=config)["detail"]
print(detail["identifier"])

# Render post-render DOCX bytes in memory (no files or build report written)
docx_bytes = render_bytes(tree)

# Full publication with synchronous progress callback
output_path = publish(
    source,
    progress=lambda message: print(message),
)
```

### Key functions

`init_workspace(".")` creates a workspace in the current directory or in `output_dir` and returns its path. Document operations require a `source` such as `workspace_dir / "manuscript/main.md"`. Use `config` to select a TOML file. `inspect_extensions` queries the registry without a template.

- **`init_workspace(project_slug=None, *, output_dir=".", starter=None, lang=None, no_input=None, overwrite=False)`** — initializes a workspace from the bundled Cookiecutter starter and returns its resolved `Path`. With `"."` it appends `[tool.typeast]` to an existing `pyproject.toml`, preserving prior settings. An existing Typeast table raises an error even with `overwrite=True`. Choose `"manuscript"` (default), `"plugin"` or `"combined"` for `starter`. A standalone plugin has no manuscript. Use `inspect_extensions` to check registration.
- **`parse(source, *, config=None, progress=None, profile=None, overrides=None, input=None, skip_hooks=())`** returns a [`ParsedDocument`](#restore-parse) after `post-parse` and parameter validation. It is a `dict` subclass with the [live AST](#parsed-tree). Parsing stops before rule planning and writes no files.
- **`render(source, *, output=None, config=None, profile=None, overrides=None, progress=None, input=None, skip_hooks=())`** takes a source path or `ParsedDocument` and writes an intermediate DOCX after `post-render` to an unused path.
- **`render_bytes(source, *, config=None, profile=None, overrides=None, progress=None, input=None, skip_hooks=())`** accepts a source path or `ParsedDocument` and returns DOCX bytes after `post-render`. It checks build settings but skips publication hook lookup. It writes neither a DOCX file nor a report.
- **`publish(source, *, output=None, config=None, progress=None, profile=None, overrides=None, input=None, skip_hooks=(), keep_intermediate=False)`** — runs the complete publication pipeline, writes the DOCX and `.build.json`, runs `post-publish` hooks, and returns the actual output `Path`. Use `keep_intermediate=True` to retain the draft before `pre-publish`.
- `inspect_pipeline(source, *, explain=None, final=False, config=None, profile=None, overrides=None, output=None, input=None, skip_hooks=())` previews the tree after `post-parse` by default. With `final=True` it also runs `pre-render`, Transform and `defer`. Plugins can have side effects. `plan["transforms"]` counts actual calls. `plan["sections"]` lists the [`ctx.section.mark()` requests](/builtins/section) retained on the final tree. `plan["rules"]` plans Write and Layout. Supply `explain` to follow the same node between `plan["explain_post_parse"]` and `plan["explain"]`. See [inspection fields](./cli#inspect-final).
- **`inspect_extensions(kind=None, *, name=None, config=None, builtins=False, compact=True, lang="en")`** — queries registered extension metadata and packaged help. Use `inspect_extensions("renderer")["renderer"]` to list declarations across all three stages. `compact=False` adds registration details to the combined overview. For a named Renderer, use `detail = result["detail"]` and read `detail["stage"]`. Pass a full identifier such as `name="write::keep-together"` or an unambiguous short name. The result always includes `detail["identifier"]` for a Renderer. See [lookup rules](./cli#renderer-identifiers).
- `configure_pandoc()` from `typeast.workspace` checks the selected Pandoc version (3.7 or later) and returns its first version line.

With a source path, `input=None` and `input="filesystem"` both use [`filesystem`](../builtins/filesystem) to read the host files. Other providers can take a selector, such as `input="git::HEAD"`. The result of `parse()` identifies the source in `doc.provider`. Only pinned inputs have a `doc.identity` value. In `pre-publish`, use `ctx.input.original` for the host and `ctx.input.is_relocated` to check whether the directory changed. See [input providers](../extending/metadata-and-cli#input-providers).

### Read a pipeline inspection {#inspection-diagnostics}

A successful `inspect_pipeline()` returns the plan directly. The CLI adds `ok`, `command`, `schema_version` and `diagnostics` when writing JSON. Its `warnings` list contains diagnostic dictionaries for possible conflicts. Use `final=True` to check the actual selections. The [coverage lists](./cli#inspection-diagnostics) separate completed steps from planned ones. A completed queue may have no callbacks.

On failure, catch the first `DiagnosticError`. Its `related` tuple contains additional independent errors and `warnings` holds preview conflicts and warnings from executed callbacks. Each item is a `DiagnosticError`. Use `as_dict()` on each item separately. During inspection, `error.coverage` describes the steps completed before failure. If input cleanup fails, `error.coverage["executed"]` and `error.warnings` still reflect the inspection. It can be `None` if setup failed before execution.

```python
from typeast import DiagnosticError
from typeast.workspace import inspect_pipeline

try:
    plan = inspect_pipeline("manuscript/main.md", explain="Table")
except DiagnosticError as error:
    for issue in (error, *error.related):
        print(issue.code, issue.path, issue.field)
    for warning in error.warnings:
        print(warning.code, warning.match)
    raise
else:
    print(plan["coverage"]["executed"], plan["coverage"]["planned"])
    for warning in plan["warnings"]:
        print(warning["code"], warning["match"])
```

### Extension options and document inputs

With `git-review` scheduled in `build.pre-publish`, pass `overrides={"params": {"hook": {"git-review": {"base": "HEAD~1"}}}}` to set a hook option. `input="git::HEAD"` selects the target. To omit the hook, use `skip_hooks={"git-review"}` and leave out its overrides. The input provider is independent of the publication queue. `inspect_extensions("inputs", name="git")` describes the provider.

Import `Metadata`, `CliOption`, `BuildInput` and `input_provider` from `typeast`. Parser, Renderer and lifecycle hook contexts expose `ctx.meta` for ordinary fields, `ctx.meta.param("key")` for private options and `ctx.meta.inject("key", default=None)` for inherited values. See [the extension guide](../extending/metadata-and-cli) for complete examples.

### Inspect input errors {#input-errors}

Catch `DiagnosticError` to identify the revision and file together. `error.input` is `None` for an ordinary working file. Read the [input fields](./build-report#input-diagnostics) directly or via `error.as_dict()`.

```python
from typeast import DiagnosticError
from typeast.workspace import parse

try:
    parse("manuscript/main.md", input="git::HEAD~1")
except DiagnosticError as error:
    source = error.input or {}
    revision = source.get("identity", source.get("selector"))
    print(source.get("provider"), revision, error.path, error.code)
    raise
```

For a failed `publish()`, `source.get("role") == "baseline"` identifies a Git review baseline. Use `error.stage`, `error.extension` and `error.match` to investigate the original failure. For a Renderer failure, `error.extension` contains its full identifier. Plugin loading and initialization failures chain the original exception in `error.__cause__`. For a Python syntax error, inspect `error.path`, `error.line` and `error.column`.

### Query the post-parse tree {#parsed-tree}

Use `typeast.workspace.parse()` to inspect exactly what the next stage receives. For example, run this in a generated manuscript workspace to find each heading’s source file.

```python
from typeast import read_source, toolkit
from typeast.workspace import parse

source = "manuscript/main.md"
tree = parse(source, overrides={"title": "Review"})
view = read_source(source, tree)

print(tree["meta"]["title"])
for heading in view.select("Header"):
    print(heading.path, toolkit.plain(heading.node["c"][2]))
```

- `tree["blocks"]` contains the assembled Pandoc nodes, including edits by `post-parse` hooks. `tree["pandoc-api-version"]` identifies the AST version. `tree["meta"]` holds Python values, so an ordinary title is a string.
- For the same entry path, `read_source(source, tree)` reuses the resolved root scope, including workspace defaults, the selected profile, overrides and hook edits. It reads neither the source file nor the YAML again. Each composed occurrence retains its source and local parameters. With `input="git::HEAD"`, paths refer to locations in the original workspace after the temporary snapshot closes.
- In `post-parse` or `pre-render`, use [`ctx.view`](../extending/lifecycle-and-hooks#phase-example) for the current `SourceView`. `ctx.view.select("Div.chapter")` returns nodes with scoped fields, so the callback can skip `read_source()`.
- A `LoadedSource` or explicit `engine=`, `profile=` or `overrides=` selects a separate root configuration for a static query. See [source parameters](#source-parameters) for scoped lookups.

When another tool needs a standard Pandoc document, run [`typeast parse manuscript/main.md -o output/main.ast.json`](./cli#parse-output) with an unused output path. It encodes document metadata as Pandoc `Meta*` values and omits Typeast controls and scope information. Direct `json.dumps(tree)` skips this conversion and loses in-memory associations.

### Save a parse result and resume rendering {#restore-parse}

To reuse work in the same process, pass `doc = parse(source)` directly to `render(doc)` or `render_bytes(doc)`. Each render gets a fresh copy, so transforms and deferred edits leave `doc` available for another run.

To cross a process boundary, serialize the document explicitly. Run this example from the root of a generated workspace.

```python
import json
from typeast.workspace import ParsedDocument, parse, render_bytes

doc = parse("manuscript/main.md")
payload = doc.to_json()
pandoc_tree = json.loads(payload)["pandoc"]

restored = ParsedDocument.from_json(payload, config="pyproject.toml")
data = render_bytes(restored)
```

`doc.to_json()` returns a JSON string. Write it as UTF-8 when saving a file. `ParsedDocument.from_json(data, *, config="pyproject.toml")` accepts text or bytes. Pass the trusted host TOML path when the current directory or configuration name differs. Source paths in the snapshot are relative to the workspace root. On Windows, serialization reports an error if a source is on another drive. Loading the JSON runs no plugins.

| JSON field | What it carries |
| --- | --- |
| `pandoc` | The complete standard document, identical to the [Pandoc JSON export](./cli#parse-output) for the same parse. IDs, classes, attributes, inline markup and blocks stay here. |
| `typeast` | Source paths, selected input, scope declarations, typed values, the build plan, plugin file declarations and resource fingerprints. Snapshot format `typeast.schema_version` is `5`. |

Only the `pandoc` member goes to Pandoc. Keep both members together for Typeast. Each Div has a scope slot in document order, including a null slot for a transparent Div. Repeated insertions have distinct slots. Editing or reordering the exported blocks independently can invalidate this correspondence. `json.dumps(doc)` omits the scope data.

`typeast.input` is always an object. For working files it is `{"provider":"filesystem","identity":null,"selector":null}`. `from_json()` restores data only. To render or fingerprint new references, the workspace reopens the provider with the saved selector and checks the identity if one was pinned. The provider supplies the configuration and resources again. The saved AST replaces the need to read the Markdown files, even if the directory has moved. Temporary roots stay out of the snapshot.

**Regenerating a snapshot after an upgrade**

If `ParsedDocument.from_json()` rejects an older snapshot, the `invalid_parsed_document` diagnostic for `typeast.schema_version` shows the expected and received versions. [Rebuild the snapshot from source](../contributing/design-principles#snapshot-lifecycle). Run `parse()` with the original source revision and build options. Reapply any in-memory AST edits, then save the string returned by `doc.to_json()` as UTF-8. Editing the version number alone cannot recreate missing fields or resource fingerprints.

**Editing a parsed document**

Change ordinary fields such as `doc["meta"]["title"]` and edit `doc["blocks"]` before saving or rendering. To repeat a block, append `copy.deepcopy(block)`. A shallow copy can still share inline nodes. Both `to_json()` and rendering report `ambiguous_node` at the source of the second occurrence if two positions share a content node. Equal text in independent nodes is fine.

LOAD freezes the selected profile, pending hook queues, output settings and explicit Renderer override keys. A snapshot stores them together in `typeast.plan`. The `build` field, when present in `doc["meta"]`, is a detached view of the remaining settings. Adding, deleting or editing those settings, even inside a queue, raises `frozen_entry_config` on save or render. Parse the source again to change the plan. For a different destination on one run, pass `render(doc, output="proof.docx")`.

**Check local resources**

`typeast.workspace.parse()` records SHA-256 fingerprints after `post-parse`, before the input closes. It covers local `Image` targets in rich metadata and body blocks, `docx.reference-doc`, `bibliography`, `csl` and `citation-abbreviations`. It skips hyperlinks, remote URLs, network shares and data URIs. It never guesses which plugin parameters name files. CLI `parse -o` exports the standard Pandoc AST. Builds from source skip fingerprinting.

For other local inputs, call [`ctx.resources.add(path, *, relative_to=None, field="resources")`](../extending/lifecycle-and-hooks#snapshot-dependencies) in `pre-parse`, a Parser or `post-parse`. In `post-parse`, `ctx.resources.add("values.csv", relative_to=hit.path, field="data_file")` declares a file beside the matched node’s source. `field` identifies the parameter to check if the declaration fails. Typeast records the path and fingerprints plugin inputs and AST references in one pass.

For local image targets and `file:` URIs, Typeast strips the query and fragment, then decodes the filename once. The `svg-rasterize` hook resolves relative targets against `ctx.resource_base`. Plain metadata paths such as `"base #1.docx"` and `"data%20set.bib"` are literal. See [Local file names](./docx-options#local-files).

Edit the in-memory document and then call `doc.to_json()`. The saved snapshot and the live document now share the same baseline.

| Edit | What happens on save |
| --- | --- |
| Keep, reorder or repeat a reference | Keep its original digest, even if the file changed on disk. |
| Remove the last AST reference | Keep the fingerprint if a plugin declared the file. Otherwise drop it without opening the file. |
| Add or replace a target | Capture the new file once. If it is unavailable, saving emits a Python warning and a later save retries. |

For example, changing `doc["meta"]["bibliography"]` from `"draft.bib"` to `"final.bib"` captures `final.bib` at save time. To accept new contents at an unchanged path, parse the source again. For a historical input, a new relative reference is read from the pinned revision. A provider that reopens a different input causes `input_mismatch`.

Each fingerprint has a lowercase hexadecimal `sha256` and a byte count `bytes`. The snapshot stores no file contents.

- `typeast.dependencies` lists the normalized, distinct paths that plugins explicitly declared. Declarations survive AST edits. Reparse to update them. Check this list before sharing a snapshot because it can contain absolute paths.
- `typeast.resources` maps normalized workspace-relative paths to fingerprints. After `ParsedDocument.from_json(data, config="copy/pyproject.toml")`, relative references follow the copy.
- `typeast.absolute_resources` maps stable IDs to fingerprints for absolute paths and local absolute `file:` URIs. These references keep pointing to the original files when the workspace moves. Each key is the lowercase hexadecimal SHA-256 of the normalized absolute path. Typeast uses `/` separators, lowercases the path on Windows and encodes it as UTF-8. The `sha256` in the value covers the file contents. An unavailable file keeps its key with a `null` value.

A path and its equivalent `file:` URI share an ID. Two distinct paths retain separate IDs even if their contents match. Reordering JSON object keys preserves these bindings. On restore, Typeast derives the IDs from the actual references. Missing or unexpected IDs give `invalid_parsed_document`.

`from_json()` validates records without opening resources. Before `pre-render`, `render(doc)` and `render_bytes(doc)` check current AST references and plugin declarations, reading each path once even when several references resolve to it. `resource_changed` includes `expected_sha256` and `actual_sha256`. A missing or unreadable file gives `resource_missing` or `resource_unreadable`. The check lets rendering proceed with the current files. A later Writer step may still require a missing file.

When you restore a local snapshot in another workspace, the DOCX Writer resolves relative paths from the relocated entry. For an entry at `manuscript/main.md` that refers to `../assets/plot.png`, `render_bytes(doc)` can run with the required configuration, plugins and `assets/plot.png` even if `manuscript/` is absent. Pandoc runs in a private temporary directory. The Writer does not create the missing directory. A `pre-render` hook can still parse in-memory Markdown and HTML fragments with `typeast.builtins.parse_markdown(text, ctx.resource_base)`.

Plugins manage [temporary resources](../contributing/design-principles#temporary-resources). Prefer relative references for files needed after parsing. If a plugin generates a file in `pre-render`, keep it available until the Writer finishes reading it.

**Resuming a build**

- Set `profile`, `overrides`, `input` and `skip_hooks` when parsing. Pass only `progress` and, for file rendering, `output` when resuming. `publish` takes a source path and runs its full lifecycle.
- INIT reopens the input and loads extensions from the host workspace. RENDER rebuilds scope indexes and binds the saved hook names. It starts with `pre-render` and finishes with `post-render`. LOAD, source composition and `post-parse` do not run again.
- Keep the same plugins, options, resources and tool versions for equivalent results. A snapshot contains no images, style templates, plugin code or live Python objects. Git inputs reopen the resolved commit even if `HEAD` moves. Working files such as images remain live. DOCX package timestamps can vary.
- On resume, a different input identity gives `input_mismatch`. Applying load options again gives `invalid_parsed_options`. Restore the object with `ParsedDocument.from_json()` before rendering. Passing a plain dictionary or publishing a parsed document gives `invalid_parsed_document`.
- Restore trusted data only. A result may contain private parameters and reference local resources. The receiver supplies the host configuration. Unsupported snapshot schemas or non-JSON values produce a structured diagnostic. A standard Pandoc file alone cannot resume a build.

See [cross-phase plugin data](../contributing/design-principles#phase-data) and the [hook example](../extending/lifecycle-and-hooks#phase-example).

### Parse an entry with workspace settings {#workspace-parse}

Run this example at the root of a workspace with a `draft` profile. `WorkspaceEngine.parse()` returns Pandoc JSON before AST hooks. The workspace function `typeast.workspace.parse()` returns the scoped tree after `post-parse` and parameter checks. `inspect_pipeline()` additionally previews the rule matches and returns a plan.

```python
from pathlib import Path

from typeast.workspace import WorkspaceEngine, inspect_pipeline

source = Path("manuscript/main.md").resolve()
engine = WorkspaceEngine(Path.cwd(), source)
options = {"build": {"read-only": False}, "title": "Review copy"}
tree = engine.parse(source, profile="draft", overrides=options)
print(tree["blocks"])

assert engine.effective_profile == "draft"
plan = inspect_pipeline(source, profile="draft", overrides=options)
assert plan["profile"] == "draft"
assert plan["output_read_only"] is False
```

Pass nested dictionaries to `overrides`. The API uses the same [precedence](../guide/workspace-and-config#entry-overrides) as `--set`. An explicit `profile=` takes priority over `build.profile`. Omitting `profile=` or passing `None` uses `engine.build_profile` when set, then the configured selection. `engine.effective_profile` reports the current selection or `None`.

Pass `include` in `overrides` to use a [package preset](../guide/workspace-and-config#package-presets) for one run. Workspace functions load the enabled plugins. A standalone `Template.load(path)` can read local files and YAML shipped with `typeast`.

```python
plan = inspect_pipeline(
    source,
    overrides={"include": "typeast::presets/review.yml::profiles.review"},
    profile="review",
)
print(plan["queues"]["pre-publish"])
```

Pass a name or a selector function to `profile=`. After merging profile definitions from defaults, YAML includes, the entry and `overrides`, the engine calls the selector once with a `frozenset[str]` of available names. A returned name must exist. Returning `None` forces base settings even when `build.profile` specifies a default. All other overrides still apply.

```python
from typeast.workspace import render_bytes

data = render_bytes(source, profile=lambda names: "draft" if "draft" in names else None)
```

`RenderEngine.parse()`, `RenderEngine.render()` and `render_docx()` accept `profile=` and `overrides=` for a single call. [`engine.parse()` returns the AST](../extending/architecture#parser-output) before any AST hook. Its optional `source_base=` sets the base for `typeast.context.source` in entry metadata and defaults to the entry directory.

## Standalone rendering (`typeast`) {#standalone-engine}

To render a file without a workspace, pass it to `render_docx()`. The default `RenderEngine` reads the entry and its includes without looking for a workspace `pyproject.toml`. It [checks the DOCX package](../extending/word-and-postprocess#docx-integrity) before returning bytes. For workspace defaults, local plugins or `post-render` hooks, use `typeast.workspace.render_bytes()` or `typeast render`.

```python
from pathlib import Path
from typeast import RenderEngine, render_docx

engine = RenderEngine()
output = Path("example.docx")
data = render_docx("note.md", engine=engine, output_dir=output.parent)
with output.open("xb") as stream:
    stream.write(data)
```

Workspace plugins are declared in [`pyproject.toml`](../guide/workspace-and-config#local-plugins). For standalone Python use, pass decorated functions to the constructor or call `engine.register(...)`.

- `RenderEngine(*handlers, progress=None, parameter_loader=None)` loads the built-in parser, rules and rendering hooks before registering your callbacks.
- `RenderPipeline(*handlers, progress=None, default_parser=None, parameter_loader=None)` starts with an empty registry. Import either class from `typeast`.
- **`render_docx(source, *, engine=None, output_dir=None, overrides=None, profile=None)`** — renders DOCX bytes and rebases local attachment links relative to `output_dir` (defaults to the entry directory).
- `engine.trace` exposes `.parsers`, `.hooks`, `.rules` and `.layouts`. Rule records follow execution order. Layout records cover physical sections. The [build report](./build-report) groups execution records into `renderer.transform`, `renderer.write` and `renderer.layout`.
- **`engine.active_style_sets`** — list of active style set names after resolution.
- `engine.parse(source)` returns the assembled Pandoc AST before AST hooks. `engine.render(source)` returns the transformed AST. Call `render_docx(...)` to execute native Write and Layout callbacks.

If you omit `engine`, `render_docx()` creates a `RenderEngine`. If you supply a `RenderPipeline`, it uses exactly that pipeline, including its parser and registered rules. The Writer receives the parsed document and that pipeline. It never installs defaults.

### Create a document from native blocks {#parser-document}

In a `@parser` callback, `ctx.document(blocks=(), *, meta=None)` creates a document from Pandoc blocks. This parser preserves each nonempty line as a literal code block.

```python
from typeast import ParserContext, parser

@parser("literal-lines")
def literal_lines(ctx: ParserContext) -> dict[str, object]:
    blocks = [
        {"t": "CodeBlock", "c": [["", [], []], line]}
        for line in ctx.template.body.splitlines() if line.strip()
    ]
    return ctx.document(blocks=blocks, meta={"title": {"t": "MetaString", "c": "Log"}})
```

`ctx.document()` returns an empty document. Each call creates a fresh version list, block list and metadata dictionary. The supplied nodes keep their identity, so create separate nodes for repeated content. Use tagged Pandoc metadata. The normal [metadata merge rules](../extending/lifecycle-and-hooks#parser-metadata) and parser result validation still apply.

During one entry parse, `ctx.document()` reuses the first `pandoc-api-version` supplied by a reader or a validated parser result. The pipeline keeps an independent copy. Editing a returned version list cannot change it. The next entry parse starts fresh.

Parser results must agree on the first two version numbers. For example, `[1, 23]` and `[1, 23, 1]` are compatible. Combining either with `[1, 22, 2, 1]` stops PARSE with `invalid_parser_result`. The diagnostic identifies the parser, source path, `pandoc-api-version` field and both versions. When a Markdown read reveals a conflict with a custom parser, the diagnostic points to the custom result regardless of read order. Typeast preserves compatible versions and does not convert older ASTs.

`ctx.document()` collects `blocks` first, so a generator that calls `ctx.parse(child)` can supply the version too. If the version is still unknown, the pipeline probes the active Pandoc once with an empty native block list. The helper itself does not parse Markdown. When every parser returns complete Pandoc JSON directly, Typeast checks those versions against each other without launching Pandoc to check the local installation.

### Run Pandoc in a plugin {#pandoc}

`pandoc(args, source_dir, data=None, *, fail_on_warnings=True) -> bytes` runs the same Pandoc executable as the engine. Pass each flag and file path as a separate argument. The process runs in `source_dir`, reads optional bytes from `data` on stdin and returns stdout as bytes. This example converts a BibLaTeX entry to CSL JSON.

```python
import json
from pathlib import Path
from typeast import pandoc, toolkit

bib = b"@article{sample, title={A sample}, author={Sample, Writer}, date={2020}}"
references = json.loads(pandoc(["-f", "biblatex", "-t", "csljson"], Path.cwd(), bib))
assert references[0]["id"] == "sample"
reference_meta = toolkit.to_meta(references)
```

For citation processing on standard Pandoc JSON, put `reference_meta` in `meta["references"]` and pass the UTF-8 encoded JSON document to Pandoc with `["-f", "json", "-t", "json", "--citeproc"]`. In a Typeast `post-parse` hook, assign the Python list `references` directly to `ctx.ast["meta"]["references"]`. For a Markdown fragment, use `typeast.builtins.parse_markdown`.

Pandoc warnings fail the command by default. Pass `fail_on_warnings=False` to allow warnings. A nonzero exit raises `ValueError` with Pandoc's stderr. Typeast decodes each line as UTF-8 first and uses the system encoding only if UTF-8 decoding fails. When the same bytes are valid in both encodings, UTF-8 takes precedence, so a filename written in a Windows code page may still appear incorrectly. A missing executable produces the `pandoc_unavailable` diagnostic.

The DOCX Writer reports conversion failures as `DiagnosticError` with `code == "pandoc_conversion_failed"`, `stage == "writer"` and, when available, `pandoc_event`. `path` points to the chapter when known, otherwise to the entry. Additional failures appear in `error.related`. See [Writer diagnostics](./build-report#writer-events).

### Load parameters without parsing the body {#source-parameters}

Use `ParameterLoader` for checks that only need configuration. It reads the file and resolves YAML without starting Pandoc, importing workspace plugins or running build callbacks. This example runs in the default `manuscript` starter.

```python
from typeast import ParameterLoader, RenderEngine

loader = ParameterLoader(defaults="manuscript/defaults.yml")
source = loader.load("manuscript/main.md", overrides={"title": "Preview"})
print("title" in source.declared, source.params["title"])

child = loader.load_child("manuscript/chapters/overview.md", profile=source.profile)
engine = RenderEngine(parameter_loader=loader)
engine.validate_parameters(source)
engine.validate_parameters(child)
```

The example prints `False Preview`. A checker can forbid a field in the source file while allowing the same field in shared defaults. A `LoadedSource` keeps these values separate.

| Attribute | Meaning |
| --- | --- |
| `declared` | The file's own YAML mapping, including explicit `include`, `parser` and `profiles` declarations. It excludes the contents of included files and runtime values. An absent header gives `{}`. |
| `params` | Effective fields after [configuration merging](../guide/workspace-and-config#configuration-precedence). Includes, profile definitions, `build.profile` and parser selection have been consumed. The parser may fill missing content fields later. |
| `path`, `body` | Absolute path to the actual file and the remaining text after front matter. A local `typeast.context.source` affects the scope path when querying the tree. |
| `profile`, `parser` | Selected profile and explicitly requested parser. Either may be `None`. The pipeline chooses its default parser and checks registration during a build. |
| `identifier` | Optional identifier supplied by a generated `Template`. |

`ParameterLoader(*, defaults=None, entry=None, packages=None, profile=None)` can be shared by `RenderEngine`, `RenderPipeline` and a custom workspace. The configured loader is available as `engine.parameter_loader`. The standard workspace supplies its own defaults path, selected entry and enabled plugin packages.

- `load(path_or_template, *, profile=None, overrides=None)` treats the source as an independent entry. A per-call profile takes precedence over the loader's profile. Both accept a name or selector. Without either, `build.profile` applies. Overrides win after profile selection.
- `defaults` accepts a YAML file or a mapping. Relative includes in the file use its directory. Includes in a mapping use the entry directory. A top-level parser in defaults cannot choose the parser. A selected profile can.
- For a batch check, `ParameterLoader()` uses each file's own configuration. With `defaults`, every independent entry gets those defaults unless `entry` restricts them to one path. There is no implicit first file.
- `load_child(path_or_template, profile=source.profile)` applies only the matching local profile. It ignores entry defaults and the child's build queue. Pass the selected name or `None` for base values. A child never runs the profile selector again.
- `packages` maps enabled package names to Python modules for [YAML presets](../guide/workspace-and-config#package-presets). The built-in `typeast` package is always available.
- When reading `defaults.yml` or a nested include fails, `DiagnosticError.path` identifies the file or package resource. For a missing target, check the referring file and the `include` or `include[i]` field. Checks that run after merging report the current source file.
- `Template.load(path)` reads front matter and expands includes. Pass that template to `load` to apply defaults, profiles and overrides without rereading its file. For a generated `Template`, its input fields and explicit parser form the declaration.

### Validate resolved parameters {#validate-parameters}

`engine.validate_parameters(source)` accepts a `LoadedSource`. It returns `None` on success and raises `DiagnosticError` on failure. It reads no source files and starts no Pandoc process. It leaves the selected profile, queues and build state untouched.

A static check selects no input provider. A workspace build adds `input` to the same diagnostic. The default `filesystem` keeps the original file path, field and error code.

- `RenderPipeline` checks an explicit parser, the parse and `pre-render` queues, [DOCX option names and simple values](./docx-options), and [registered parameter checks](../extending/lifecycle-and-hooks#parameter-checks). A registered Layout can declare additional `docx_keys`. The Writer checks the keys against the actual final matches.
- `RenderEngine` installs the built-in checks for page numbering and header options. Use `WorkspaceEngine` with its own `engine.parameter_loader` to include workspace plugins, output settings and the remaining queues.
- `engine.validate_parameters(path, params)` checks one resolved declaration from `view.parameters`. It uses that path directly and skips parser and queue selection. A bare path needs loading first.

All three build commands validate the entry and each composed source occurrence after `post-parse`. If `pre-render` adds or replaces a source, changes its path or edits its parameters, Typeast validates the affected occurrences again before Transform. Unchanged occurrences skip this second check.

### Find nodes and their source files {#read-source}

Continue with `source` from the example above. `read_source(source)` reuses the configuration of a `LoadedSource`. Supply `engine`, `profile` or `overrides` only when reading a path or a `Template`. If you already have a Pandoc document, `read_source(source, tree)` skips body parsing too.

```python
from typeast import read_source

view = read_source(source)
for hit in view.select("Image, Link"):
    target = hit.node["c"][2][0]
    chapter = hit.closest("Div.chapter")
    print(hit.path, target, chapter.meta.get("label") if chapter else None)

entry, *local = view.parameters
```

- `view.tree` is the Pandoc document. Pass an existing tree to skip Pandoc entirely. The reader uses the template for entry fields and leaves both inputs untouched.
- `view.select(selector)` returns a list of `SourceMatch` objects in document order. It uses the [same selectors](../extending/renderer) as `typeast.select(view.tree, selector)`. `:root` matches the document. `*` matches its content nodes. A node matching multiple branches appears once.
- `hit.closest(selector)` tests the current node first and walks up to the nearest matching ancestor. It returns a `SourceMatch` or `None`. For example, `hit.closest("Div.chapter")` finds the chapter containing a link. The result’s `path`, `meta` and `meta_for(...)` belong to the matched occurrence. The lookup reuses the ancestor chain without scanning the document again.
- `hit.node` is the original node. `hit.path` is the absolute source path for its scope, including a local `typeast.context.source`. An ordinary Div with only an ID or classes keeps the enclosing scope. Treat the tree as read-only and read it again after edits.
- `hit.meta` exposes ordinary fields and `hit.meta.inject("theme.ink", default=None)` reads inherited values. For a specific rule, `hit.meta_for("transform", "note").param("level")` applies the same namespace defaults and local overrides as the rule. This lookup neither checks registration nor predicts whether a rule will run.
- `view.parameters` returns a tuple of independent `(Path, dict)` pairs in document order. The entry comes first, followed by local declarations, including repeated insertions. Only the entry and declaring scopes are stored alongside the tree. Further queries reuse both without reloading YAML, parsing the body or creating a render index.

For a path or template, call `read_source(source, tree=None, *, engine=None, profile=None, overrides=None)`. Passing `engine` uses `engine.parameter_loader` without changing the build state or trace. When `tree` is omitted, the built-in Markdown reader parses the body once, including supported HTML, without dispatching registered parsers, hooks or rules. A leading `typeast-params` block remains a `CodeBlock` and front matter `classes` do not add a wrapper. A `.compose` link stays a link. Its target is relative to the file containing the link, even if `typeast.context.source` changes `hit.path`.

For a composed document, [query the post-parse tree](#parsed-tree). To inspect the tree before AST hooks, call `engine.parse(source.path, ...)` with the same profile and overrides, then pass the tree and the corresponding `LoadedSource` to `read_source(source, tree)`. Each insertion has its own scope. In a hand-built AST, use `deepcopy` for another occurrence of a Div that declares parameters. Reusing the same object raises `ambiguous_node`.

A malformed declaration raises `DiagnosticError`. For example, if a Div in `main.md` sets `typeast.context.source` to `parts/one.md` and an inner Div repeats an attribute in its YAML block, both paths report `invalid_params` with `field="typeast-params"` and the absolute path to `parts/one.md`. A build can add the name and stage of the active extension. Parsers and hooks can also introduce or change declarations during a build.

### Defaults for a standalone pipeline {#pipeline-defaults}

`RenderEngine` defaults to `composable-markdown`. To use only this parser, import `composable_markdown` from `typeast.builtins` and construct `RenderPipeline(composable_markdown)`. The [selector rules](../extending/renderer) are opt-in on a bare pipeline.

The next example uses the fragment reader in a custom parser, removes drafts and collects heading nodes and their payloads.

```python
from typeast import ParserContext, RenderPipeline, TransformContext, nodes, parser, renderer, select
from typeast.builtins import parse_markdown

@parser("source")
def source(ctx: ParserContext) -> dict[str, object]:
    return parse_markdown(ctx.template.body, ctx.template.path.parent)

@renderer.transform("Div.draft")
def omit_drafts(ctx: TransformContext) -> list[dict[str, object]]:
    return []

engine = RenderPipeline(source, omit_drafts, default_parser="source")
tree = engine.render("note.md")
headers = select(tree, "Header")
payloads = list(nodes(tree, "Header"))
```

A single registered parser is the implicit default. With multiple parsers, set `default_parser` or select one in the template. Nodes that match no rule pass through to Pandoc.

`typeast.nodes(tree, kind)` yields each matching node's `c` value in document order. A tag without `c`, such as `Space`, `SoftBreak` or `HorizontalRule`, yields one `None` per occurrence. For example, `sum(1 for _ in nodes(tree, "Space"))` counts space nodes.

## Extension decorators & types (`typeast`) {#decorators}

Import `renderer` and `hook` from `typeast`. Both are stateless objects that group decorators. Each pipeline owns its registrations.

| Purpose | Decorators |
| --- | --- |
| Match nodes and sections | `@renderer.transform`, `@renderer.write`, `@renderer.layout` |
| Run before or after parsing | `@hook.pre_parse`, `@hook.post_parse` |
| Run before or after rendering | `@hook.pre_render`, `@hook.post_render` |
| Run before or after publication | `@hook.pre_publish`, `@hook.post_publish` |
| Parse the selected source into a Pandoc AST | `@parser` |
| Open a set of files for a workspace build | [`@input_provider`](../extending/metadata-and-cli#input-providers) |

Import `BuildInput`, `input_provider` and `PrePublishContext` from `typeast`. Only `WorkspaceEngine` accepts input providers. For standalone rendering, pass the selected source directly to `RenderEngine` or `RenderPipeline`.

Each decorator returns the original callable, including a [compiled callback](../extending/lifecycle-and-hooks#compiled-plugins). The object must accept declaration attributes and can declare only one extension. Decorate methods in the class body and register the bound methods on the instance. Pass `name=` for Renderer callbacks without `__name__`. When a signature is unavailable, `inspect --json` reports `null` for `detail.signature` on named lookup.

Registering the same Renderer callback twice in one pipeline adds it once. Repeated lookups of the same bound method on one instance count as one callback. Distinct callable objects retain their own registrations even if they compare equal. They still need distinct names within a stage.

The rule below counts paragraphs in each note. The hook measures the complete DOCX once per queued invocation.

```python
from typeast import PostRenderContext, TransformContext, hook, renderer


@renderer.transform("Div.note", name="count-paragraphs")
def count_paragraphs(ctx: TransformContext) -> None:
    ctx.report["paragraphs"] = len(ctx.select("Para"))


@hook.post_render("measure-docx")
def measure_docx(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

In `Plugin.install(engine)`, call `engine.register(count_paragraphs, measure_docx)`. The selector activates the rule. To run the hook, put `post-render: [measure-docx]` under `build`. Its settings belong in `params.hook.measure-docx`. Options for the rule belong in `params.transform.count-paragraphs`. These keys follow the stage and extension names.

### Other public types and functions

- **Options and styles** `CliOption`, `Metadata`, `BuildInput`, `StyleSpec`, `StyleSet`, `LayoutTarget`
- **Contexts and results** `Template`, `LoadedSource`, `SourceView`, `SourceMatch`, `ParserContext`, `TransformContext`, `WriteContext`, `LayoutContext`, `PreParseContext`, `PostParseContext`, `PreRenderContext`, `PostRenderContext`, `PrePublishContext`, `PostPublishContext`, `PostPublishResult`, `DiagnosticError`, `ProgressEvent`
- **Engine and helpers** `RenderEngine`, `RenderPipeline`, `render_docx`, `ParameterLoader`, `read_source`, `select`, `nodes`, `pandoc`, `toolkit`
- **Built-in helpers** from `typeast.builtins` include `composable_markdown`, `parse_markdown(text, directory, *, fail_on_warnings=True)`, `assemble(ctx, children)` and `compare_docx(baseline, target, *, base_label="baseline", deletions="comments")`.
- **Word layout** callbacks can return `AppliedWordLayout(data)` from `typeast.workspace`.

### Type checking a plugin {#extension-typing}

The Typeast wheel includes `py.typed`. Select the Python environment that contains Typeast in your editor. Annotate `ctx` with the matching context class to get completions for its methods. Decorators preserve the signatures of functions and bound methods. Existing unannotated callbacks work as before.

This example marks each chapter on exit and exports the table count. Use `.chapter` alone here so the built-in `.section` rule does not mark the same node twice.

```python
from typeast import TransformContext, renderer


@renderer.transform("Div.chapter", when="leave")
def finish_chapter(ctx: TransformContext) -> None:
    ctx.section.mark(page_break="before")
    ctx.section.export("table-count", len(ctx.select("Table")))
```

Save the example as `renderer.py`. If mypy is installed in that environment, run `python -m mypy --strict renderer.py`. For example, changing `"leave"` to `"exit"` produces a type error before a build. Python callers still receive the same runtime validation. `typeast parse` checks the manuscript and its settings independently of Python type checking.

| Option | Values accepted by the type hint | Default |
| --- | --- | --- |
| `renderer.transform(when=...)` | `"enter"`, `"leave"` | `"enter"` |
| `ctx.section.mark(page_break=...)` | `"none"`, `"before"`, `"after"`, `"all"` | `"none"` |
| `StyleSpec(kind=...)` | `"paragraph"`, `"character"`, `"table"`, `None` | `None` |
| `hit.meta_for(stage, name)` | `"parser"`, `"transform"`, `"write"`, `"layout"`, `"hook"` | Required |
| `compare_docx(deletions=...)` | `"comments"`, `"strike"` | `"comments"` |

These fixed strings use `Literal`. Keep using ordinary strings for [selectors and rule keys](../extending/renderer#transform). Layouts can use `LayoutTarget` or custom dotted write targets. Values read from the Pandoc tree, metadata and plugin state can vary by document. Check their shape in the plugin before using them.

## Plugin helpers {#toolkit}

Import the stateless `toolkit` object from `typeast`. It works in callbacks, tests and standalone checks. Use `ctx.meta` to resolve a value, then choose the check appropriate for the plugin. This Transform records a short preview when `params.transform.note.preview` is true.

```python
from typeast import TransformContext, renderer, toolkit


@renderer.transform("Div.note", name="note")
def note(ctx: TransformContext) -> None:
    label = toolkit.text(ctx.meta.param("label", "Note"), "note.label", nonempty=True)
    enabled = toolkit.bool(ctx.meta.param("preview", False), "note.preview")
    if enabled:
        ctx.report["label"] = label.strip()
        ctx.report["preview"] = toolkit.plain(ctx.node)[:80]
```

The four validators raise `ValueError` with the supplied field name. For instance, `toolkit.bool("false", "note.preview")` rejects a string. Use the YAML boolean `false`. Use `toolkit.text` for a label and `toolkit.plain` for text inside Pandoc markup.

| Call | Result |
| --- | --- |
| `toolkit.bool(value, where)` | Requires a boolean. Integers and strings fail validation. |
| `toolkit.text(value, where, *, nonempty=False)` | Converts a string or number to text. With `nonempty=True`, rejects whitespace-only text. The result preserves whitespace. |
| `toolkit.mapping(value, where, keys=None)` | Requires a dictionary. Pass allowed keys to reject unknown options. |
| `toolkit.list(value, where)` | Requires a list. Check its elements separately. |
| `toolkit.merge_metadata(defaults, overrides)` | Merges nested dictionaries using Typeast’s metadata rules, including alternative style units. Lists and scalars replace earlier values. |
| `toolkit.to_meta(value, *, native=None)` | Encodes a Python value as Pandoc metadata. Numbers become text. Supply the original node as `native` to retain unchanged rich text. |
| `toolkit.from_meta(node)` | Decodes a Pandoc metadata node to Python values, flattening formatted text. |
| `toolkit.plain(node)` | Extracts plain text from Pandoc nodes or lists without changing the tree. |
| `toolkit.resource_path(ctx.path, "images/plot.png")` | Pass `ctx.path` in a Renderer, `ctx.template.path` in a Parser and `__file__` for plugin assets. In an AST hook, use `toolkit.resource_path(hit.path, "images/plot.png")` for a file beside a matched source or [`ctx.resource_base / "images/plot.png"`](../extending/lifecycle-and-hooks#resource-paths) for the entry directory. |
| `toolkit.image_target(path)` | Encodes an absolute local path for a Pandoc `Image` target. |

Use `from typeast import nodes, select` to query an AST and `from typeast import pandoc` to [invoke Pandoc](#pandoc).

## Progress callbacks & logging

`parse`, `render`, `publish`, `render_bytes` and `RenderEngine` accept a synchronous `progress` callback. A function such as `messages.append` receives only strings. Each extension can use `ctx.log`, a standard `logging.Logger` that forwards formatted messages without changing the root logger.

`ctx.warn(code, message, *, path=None, field=None, hint=None, line=None, column=None) -> None` reports a [recoverable issue](../extending/lifecycle-and-hooks#callback-warnings). Use nonempty strings for `code` and `message`. Optional `field` and `hint` are strings. `line` and `column` are positive integers starting at 1. Supply a `str` or `Path` to identify a particular file.

Contexts default to the source template for a Parser or `pre-parse`, the matched source for Renderer rules, the published DOCX for `post-publish` and the entry for other hooks. The workspace maps temporary paths to the selected input. A deferred warning has `stage="defer"` and keeps the registering Transform’s `origin`.

To collect structured events as well, implement `on_progress_event` on the callable. This works independently of the CLI display.

```python
import sys

from typeast import ProgressEvent
from typeast.workspace import publish


class BuildLog:
    def __call__(self, message: str):
        print(message, file=sys.stderr)

    def on_progress_event(self, event: ProgressEvent):
        if event.kind == "hook" and event.status == "completed":
            print(event.queue, event.name, event.elapsed, file=sys.stderr)
        elif event.kind in ("stage-end", "build"):
            print(event.name, event.status, event.elapsed, file=sys.stderr)


publish("manuscript/main.md", progress=BuildLog())
```

Each `ProgressEvent` has a `kind` and `name`. A workspace build emits `stage` transitions, a `profile` event for a named selection, `template` loads, `hook` calls, `work` counts, `warning` messages and `output` paths as applicable. Hook events include `queue` and `status` (`running`, `completed` or `failed`). The final event for each hook includes `elapsed` in seconds.

When `event.kind == "warning"`, check `event.diagnostic`. Structured warnings from `ctx.warn()` or the [Writer](./docx-options#picture-warnings) carry the same fields as the [build report](./build-report). Ordinary `ctx.log.warning()` events have `diagnostic=None`. Without a progress callback a structured warning emits a Python `UserWarning`. Each build starts with a fresh `engine.trace.warnings` list.

If `publish()` saves a numbered copy, `output_renamed` carries the requested `path` and the saved `actual_path`. The event follows the DOCX and report output events. A Python warning filter cannot interrupt this committed rename. If updating the report fails after a `post-publish` error, Typeast raises the original `DiagnosticError`. Its `related` tuple includes the report’s `io_error` or `validation_error`.

The workspace emits `stage` when each stage starts and `stage-end` when it completes or fails. Each pair shares a `name`, such as `RENDER`. The end event carries `status` and `elapsed` in seconds, matching `stage_timings_seconds` when a report is written. Nested renders keep their stage events local. Standalone engine calls emit extension progress without workspace stages.

When `publish` writes the final [build report](./build-report), it emits a `build` event named `publish`. Its `status` is `completed` or `failed` and its `elapsed` matches the report's `elapsed_seconds`, including the last attempted post-publication action. An error before publication leaves the previous report intact and emits no `build` event. Render-only calls also skip this event.

In a `post-parse` or `pre-render` hook, call `ctx.advance("Figures", current, total, path=path)` to report a known amount of work. Use the number of completed items for `current`, starting at zero and ending at `total`. The optional `path` identifies the item being processed.
