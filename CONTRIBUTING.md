# Contributing to Typeast

**English** · [简体中文](CONTRIBUTING.zh-CN.md)

Thank you for your interest in contributing to Typeast. Keep the repository generic—domain-specific templates, private paths, and organization-specific rules belong in downstream plugins rather than this repository.

## Design review

Use the [project’s vision and design principles](docs/guide/what-is-typeast.md) to evaluate a proposal against a small example.

1. If only the formatting changes, can the author keep the same Markdown?
2. Can a Pandoc node, an existing extension point or shared configuration express the idea? What recurring need would justify a new concept?
3. How can an agent discover the project’s conventions, run the task and explain a failure? How can a person inspect the result and decide which changes to accept?

## Local development with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Typeast supports Python 3.10+. From the repository root, create the local `.venv` and try the example without activating the environment.

```sh
uv sync --locked
uv run --locked typeast check examples/pages/report.md
uv run --locked typeast publish examples/pages/report.md
```

Use `uv add` or `uv remove` to change dependencies and `uv add --dev` for development tools. After manual dependency edits, run `uv lock`. Commit `pyproject.toml` and `uv.lock` together. Check for drift with `uv lock --check`. Git tags supply the version through `setuptools-scm`.

### Test a new workspace against a local checkout

To try unreleased changes, create an empty directory alongside the engine checkout. Run one of the following sets of commands there, assuming the checkout is at `../typeast`.

**uv**

```sh
uv run --project ../typeast typeast init .
uv add --editable ../typeast
uv run typeast publish manuscript/main.md
```

**Poetry 2**

```sh
poetry init -n
poetry add ../typeast
poetry run typeast init .
poetry run typeast publish manuscript/main.md
```

**Active Conda or venv environment**

```sh
python -m pip install -e ../typeast
typeast init .
typeast publish manuscript/main.md
```

### Test the workspace starters

Use separate empty directories for the three starters in English and Simplified Chinese. For the default `manuscript` starter, run the publish command above. For `--starter plugin`, run `typeast inspect renderers reading-note` and `python -m unittest discover -s tests -v` from the workspace root. For `--starter combined`, run both sets of checks. Prefix these commands with `uv run` or `poetry run` as appropriate.

### Test the distribution

Start with an empty `dist/`. The suite checks packaged files, so build the wheel from the sdist and install it over the locked dependencies. Keep `--no-sync` on test commands to avoid restoring the editable checkout before the tests run.

```sh
uv sync --locked --no-install-project
uv build --no-sources
uv run --no-sync twine check --strict dist/*
uv pip install --no-deps --no-index --find-links dist --reinstall typeast
uv pip check
uv run --no-sync python -m unittest discover -s tests -v
```

Run `uv sync --locked` afterward to resume editable development. To include desktop Word export tests on Windows, add `--extra word` to the first sync command and set `TYPEAST_TEST_WORD=1` on a machine with Microsoft Word installed.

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
uv run --no-sync typeast inspect renderers markdown --builtins --lang zh-CN
uv run --no-sync typeast inspect pipeline examples/pages/report.md --json
```

## Architecture boundaries

- `src/typeast/engine/` must stay independent and must not import `typeast.workspace`.
- Built-in extensions in `src/typeast/builtins/` register through the public `engine.register(...)` API.
- Core rendering and base DOCX generation must stay cross-platform; Windows desktop Word automation stays isolated under `requires_word=True` / `typeast[word]`.
- See [AGENTS.md](AGENTS.md) for the concise repository-specific development checklist.

## License

By contributing, you agree that your contributions will be licensed under the [Apache License 2.0](LICENSE).
