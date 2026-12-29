# Contributing to Typeast

**English** · [简体中文](CONTRIBUTING.zh-CN.md)

Thank you for your interest in contributing to Typeast. Keep the repository generic—domain-specific templates, private paths, and organization-specific rules belong in downstream plugins rather than this repository.

## Design review

Use the [project’s vision and design principles](docs/guide/what-is-typeast.md) to evaluate a proposal against a small example.

1. If only the formatting changes, can the author keep the same Markdown?
2. Can a Pandoc node, an existing extension point or shared configuration express the idea? What recurring need would justify a new concept?
3. How can an agent discover the project’s conventions, run the task and explain a failure? How can a person inspect the result and decide which changes to accept?
4. Does the author retain control over the content? When the document can still be built faithfully, can a warning give the author enough information to review the result?
5. Can a manuscript keep classes and attributes that no current rule uses?
6. Which execution contract protects the AST, the mapping to Word objects or the DOCX package if this step fails?
7. Can the plugin that owns an option choose its fallback, warning or error policy?
8. Can `typeast parse` catch the error using existing parameters and the parsed tree? Can it reuse the build's checks without running rendering or publication steps?
9. Can the engine identify a failing rule or deferred callback automatically? If the plugin combines values from several files, does it retain the [source of each value](docs/guide/what-is-typeast.md#diagnostic-sources) long enough to report the right file?
10. Does the change follow the [public API principles](docs/guide/what-is-typeast.md#public-api)? Check the documented import path, the core dependencies, who chooses the defaults and whether another entry point duplicates this one.
11. Does the change preserve [one build lifecycle](docs/guide/what-is-typeast.md#single-build-lifecycle)? Do `parse`, `render` and `publish` run each shared phase once and stop at the requested boundary?
12. Does a fresh process have [all the data the next phase needs](docs/guide/what-is-typeast.md#phase-data)? Compare a regular render with one from `ParsedDocument.from_json(document.to_json())`, including scoped options, assets and layout.

## Local development with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Typeast supports Python 3.10+. From the repository root, create the local `.venv` with the locked dependencies.

```sh
uv sync --locked
```

Use `uv add` or `uv remove` to change dependencies and `uv add --dev` for development tools. After manual dependency edits, run `uv lock`. Commit `pyproject.toml` and `uv.lock` together. Check for drift with `uv lock --check`. Git tags supply the version through `setuptools-scm`.

### Test a generated workspace

Create an empty directory alongside the Typeast checkout and change into it. Run `typeast init .` there so the generated files stay outside the engine checkout. Choose one of the following environments. The commands assume the checkout is at `../typeast`.

**uv**

`--project` selects the checkout’s environment. `--no-sync` keeps the installed version, so the same commands work with the editable checkout or a wheel under test.

```sh
uv run --project ../typeast --no-sync typeast init .
uv run --project ../typeast --no-sync typeast parse manuscript/main.md
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --json
uv run --project ../typeast --no-sync typeast render manuscript/main.md
uv run --project ../typeast --no-sync typeast publish manuscript/main.md
```

**Poetry 2**

```sh
poetry init -n
poetry add ../typeast
poetry run typeast init .
poetry run typeast parse manuscript/main.md
poetry run typeast inspect pipeline manuscript/main.md --json
poetry run typeast render manuscript/main.md
poetry run typeast publish manuscript/main.md
```

**Active Conda or venv environment**

```sh
python -m pip install -e ../typeast
typeast init .
typeast parse manuscript/main.md
typeast inspect pipeline manuscript/main.md --json
typeast render manuscript/main.md
typeast publish manuscript/main.md
```

Verify that `parse` creates no file by default. In the same environment, run `typeast parse manuscript/main.md -o output/main.ast.json --json` with an unused path. Check that stdout reports `output` and that `pandoc -f json -t plain output/main.ast.json` reads the exported document. Verify that `render` creates only `output/intermediate/main.docx`. After `publish`, open `output/main.docx` and check the build report in `output/main.build.json`. For a full application, see [typeast-examples](https://github.com/chrisis58/typeast-examples).

### Test the workspace starters

Use a fresh directory for each starter and language (`--lang en` or `--lang zh-CN`). Run the commands below with the same environment as above. With uv, prefix each command with `uv run --project ../typeast --no-sync`. With Poetry, use `poetry run`.

| Initialize | Verify |
| --- | --- |
| `typeast init .` | Check, inspect and publish `manuscript/main.md` as above. |
| `typeast init . --starter plugin` | Run `typeast inspect renderer transform::reading-note` and `python -m unittest discover -s tests -v`. |
| `typeast init . --starter combined` | Run both the manuscript and plugin checks. |

For automated tests, create the inputs each test needs in a temporary directory. Use `init_workspace(".", output_dir=...)` or the CLI when testing the starter itself.

### Test the distribution

The Git review tests exercise Pandoc’s native SVG handling with the `svg-rasterize` hook disabled. Install `rsvg-convert` on the test machine (`librsvg2-bin` on Ubuntu) and check that `rsvg-convert --version` works.

Return to the repository root and start with an empty `dist/`. The suite checks packaged files, so build the wheel from the sdist and install it over the locked dependencies. Keep `--no-sync` on test commands to avoid restoring the editable checkout before the tests run.

```sh
uv sync --locked --no-install-project
uv build --no-sources
uv run --no-sync twine check --strict dist/*
uv pip install --no-deps --no-index --find-links dist --reinstall typeast
uv pip check
uv run --no-sync python -m unittest discover -s tests -v
```

To try the installed wheel, repeat the [uv workspace check](#test-a-generated-workspace) in another empty directory. Back in the repository root, run `uv sync --locked` to resume editable development. To include desktop Word export tests on Windows, add `--extra word` to the first sync command and set `TYPEAST_TEST_WORD=1` on a machine with Microsoft Word installed.

## Documentation and built-in help

- **`src/typeast/docs/` is the single source of truth** for built-in extension help (`*.md` / `*.zh-CN.md`) and pipeline diagrams (`pipeline*.svg`). Do not edit the auto-synced copies under `docs/builtins/`, `docs/zh-CN/builtins/`, or `docs/public/images/pipeline*.svg`.
- Keep English and Simplified Chinese versions in sync when updating `README.md`, `src/typeast/docs/`, or `docs/`.
- Preview and validate the VitePress site locally (requires Node.js 20+ and pnpm):

```sh
pnpm --dir docs install
pnpm --dir docs dev    # Local preview with hot reload
pnpm --dir docs build  # Sync src/typeast/docs/ and check for dead links
```

- After rebuilding the wheel, you can also spot-check packaged offline help:

```sh
uv run --no-sync typeast inspect --builtins
uv run --no-sync typeast inspect renderer transform::running-title --builtins --lang zh-CN
```

## Architecture boundaries

- Keep `src/typeast/__init__.py` focused on exports. Declare public names in `__all__` and use the same import paths in the reference, offline help and templates. Expose shared validation, text and path helpers through `from typeast import toolkit`.
- Keep `src/typeast/engine/` independent of the root API, `typeast.builtins` and `typeast.workspace`. Pass an explicit pipeline to the Writer.
- Put default choices in `src/typeast/_api.py`. Verify that a custom parser and `read_source(source, tree)` work without importing the default extensions or DOCX Writer.
- Built-in extensions in `src/typeast/builtins/` register through the public `engine.register(...)` API.
- Core rendering and base DOCX generation must stay cross-platform; Windows desktop Word automation stays isolated under `requires_word=True` / `typeast[word]`.
- See [AGENTS.md](AGENTS.md) for the concise repository-specific development checklist.

## License

By contributing, you agree that your contributions will be licensed under the [Apache License 2.0](LICENSE).
