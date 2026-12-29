# Built-in Extensions

The Typeast wheel includes a parser, selector rules, lifecycle hooks and bilingual help. Run any of these commands offline.

::: tip Single Source of Truth
Every individual built-in page in this section is synced directly from `src/typeast/docs/` inside the Python package—the exact same Markdown served by `typeast inspect`.
:::

## Offline discovery via CLI

```sh
typeast inspect                                              # Overview of all extensions
typeast inspect --builtins                                   # Built-ins only (ignore workspace plugins)
typeast inspect parsers composable-markdown                  # Source syntax, composition and AST examples
typeast inspect renderer transform::running-title            # Title selection and chapter exports
typeast inspect renderer transform::section                  # Independent sections and page breaks
typeast inspect renderer write::keep-together                # Native Word paragraph grouping
typeast inspect renderer layout::page-layout                 # Running headers and page numbering
typeast inspect parsers composable-markdown --lang zh-CN     # Simplified Chinese parser reference
typeast inspect hooks word-update --json                     # Machine-readable detail
```

## Parser and Renderer

| Extension | Category | Loaded by | Summary |
| --- | --- | --- | --- |
| [Composable Markdown parser](./composable-markdown) | Parser | `RenderEngine` | Reads Pandoc Markdown, resolves [composition links](./compose) and resource paths, and returns one AST |
| [running-title](./running-title) | Transform | `RenderEngine` | Chooses a fallback running title when leaving `:root` |
| [section](./section) | Transform | `RenderEngine` | Marks an independent section with optional page breaks |
| [keep-together](./keep-together) | Write | `RenderEngine` | Groups the paragraphs and tables in `Div.keep-together` |
| [table-header](./table-header) | Write | `RenderEngine` | Draws header rules on styled tables |
| [page-defaults](./layout) | Layout | `RenderEngine` | Uses document header and page numbering defaults |
| [`page-layout`](./layout) | Layout | `RenderEngine` | Section-scoped running headers (`text`, `heading`, `left`/`right`) and page numbering |

## Lifecycle Hooks

| Hook | Stage | Requirements | Summary |
| --- | --- | --- | --- |
| [`blank-compact`](./blank-compact) | `post-parse` | Cross-platform | Removes ordinary spaces adjacent to Han characters and Chinese punctuation |
| [`numbered-references`](./numbered-references) | `post-parse` | Cross-platform | Recognizes figures, tables and equations by structure and labels empty reference links |
| [`svg-rasterize`](./svg-rasterize) | `pre-render` | Cross-platform (`resvg-py`, `Pillow`) | Converts local SVG references into embedded PNGs once per file |
| [`git-review`](./git-review) | `pre-publish` | Git | Compares the rendered DOCX against a Git commit baseline as Word comments or strikethroughs |
| [`word-update`](./word-update) | `pre-publish` | Windows + Word (`typeast[word]`) | Refreshes Word fields, directories, and indexes in all document stories |
| [`close-output`](./output) | `pre-publish` | Windows + Word (`typeast[word]`) | Closes saved Word windows locking the planned output or numbered copies |
| [`export-pdf`](./export-pdf) | `post-publish` | Windows + Word (`typeast[word]`) | Exports a matching PDF beside the published DOCX |
| [`open-output`](./output) | `post-publish` | OS default app | Opens the published DOCX in the default application |

## Registration scopes

- Import `RenderPipeline` from `typeast` to run only the extensions you register.
- Import `RenderEngine` from `typeast` to use the parser, selector rules and rendering hooks listed above.
- Import `WorkspaceEngine` from `typeast.workspace` to add `git`, `git-review`, `word-update`, `close-output`, `export-pdf`, `open-output` and the plugins declared in `[tool.typeast]`.

For individual helpers, [import from `typeast.builtins`](../reference/python-api#public-imports). Importing a helper leaves your pipeline unchanged.

Hooks are registered for discovery, but only run when explicitly scheduled in the entry's effective `build` queues.
