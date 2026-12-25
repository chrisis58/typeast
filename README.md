# Typeast

**English** · [简体中文](README.zh-CN.md)

Typeast turns Markdown files into editable Word documents. Combine chapters, apply reusable styles and publish a DOCX with a build report. One wheel provides the renderer, workspace commands and built-in extensions. Plugins supply application templates and rules.

| Package | Responsibilities | Entry points |
| --- | --- | --- |
| [`typeast.engine`](src/typeast/engine/) | Markdown, Pandoc AST, DOCX writing and extension contracts | `RenderEngine`, `renderer`, `post_parse` |
| [`typeast.workspace`](src/typeast/workspace/) | Configuration, plugins, publishing, reports, Word automation and CLI | `inspect_pipeline`, `check`, `render`, `publish` |
| [`typeast.builtins`](src/typeast/builtins/) | Parsers, renderers, layouts and hooks | `RENDER_EXTENSIONS`, `WORKSPACE_EXTENSIONS` |

- [Extension guide](EXTENDING.md) walks through a plugin with styled notes, a publication check, document assembly and running headers.
- [Rendering pipeline](src/typeast/README.md#rendering-pipeline) follows a document from Markdown through the Pandoc AST to DOCX.
- [CLI reference](CLI.md) covers `inspect`, `check`, `render`, `publish`, `verify` and `clean`.

Use the language link at the top of any guide to switch between English and Simplified Chinese.

Run `typeast inspect` to discover extensions. Read built-in help in English with `typeast inspect renderers markdown` or in Simplified Chinese with `typeast inspect renderers markdown --lang zh-CN`. Use `typeast inspect pipeline entry.md --json` to see effective queues and `typeast check entry.md --json` for diagnostics. See [Extension metadata](src/typeast/README.md#extension-metadata-and-packaged-help) and [Inspection](CLI.md#extension-discovery-and-pipeline-inspection).

## License

Typeast is licensed under the [Apache License 2.0](LICENSE) (`Apache-2.0`).

[Copyright 2026 Typeast Contributors](NOTICE)

Dependencies retain their own licenses. When redistributing [Pandoc](https://pandoc.org/) bundled with `pypandoc-binary`, follow its GPL terms.

## Quick start

Use Python 3.10 or later. From the repository root, create a virtual environment and run the following commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
typeast check examples/pages/report.md
typeast publish examples/pages/report.md
```

On Linux and macOS, activate with `source .venv/bin/activate`. Installation includes Pandoc via `pypandoc-binary`. The [sample workspace](examples/workspace.yml) reads two Markdown files in [list order](examples/pages/report.md). It writes `examples/output/report.docx` and `examples/output/report.build.json`. Review local paths in the report before sharing it.

`python -m typeast` runs workspace commands. `python -m typeast.engine` expands or exports a standalone template. For Word automation on Windows, install desktop Word and run `python -m pip install ".[word]"`. The sample works without Word.

## Start a workspace with Cookiecutter

From the Typeast checkout, use the [workspace template](templates/workspace/) to create a sibling project. Run in an active Python 3.10+ virtual environment. The `templates` extra adds Cookiecutter only for scaffolding.

```sh
python -m pip install ".[templates]"
cookiecutter ./templates/workspace --output-dir .. --no-input
cd ../my-report
typeast check pages/report.md
typeast publish pages/report.md
```

Open `output/report.docx`. Edit the Markdown in `pages/`, copy `templates/chapter.md` for another chapter and link it from `pages/report.md`. Shared document styles live in `defaults.yml`.

Omit `--no-input` to choose a directory name (`project_slug`), a sample language (`en` or `zh-CN`) and a starter. The default `markdown` uses only built-ins. The `renderer` starter enables a local plugin and uses a styled note in the sample. For example, from the Typeast checkout run the following commands in the same environment.

```sh
cookiecutter ./templates/workspace --output-dir .. --no-input project_slug=book-club starter=renderer language=en
cd ../book-club
python -m pip install -e ./plugin
typeast inspect renderers reading-note
typeast publish pages/report.md
```

Both starters include bilingual READMEs and an `AGENTS.md` in the selected language. The Markdown starter includes an inactive plugin example. You can enable it later without regenerating the workspace. See [Extending Typeast](EXTENDING.md) for more extension points.

## Build and test

After the quick start, run these commands in the same environment. Tests load the installed wheel. Git review tests need Git.

```text
python -m pip install "setuptools>=77.0.3" wheel
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall --find-links dist typeast==0.2.0
python -m unittest discover -s tests -v
```

Installing dependencies and build tools for the first time may need network access. Rebuild and reinstall the wheel after source changes. Tests use temporary workspaces and synthetic inputs. The live PDF export test is opt-in. Set `TYPEAST_TEST_WORD=1` on Windows with Word and the optional dependencies installed.

## Develop extensions

The [built-ins](src/typeast/builtins/__init__.py) use `engine.register(...)`. List plugins under `plugins` in `workspace.yml` with `factory: module::callable`. The factory receives the configuration directory and options. Its plugin registers handlers in `install(engine)`. The entry's `build` queues select and order steps. See [Resource references](src/typeast/README.md#resource-references), [Markdown syntax](src/typeast/docs/markdown.md) and [Composition](src/typeast/docs/compose.md).

Register parsers, renderers, aliases and callbacks for all six stages with `engine.register(*handlers)`. Packages can use relative imports. Declare [style sets](src/typeast/README.md#style-sets-and-automatic-registration) with `@renderer("example", styles=(BODY_STYLES,))`. Passing a `StyleSet` directly makes it global. Failed batches register nothing. Use `load_extensions` for files. To remove ordinary spaces next to Chinese characters and punctuation, set `build: {post-parse: [blank-compact]}` in front matter.

Read local values in `ctx.params` from front matter, [Div attributes and YAML](src/typeast/docs/markdown.md#lists-booleans-and-nested-parameters). Share values with `provide` and read them with `ctx.inject("theme.color", default="black")`. Always pass the `default` argument. Overrides affect only the current instance and its descendants. Use `ctx.styles` for styles. See [Scope](src/typeast/README.md#shared-values-and-scope). Expose help with `summary` and `docs`.

Import `merge_metadata`, `to_meta` and `from_meta` from `typeast.engine.metadata` to merge parameters or convert Pandoc metadata. Numbers become text at the Pandoc JSON boundary of `RenderEngine.render()` and `expand()`. Type helpers `metadata_mapping`, `metadata_list`, `metadata_bool` and `metadata_text` report the supplied field name on errors.

## Python API and progress

`publish(source, profile="draft", progress=callback)` and `RenderEngine(progress=callback)` accept synchronous progress callbacks, including messages from the extension logger `ctx.log`. The [build report](CLI.md#build-report) records `build_profile`, `timings_seconds` and `elapsed_seconds`. Each layout binding aggregates its own Word section calls.

Import `render_bytes` and `publish` from `typeast.workspace`. `render_bytes(source)` returns DOCX bytes through `post-render` without writing a file or report. To open the result, select `open-output` in `build.post-publish` on the entry or profile and call `publish(source, profile="interactive")`. If opening fails, the file remains at the reported path. See [Publication](CLI.md#check-render-and-publish).

## Postprocessing and Word

The entry sets execution order with `build.pre-publish`, for example `[git-review, word-update]`. Plugin registration order does not schedule work. `--profile draft` follows the named configuration. Ordinary Word actions run in queue order. Field and layout steps finalize Word output. See [Postprocessors](src/typeast/README.md#register-postprocessors).

## Word layout and field updates

Word refreshes fields in all stories and updates indexes before pagination callbacks. A callback that edited the open document can return `typeast.workspace.word.AppliedWordLayout(data)` with bytes mirroring the edit. Word repaginates in place. Returning changed bytes instead reopens the document. The saved Word file is authoritative.

During layout passes, use current page positions. Field caches may reflect an earlier refresh. Callbacks opting into `accepts_loaded_docx` may get a mirror of the last edit. When layout settles, Word refreshes all fields and indexes and runs callbacks again. Callbacks supporting `page_number_verification` can then check directory page numbers without rebuilding unchanged entries. A changed result triggers another full refresh. Final checks compare page counts and directory results and verify saved caches after reopening.

Override the default limit of 30 layout changes with `max_layout_changes`. `word_export.passes` counts all passes, including layout-only passes. `word_export.field_update_passes` counts full refreshes. Progress distinguishes the two.

## Keep short blocks together

```markdown
::: keep-together
**Local notes**

Notes for this branch.
:::
```

Wrap paragraphs, lists, images, equations or tables in a `::: keep-together` fence. Use more colons on the outside when nesting. All templates support this without extra settings. Word keeps paragraph lines and adjacent paragraphs together up to the outer boundary. Fonts, indents, numbering and headings stay intact. If necessary, Word moves the block to the next page. Long content, explicit page breaks, sections and heading rules may still split it. Markdown previews do not simulate Word pagination.

## Font colors in DOCX styles

Set `font-color` under `docx.styles` to assign a fixed text color. Use a quoted six-digit hexadecimal RGB value, with an optional `#` prefix. This overrides the style's color from the reference DOCX, including theme tint or shade. Omit the setting to keep the existing style color.

```yaml
docx:
  styles:
    Heading 1:
      font-color: '000000'
```

## Renderer outputs

Renderers return Pandoc blocks and send section data through `ctx.section.export(key, value)`. Layouts receive the current section’s immutable snapshot as `ctx.exports`. The engine rejects conflicting writes. An explicit section owns every descendant’s contributions. Uncovered leaves each start a continuous section. An unowned container has `ctx.section is None`. The report keeps each contribution on its original invocation. Configuration lookup via `inject` remains separate.

Use `@renderer("chapter", section=True)` for an independent section. The `page_break` option accepts `"before"`, `"after"`, `"all"` or `"none"`. Its default is `"all"` for isolated sections and `"none"` otherwise. Set `render-disable-section=true` on an embedded instance to opt out of isolation and its implicit page breaks. Explicit page breaks still apply. Consecutive requests share one boundary.

Every invocation in the published `.build.json` tree includes `exports`, defaulting to `{}`. Keep sensitive data out of it. For dynamic headers with `page-layout`, export a nonempty `header-title`. The built-in Markdown renderer supplies one.

## Header styles in layout scopes

Use a `layout="page-layout"` Div with a leading YAML parameter block. Register native callbacks with `@layout` and inspect them with `typeast inspect layouts`. See the [layout contract](src/typeast/docs/layout.md).

````markdown
::: {layout="page-layout"}

```{.yaml .typeast-params}
header:
  left: Document
  right: {title: true}
  style: Header EN
```

Content

:::
````

A style-only layout can wrap a content layout or be nested inside it. Declare standard targets with `writes=LayoutTarget.HEADER_STYLE` or combine them with custom paths such as `writes=(LayoutTarget.HEADER_STYLE, "acme.watermark")`. Import `LayoutTarget` from `typeast`. Overlapping targets such as two header content bindings cause a `layout_conflict` diagnostic. Use sibling scopes to change content or restart page numbering. A style change alone preserves the counter.

## Header styles in template frontmatter

Select an existing shared paragraph style with `docx.header-style`.

```yaml
renderer: markdown
docx:
  header-style: Header EN
```

Define the actual fonts, size and spacing in shared `docx.styles` or the reference DOCX. The selection is a structural parameter and may be declared directly in Markdown. Empty, non-text, missing and non-paragraph style selections fail clearly.

In an assembly, a document-level selection supplies the default. The layout’s `header.style` may override it. The current part’s `docx.header-style` takes highest priority and applies only to that part. A static header gets a section boundary when its style changes. Dynamic headers read one title per physical section. Existing header text settings and privacy rules still apply. Style changes preserve page number formats, continuation, inherited numbering and explicit restarts. Expanded Markdown retains the same selections on replay.

Standalone exports style existing reference headers and preserve their text, fields and media. In an assembly, a style change that creates a separate header also preserves its content and relationships. Use `header.style` to share a style across parts. Individual templates need no special group or filename.
