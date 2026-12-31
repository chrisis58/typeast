# Contributing to Typeast

**English** · [简体中文](CONTRIBUTING.zh-CN.md)

Thank you for your interest in contributing to Typeast. Keep the repository generic—domain-specific templates, private paths, and organization-specific rules belong in downstream plugins rather than this repository.

## Design review

Use the [project’s vision and design principles](docs/contributing/design-principles.md) to evaluate a proposal against a small example.

1. If only the formatting changes, can the author keep the same Markdown?
2. Can a Pandoc node, an existing extension point or shared configuration express the idea? What recurring need would justify a new concept?
3. How can an agent discover the project’s conventions, run the task and explain a failure? How can a person inspect the result and decide which changes to accept?
4. Does the author retain control over the content? When the document can still be built faithfully, can a warning give the author enough information to review the result?
5. Can a manuscript keep classes and attributes that no current rule uses?
6. Which execution contract protects the AST, the mapping to Word objects or the DOCX package if this step fails?
7. Can the plugin that owns an option choose its fallback, warning or error policy?
8. Can `typeast parse` give [fast feedback](https://chrisis58.github.io/typeast/contributing/design-principles#fast-feedback) using existing parameters and the parsed tree? Can it reuse the build's checks without running rendering or publication steps?
9. Can the engine identify a failing rule or deferred callback automatically? If the plugin combines values from several files, does it retain the [source of each value](https://chrisis58.github.io/typeast/contributing/design-principles#diagnostic-sources) long enough to report the right file?
10. Does the change follow the [public API principles](https://chrisis58.github.io/typeast/contributing/design-principles#public-api)? Check the documented import path, the core dependencies, who chooses the defaults and whether another entry point duplicates this one.
11. Does the change preserve [one build lifecycle](https://chrisis58.github.io/typeast/contributing/design-principles#single-build-lifecycle)? Do `parse`, `render` and `publish` run each shared phase once and stop at the requested boundary? Do nested renders reuse the [host workspace’s input providers](https://chrisis58.github.io/typeast/contributing/design-principles#workspace-inputs)?
12. Does a fresh process have [all the data the next phase needs](https://chrisis58.github.io/typeast/contributing/design-principles#phase-data)? Compare a regular render with one from `ParsedDocument.from_json(document.to_json())`, including scoped options, assets and layout.
13. Does the plugin keep its [temporary resources](https://chrisis58.github.io/typeast/contributing/design-principles#temporary-resources) available through the last read and clean them up afterward? Can it recreate required files when rendering resumes?
14. Which [JSON schema](https://chrisis58.github.io/typeast/contributing/design-principles#schema-versioning) does the change affect? Check a sample from the previous release. Can readers still interpret it correctly? If the format breaks compatibility, increment its version and explain how to migrate the data or [regenerate the snapshot](https://chrisis58.github.io/typeast/contributing/design-principles#snapshot-lifecycle).
15. Does the change follow the [plugin extension point guide](src/typeast/docs/extension-points.md)?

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
uv run --project ../typeast --no-sync typeast parse manuscript/main.md -o output/main.ast.json --json
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --json
uv run --project ../typeast --no-sync typeast inspect pipeline manuscript/main.md --final --json
uv run --project ../typeast --no-sync typeast render manuscript/main.md
uv run --project ../typeast --no-sync typeast publish manuscript/main.md
```

**Poetry 2**

```sh
poetry init -n
poetry add ../typeast
poetry run typeast init .
poetry run typeast parse manuscript/main.md
poetry run typeast parse manuscript/main.md -o output/main.ast.json --json
poetry run typeast inspect pipeline manuscript/main.md --json
poetry run typeast inspect pipeline manuscript/main.md --final --json
poetry run typeast render manuscript/main.md
poetry run typeast publish manuscript/main.md
```

**Active Conda or venv environment**

```sh
python -m pip install -e ../typeast
typeast init .
typeast parse manuscript/main.md
typeast parse manuscript/main.md -o output/main.ast.json --json
typeast inspect pipeline manuscript/main.md --json
typeast inspect pipeline manuscript/main.md --final --json
typeast render manuscript/main.md
typeast publish manuscript/main.md
```

Check each result before continuing.

1. Plain `parse` creates no output. The second invocation writes standard Pandoc JSON to a new file. Check the `output` path in stdout. With the Pandoc CLI on your path, run `pandoc -f json -t plain output/main.ast.json` to read the chapters back.
2. The last step in `coverage.executed` should be `post-parse` in the preview and `defer` with `--final`. Check `warnings` and all `diagnostics`. Neither query should produce a DOCX.
3. `render` writes `output/intermediate/main.docx`. After `publish`, open `output/main.docx` and confirm `status: completed` in `output/main.build.json`. Check `schema_version` for the CLI output and report against the [format reference](docs/reference/build-report.md), then check the report’s `typeast_version`.

For a full application, see [typeast-examples](https://github.com/chrisis58/typeast-examples).

### Test the workspace starters

Use a fresh directory for each starter and language (`--lang en` or `--lang zh-CN`). Run the commands below with the same environment as above. With uv, prefix each command with `uv run --project ../typeast --no-sync`. With Poetry, use `poetry run`.

| Initialize | Verify |
| --- | --- |
| `typeast init .` | Check, inspect and publish `manuscript/main.md` as above. |
| `typeast init . --starter plugin` | Run `typeast inspect renderer transform::reading-note` and `python -m unittest discover -s tests -v`. |
| `typeast init . --starter combined` | Run both the manuscript and plugin checks. |

For automated tests, use temporary directories and synthetic fixtures. From the engine root, run `uv run --no-sync python -m unittest discover -s tests -p test_workspace_template.py -v` to cover all six combinations. In a fresh plugin starter, build with `uv build --wheel` and verify the packaged `presets/reading.yml` from a separate consumer workspace.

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

Choose a page by the reader’s task. Use `guide/` for writing and reviewing documents, `extending/` for plugin development and `reference/` for commands, settings and data formats. Record the reasons for project decisions in the [design principles](docs/contributing/design-principles.md) and link to them where needed.

- Edit bilingual offline help and `pipeline*.svg` in `src/typeast/docs/`. Keep each help page’s title and language links. For each language, the sync script places the plugin guide at `extending/extension-points.md` and the built-in help in `builtins/`. It copies the diagrams to `docs/public/images/`. Edit the two `builtins/index.md` overview pages directly in the site.
- Update both languages in the root README, contribution guide, site and workspace templates. Keep the instructions in generated `AGENTS.md` files specific to the selected starter.
- Preview and validate the VitePress site locally (requires Node.js 20+ and pnpm):

```sh
pnpm --dir docs install --frozen-lockfile
pnpm --dir docs run build
pnpm --dir docs run dev  # Optional live preview
```

The build synchronizes built-in help, generates plain Markdown, `llms.txt` and `llms-full.txt` for both languages, then runs VitePress. Changes to the packaged help require another sync or dev server restart. The Pages workflow uses Node.js 20 and pnpm 10.

After installing the wheel, verify the examples and packaged help.

```sh
uv run --no-sync python -m unittest discover -s tests -p test_documentation_examples.py -v
uv run --no-sync typeast inspect --builtins
uv run --no-sync typeast inspect renderer transform::running-title --builtins --lang zh-CN
```

## Architecture boundaries

Review the [public API and dependency rules](https://chrisis58.github.io/typeast/contributing/design-principles#public-api). With the wheel installed, run the boundary tests from the repository root.

```sh
uv run --no-sync python -m unittest discover -s tests -p test_package_boundaries.py -v
```

- When editing `src/typeast/__init__.py`, check `__all__` and the documented import paths. Put shared helpers in `toolkit`.
- When editing `src/typeast/engine/` or `_api.py`, verify that a custom parser and `read_source(source, tree)` work without loading the default extensions or DOCX Writer. Keep the default assembly in `_api.py`.
- Register new built-ins in `src/typeast/builtins/` through `engine.register(...)`. Keep basic DOCX generation cross-platform. Declare `requires_word=True` for extensions that rely on Windows desktop Word and put their dependencies in `typeast[word]`.

See [AGENTS.md](AGENTS.md) for other repository conventions.

## License

By contributing, you agree that your contributions will be licensed under the [Apache License 2.0](LICENSE).
