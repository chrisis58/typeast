# Typeast CLI

**English** · [简体中文](CLI.zh-CN.md) · [Documentation Site](https://chrisis58.github.io/typeast/reference/cli)

`typeast`, `python -m typeast` and `python -m typeast.workspace` expose the same workspace commands. DOCX generation requires Pandoc. Word field updates and pagination also need desktop Word on Windows and the Python dependencies in `typeast[word]`.

## Commands

| Command | Scope | Result |
| --- | --- | --- |
| `typeast init [PROJECT_SLUG]` | Bundled workspace starter | Creates a standalone workspace interactively or non-interactively (`--starter`, `--lang`, `--output-dir`, `--no-input`, `--overwrite`, `--json`) |
| `typeast inspect` | Registered extensions | Tables of parsers, renderers, aliases, layouts, hooks and style sets |
| `typeast inspect parsers [NAME]`, `renderers [NAME]`, `layouts [NAME]` or `hooks [NAME]` | One category or item | Summaries or full details |
| `typeast inspect styles [NAME]` | Named style sets | Counts and users, or style keys and definitions |
| `typeast inspect pipeline entry.md` | Publication preflight through `post-parse` | Effective queues, part sources and planned output |
| `typeast check entry.md` | Through `post-parse`, including workspace AST preparation | Diagnostics for assembly, registered renderers and effective queues |
| `typeast render entry.md` | Through `post-render` | Intermediate DOCX for content and layout checks |
| `typeast publish entry.md` | Full build, including `pre-publish` and `post-publish` | DOCX, matching `.build.json` and queued actions |
| `typeast verify file.docx` | Configured `validator` | Checks and artifacts for an existing DOCX |
| `typeast clean` | Workspace `output-dir` | Removes build artifacts and empty subdirectories, preserving the root |

`check`, `render` and `publish` stop at different stages of the [rendering pipeline](src/typeast/README.md#rendering-pipeline). `verify` and `clean` run independently.

## Workspaces, profiles and output

Create `workspace.yml` at the workspace root and set the source and output directories.

```yaml
source-root: .
output-dir: output
```

| Option | Commands | Behavior |
| --- | --- | --- |
| `--config file.yml` | All | Select the configuration. By default, search upwards for `workspace.yml` from the input file, or from the current directory for `clean` and extension catalogs. Resolve configured directories relative to the configuration file |
| `--profile NAME` | `inspect pipeline`, `check`, `render`, `publish` | Apply named overrides to front matter, queues and output settings. Child templates and embedded renderers can override local parameters and subtree `provide` using the same name. Only the entry selects queues. A configured `draft` profile might clear the pre-publication queue |
| `-o file.docx` or `--output file.docx` | `inspect pipeline`, `render`, `publish` | Override the template and profile output path |
| `--quiet` | `publish`, `verify` | Suppress stderr progress and waiting messages. Results and errors remain visible |

By default, `render` and `publish` retain the entry's directory relative to `source-root`. Set `build.output-subdir` and `build.output-filename` to customize the path. The default destinations are `<output-dir>/intermediate/` for rendering and `<output-dir>/` for publication. Use `build.read-only: false` to make the normally read-only DOCX editable.

Typeast recalculates local attachment links relative to each DOCX destination, including `-o` and `--keep-intermediate`. Attachments stay in place.

`render` requires an unused path. `publish` can replace an existing result and chooses a numbered filename when the destination is busy or reserved by another publisher. The terminal and report show the actual path. See [Build settings](src/typeast/README.md#build-settings).

## Extension discovery and pipeline inspection

```text
typeast inspect
typeast inspect --builtins --json
typeast inspect parsers
typeast inspect parsers composable-markdown --json
typeast inspect renderers
typeast inspect renderers markdown --json
typeast inspect layouts page-layout --json
typeast inspect hooks
typeast inspect hooks --config workspace.yml --json
typeast inspect hooks word-update
typeast inspect styles
typeast inspect pipeline layout.md --profile draft --json
typeast check layout.md --profile draft --json
```

Named help defaults to English. Use `typeast inspect renderers markdown --lang zh-CN` for Simplified Chinese. The shorthand `zh` also works. Place `--lang` after `inspect` or on the category command. In Python, call `inspect_extensions("renderers", name="markdown", lang="zh-CN")`. Typeast looks for a sibling `*.zh-CN.md` and falls back to the declared resource. This setting affects only documentation. Commands, field names and builds stay the same.

The combined catalog and individual tables use the same headers. Text is left-aligned and counts are right-aligned.

| Category | Columns | How to read them |
| --- | --- | --- |
| `parsers` | `PARSER`, `SUMMARY` | Default `markdown` or `composable-markdown` for link lists |
| `layouts` | `LAYOUT`, `SUMMARY` | Named queries include `writes`, style dependencies and help |
| `renderers` | `RENDERER`, `SUMMARY` | Aliases show their target, e.g. `note -> markdown` |
| `hooks` | `STAGE`, `HOOK`, `SUMMARY` | Callbacks by stage |
| `styles` | `STYLE SET`, `STYLES`, `RENDERERS` | Style count and associated renderers or `global`. Layout dependencies add `LAYOUTS` |

Here `example.body` contains ten styles for two renderers. `example.shared` applies globally. Run `typeast inspect styles example.shared` to see its explicit associations.

```text
STYLE SET       STYLES  RENDERERS
example.body        10  appendix, chapter
example.shared       3  global
```

A summary comes from the declaration or the first line of the callback docstring. Missing summaries appear as `-` in the terminal and an empty string in JSON. Use `--json` for scripts.

Named queries show the implementation, signature and full help. Only these queries read bundled Markdown. Without `docs` they use the callback docstring. Try `typeast inspect parsers composable-markdown` for an assembly example. Hook details also show capabilities such as Word and layout requirements for `word-update`.

By default, catalogs load the current workspace plugins and use only built-ins if no `workspace.yml` exists. Choose either `--builtins` to skip the workspace or `--config` to specify a file. Missing explicit files, invalid settings and plugin failures raise errors. Catalogs import plugins, invoke factories and register handlers without a template. Use trusted workspaces only.

- `inspect --json` returns compact `parsers`, `renderers`, `aliases`, `layouts`, `styles` and `hooks` arrays. Items have `name` and `summary`. Aliases include `target` and `parser`. Hooks include `stage`.
- Category queries such as `inspect renderers --json` include `summary`, `docs` and registration data. Renderers expose `section`, `page_break` and `styles` dependencies. Aliases identify their `target` and `parser`. Lists skip help bodies and temporary low-level `--extension` files.
- Named queries return `detail`. Its `kind` can be `parser`, `renderer`, `alias`, `layout` or `hook`. `detail.docs` is the selected package reference or `null`. `detail.documentation` contains Markdown, a docstring or an empty string. An alias's `target_renderer` contains registration data. Query the target separately for help.
- `inspect styles --json` lists `name`, `summary`, `global_scope`, `renderers` and `keys`, plus `layouts` when referenced. Renderer associations include declared and manual links and survive global activation. `inspect styles NAME --json` gives the type, display name and options by Word style key in `detail.styles`. Entry YAML overrides apply at build time.
- `hooks` lists registered callbacks by `stage` with `requires_word`, `layout` and `read_only`. The entry decides which run.

For example, `typeast inspect parsers composable-markdown --builtins --json` returns `typeast::docs/compose.md` in `detail.docs` and assembly examples in `detail.documentation`. See [Extension metadata](src/typeast/README.md#extension-metadata-and-packaged-help).

`inspect pipeline` resolves configuration and queues like `publish`. Like `check`, it runs `pre-parse`, the parser, `post-parse` and workspace AST preparation. Plugin code runs during these stages. Inspection stops before `pre-render`, DOCX generation, Word and Git comparison. Add `--no-diff` to preview a plan without Git review.

| JSON fields | Meaning |
| --- | --- |
| `config`, `source`, `profile`, `plugins`, `pandoc` | Configuration, entry, profile, factories and Pandoc version |
| `requested_parser`, `parser`, `requested_renderer`, `renderer` | Requested and resolved handlers. An unspecified `requested_parser` is `null` |
| `queues` | Effective entry queues by stage. Aliases add no steps |
| `templates`, `parts`, `bindings` | Loading and replay, ordered parts and explicitly bound Divs, including repetitions |
| `ast_schedule` | Whole-AST steps in order. Each `paths` list covers one invocation |
| `output`, `output_read_only`, `requires_word` | Planned path, read-only flag and declared Word requirements in publication queues. A busy path may change. Check plugin docs for other tools |

The entry merges workspace defaults, includes and the selected profile to determine six queues. Child templates and explicit bindings can use matching `profiles` for local overrides. `parser: composable-markdown` supports nested lists. In regular Markdown, use a [Div renderer attribute](src/typeast/docs/markdown.md). Run `typeast inspect renderers markdown` for a `{.yaml .typeast-params}` example. Div attributes and parameter blocks cannot schedule `build` steps. Compare preflight bindings with the child-first execution order in the [build report](#build-report).

## Structured diagnostics

`check` and all `inspect` queries accept `--json`. Stdout contains one UTF-8 JSON object with `schema_version` (currently `1`), `command`, `ok` and `diagnostics`. Unicode text is preserved, with standard escaping for quotes and line breaks. Plugin prints go to stderr. Success returns 0, an empty diagnostics array and top-level results. A check failure returns 1 and the first error. Argument errors use plain text and return 2.

Each diagnostic has `code`, `message`, `path`, `field` and `hint`. Unknown paths or fields are `null`. For example, putting `word-update` in `build.post-parse` produces `wrong_hook_stage` with the entry path and that field.

| Code | Check |
| --- | --- |
| `workspace_not_found`, `invalid_workspace`, `invalid_yaml` | Configuration path, YAML structure and types |
| `invalid_renderer_params` | `typeast-params` mapping, keys and Div attribute conflicts |
| `plugin_load_error`, `plugin_init_error` | Installation, factory name and options |
| `documentation_error` | Package, Markdown resource in `path` and UTF-8 encoding |
| `unknown_renderer`, `unknown_hook`, `wrong_hook_stage` | Catalog under the same configuration |
| `unknown_profile`, `unknown_build_option`, `invalid_queue` | Profile, build keys and queue lists |
| `template_cycle`, `replay_queue_conflict` | Template chain or outdated expansion. Configure steps in the source and regenerate |

## Check, render and publish

```text
typeast check layout.md --profile draft
typeast render layout.md -o preview.docx
typeast publish layout.md --profile draft
typeast publish layout.md --keep-intermediate --no-diff
```

`check` runs configured source and post-parse steps, so it can detect dynamically assembled children, cycles and configuration errors. Run `render` or `publish` for renderer output and cross-part references resolved by `ctx.defer`.

| Publication option | Behavior |
| --- | --- |
| `--keep-intermediate` | Save the DOCX before `pre-publish` under `<output-dir>/intermediate/`. `intermediate_output` records the path. `-o` selects the final document |
| `--no-diff` | Publish the working tree without Git comparison. Also accepted by `inspect pipeline`. Mutually exclusive with other diff flags |
| `--diff-base COMMIT` | Choose the baseline. Automatic `git-review` defaults to `HEAD` |
| `--diff-target COMMIT` | Choose the target. Defaults to the working tree |
| `--diff-deletions {comments,strike}` | Display deletions as Word comments by default or use strikethrough |

With a clean tree and no explicit target, `target_commit` holds the full HEAD SHA and `target` remains `working-tree`. Identical commits with no prior writing step skip baseline rendering and comparison with `skipped: identical-commits`. See [Git review](src/typeast/docs/git-review.md).

Explicit comparison options require `git-review` in `build.pre-publish`. An automatic baseline using removed settings triggers migration guidance and `skipped: legacy-configuration` while publication continues. An explicit incompatible baseline fails. The baseline runs in memory through `post-render`. The target follows queue order, so place `git-review` before content changes.

To close saved Word windows before publication and open the actual result afterward, add this profile to entry front matter and run `typeast publish layout.md --profile interactive`.

```yaml
profiles:
  interactive:
    build:
      pre-publish-append: [close-output]
      post-publish: [open-output]
```

`pre-publish-append` keeps existing steps and adds missing ones. `post-publish` replaces the list, so include every desired action.

On Windows with desktop Word, use `post-publish: [export-pdf, open-output]` to export a matching PDF before opening the DOCX, or `post-publish: [export-pdf]` for PDF alone. Success replaces the existing PDF. See [PDF export](src/typeast/docs/export-pdf.md) or run `typeast inspect hooks export-pdf --builtins`.

A failed action stops subsequent actions and returns an error. The DOCX and report remain available. `post_publish` records completed actions and the failure. See [Post-publication actions](src/typeast/README.md#post-publication-actions).

## Build report

Only `publish` writes a matching `.build.json` beside the actual DOCX. Progress and extension logs use stderr. `--quiet` suppresses progress without disabling the report.

`style_sets` contains sorted, unique names of active style sets. `inspect pipeline` also lists them, but `pre-render` can change bindings after preflight. Use the final report for actual results.

`parsers` records calls in start order, keyed by parser name with `source`, `status`, `elapsed_seconds` and `report`. A joint Markdown read records one `composable-markdown` call with an input count in `report.sources`. Separate child calls have their own entries and their duration is included in the parent's time. Replay records `markdown`.

`hooks` groups executed steps by stage. Each array element has one name. Repeated steps are timed separately in execution order.

`renderers` holds invocation trees in document order. The entry renderer is the root. Expanded parts and hand-written Divs use the same node structure. Each node has a single renderer name as its key, including repeated invocations.

- `children` lists explicitly bound Divs under the closest bound ancestor or the root. Plain containers and the composition parser add no nodes. Leaves omit `children`.
- Locate calls by `source`, tree position and `section_id`. A Div has `div_id`, an empty string when unnamed.
- `exports` records this call's `ctx.section.export` values or `{}`. Layouts see the combined section values. Avoid sensitive data.
- `report` contains this call's data. `elapsed_seconds` excludes children and deferred `ctx.defer()` work.

In this excerpt, both `callout` instances run before their parent `markdown` renderer.

```json
{
  "parsers": [
    {"markdown": {"source": "intro.md", "elapsed_seconds": 0.02, "status": "completed", "report": {}}}
  ],
  "hooks": {
    "post-parse": [
      {"normalize": {"elapsed_seconds": 0.12, "status": "completed", "report": {}}},
      {"expand-macros": {"elapsed_seconds": 0.35, "status": "completed", "report": {"expanded": 3}}},
      {"normalize": {"elapsed_seconds": 0.08, "status": "completed", "report": {}}}
    ]
  },
  "renderers": [
    {
      "markdown": {
        "source": "intro.md",
        "elapsed_seconds": 0.03,
        "status": "completed",
        "section_role": "container",
        "section_id": null,
        "exports": {},
        "report": {},
        "children": [
          {"callout": {"source": "intro.md", "div_id": "tip", "section_role": "leaf", "section_id": 0, "elapsed_seconds": 0.01, "status": "completed", "exports": {}, "report": {"kind": "tip"}}},
          {"callout": {"source": "intro.md", "div_id": "", "section_role": "leaf", "section_id": 1, "elapsed_seconds": 0.02, "status": "completed", "exports": {}, "report": {"kind": "note"}}}
        ]
      }
    }
  ]
}
```

Older reports may omit `exports`. This generator traverses `children` in execution order and also handles flat arrays. Pass the parsed report as `data`.

```python
def renderer_calls(nodes):
    for node in nodes:
        name, record = next(iter(node.items()))
        yield from renderer_calls(record.get("children", ()))
        yield name, record


for name, record in renderer_calls(data["renderers"]):
    print(name, record["source"], record["report"])
```

`layouts` records executed bindings in declaration order, keyed by layout name. Repeated declarations have separate timings and nested bindings track their own sections. These two bindings account for five calls.

```json
{
  "layouts": [
    {"label": {"source": "book.md", "sections": [1, 2, 3], "elapsed_seconds": 0.004, "report": {}}},
    {"label": {"source": "parts/notes.md", "sections": [2, 3], "section_ids": {"3": 2}, "elapsed_seconds": 0.002, "report": {"2": {"labels": 3}}}}
  ]
}
```

- `source` is relative to the entry directory, as for renderers. `elapsed_seconds` sums all calls to that binding.
- `sections` lists zero-based physical Word section indices in call order. Its length gives the call count. The first item corresponds to `ctx.is_first`. Scripts using `section_index` can iterate over this list.
- `section_ids` maps decimal physical index strings to differing logical IDs, or `null` for no owner. Missing keys use the physical index. For the second binding, physical sections 2 and 3 both map to logical section 2.
- `report` stores nonempty `ctx.report` values by physical index string, preserving repeated field names. It defaults to `{}`.
- Success omits `status`. A layout failure stops publication. The affected binding in `engine.trace.layouts` retains `status: "failed"`, `failed_section`, `error` and all sections, timings and reports up to failure.
- `inspect pipeline` provides `scope_index` and `writes` before physical sections exist. Unused bindings stay out of the final report.

Each [extension invocation](src/typeast/README.md#register-lifecycle-hooks) can log and populate its own `report`. Assembly includes template loading and joint reads. Word pagination retries count toward the owning step. Failed post-publication steps record `status` as `failed` and the reason in `error`.

## Verification and cleanup

```text
typeast verify output/layout.docx
typeast clean --config workspace.yml
```

`verify` passes an existing DOCX and three proposed artifact paths (`*-word.docx`, `*-word-check.json`, `*-word.pdf`) to the workspace `validator`. The callback chooses checks and writes. For automatic verification, register and enable a `post-publish` action.

`clean` removes DOCX, `.build.json`, `*-word.pdf` and `*-word-check.json` under `output-dir`, including previews and intermediates. For ordinary PDF files, the matching report must record a successful `export-pdf` targeting that file. Cleanup removes empty subdirectories deepest first, preserving the root, nonempty directories including those with `.gitkeep`, directory links and `.typeast-verify-*` staging directories. The count includes deleted files only.

Publication and cleanup lock distinct bytes by output path in `.typeast/locks/outputs.lock` at the workspace root. Cleanup warns and skips busy output groups, including reports and verification artifacts. It retains reports for DOCX files it cannot delete and reports failed paths. The shared lock file remains for reuse.

Older per-path locks do not coordinate with the shared file. Stop older publication and cleanup processes before upgrading the workspace together. You can then remove empty legacy files named with 64 hexadecimal digits and `.lock` under `.typeast/locks/`. Keep `outputs.lock`.

Exit codes are 0 for success, usually 1 for check, build or verification failure, and 2 for usage errors.

## Low-level interface

`python -m typeast.engine entry.md -o file.docx` exports a standalone document. Both interfaces locate the bundled Pandoc through `pypandoc` without changing `PATH`. Use `-o file.md` for [expanded Markdown](src/typeast/README.md#expanded-markdown) or `--extension` for file-based extensions. Workspace `typeast render` loads plugins and output settings from `workspace.yml` and runs `post-render`.

### Sections and page breaks

`typeast inspect renderers NAME` shows default `section` and `page_break` values. `bindings` in `typeast inspect pipeline entry.md --json` reflects Div overrides including `render-disable-section`. The report's `renderers` tree records each export and layouts read the section aggregate via `ctx.exports`. See [Renderer sections and page breaks](src/typeast/docs/layout.md#renderer-sections-and-page-breaks).

Both `bindings` and report nodes label `section_role` as `explicit`, `inherited`, `leaf` or `container`. Calls with the same zero-based `section_id` share a logical section. Unowned calls use `null`. Preflight and writing share implicit Markdown planning. Native sections, text surrounding containers and AST edits in `pre-render` can affect physical numbering. Check `layouts` entries for `sections` and `section_ids`.
