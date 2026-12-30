# Built-in Extensions

The Typeast wheel includes two input providers, a parser, selector rules, lifecycle hooks and bilingual help. Run any of these commands offline.

::: tip Match the installed version
The website and `typeast inspect` use the same source files in `src/typeast/docs/`. If your installed version differs from the website, use the CLI to read the help bundled with that version.
:::

To decide whether a built-in meets your needs, start with [Choosing a plugin extension point](./extension-points). The [figure example](../extending/lifecycle-and-hooks#choosing-an-extension) combines three of the extensions below.

## Offline discovery via CLI

```sh
typeast inspect                                              # Overview of all extensions
typeast inspect --builtins                                   # Built-ins only (ignore workspace plugins)
typeast inspect inputs filesystem                            # Read about the default input
typeast inspect inputs git                                   # Read how to select a commit as input
typeast inspect parsers composable-markdown                  # Source syntax, composition and AST examples
typeast inspect renderer transform::running-title            # Title selection and chapter exports
typeast inspect renderer transform::section                  # Independent sections and page breaks
typeast inspect renderer write::keep-together                # Native Word paragraph grouping
typeast inspect renderer layout::page-layout                 # Running headers and page numbering
typeast inspect parsers composable-markdown --lang zh-CN     # Simplified Chinese parser reference
typeast inspect hooks word-update --json                     # Machine-readable detail
```

To read the complete plugin guide offline, open `typeast/docs/extension-points.md` in the installed package or print it with Python.

```sh
python -c "from importlib.resources import files; print(files('typeast').joinpath('docs', 'extension-points.md').read_text(encoding='utf-8'))"
```

## Input providers

The default [`filesystem`](./filesystem) provider reads working files. Use [`git`](./git-review) for historical revisions. A plugin can also register [a provider for an archived edition](../extending/metadata-and-cli#input-providers).

## Parser and Renderer

| Extension | Category | Loaded by | Summary |
| --- | --- | --- | --- |
| [Composable Markdown parser](./composable-markdown) | Parser | `RenderEngine` | Reads Pandoc Markdown, resolves [composition links](./compose) and resource paths, and returns one AST |
| [`running-title`](./running-title) | Transform | `RenderEngine` | Chooses a fallback running title when leaving `:root` |
| [`section`](./section) | Transform | `RenderEngine` | Marks an independent section with optional page breaks |
| [`keep-together`](./keep-together) | Write | `RenderEngine` | Groups the paragraphs and tables in `Div.keep-together` |
| [`table-header`](./table-header) | Write | `RenderEngine` | Draws header rules on styled tables |
| [`page-defaults`](./layout) | Layout | `RenderEngine` | Uses document header and page numbering defaults |
| [`page-layout`](./layout) | Layout | `RenderEngine` | Configures headers (`text`, `heading` or `left`/`right`) and page numbering by section |

## Lifecycle Hooks

| Hook | Stage | Requirements | Summary |
| --- | --- | --- | --- |
| [`blank-compact`](./blank-compact) | `post-parse` | Cross-platform | Removes ordinary spaces adjacent to Han characters and Chinese punctuation |
| [`numbered-references`](./numbered-references) | `post-parse` | Cross-platform | Recognizes figures, tables and equations by structure and labels empty reference links |
| [`svg-rasterize`](./svg-rasterize) | `pre-render` | Cross-platform (`resvg-py`, `Pillow`) | Converts local SVG references into embedded PNGs once per file |
| [`git-review`](./git-review) | `pre-publish` | Git | Compares the rendered DOCX against a Git commit baseline as Word comments or strikethroughs |
| [`word-update`](./word-update) | `pre-publish` | Windows + Word (`typeast[word]`) | Refreshes Word fields across document stories, including tables of contents and figures |
| [`close-output`](./output) | `pre-publish` | Optional Word integration | Tries to close saved copies in a running Word session. Skips this step if COM is unavailable. |
| [`export-pdf`](./export-pdf) | `post-publish` | Windows + Word (`typeast[word]`) | Exports a matching PDF beside the published DOCX |
| [`open-output`](./output) | `post-publish` | OS default app | Opens the published DOCX in the default application |

## Registration scopes

- Import `RenderPipeline` from `typeast` to run only the extensions you register.
- Import `RenderEngine` from `typeast` to use the parser, selector rules and rendering hooks listed above.
- Import `WorkspaceEngine` from `typeast.workspace` to add `filesystem`, `git`, `git-review`, `word-update`, `close-output`, `export-pdf`, `open-output` and the plugins declared in `[tool.typeast]`.

For individual helpers, [import from `typeast.builtins`](../reference/python-api#public-imports). Importing a helper leaves your pipeline unchanged.

Hooks are registered for discovery, but only run when explicitly scheduled in the entry's effective `build` queues.
