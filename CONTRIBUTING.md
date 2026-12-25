# Contributing to Typeast

**English** · [简体中文](CONTRIBUTING.zh-CN.md)

Thank you for your interest in contributing to Typeast. Keep the repository generic—domain-specific templates, private paths, and organization-specific rules belong in downstream plugins rather than this repository.

## Local setup, build, and test

Typeast requires Python 3.10+. The `tests/` suite loads the **installed `typeast` wheel** rather than importing directly from `src/`, and versions are derived automatically from Git tags via `setuptools-scm`.

After editing Python sources under `src/typeast/`, rebuild and reinstall the wheel before running tests:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "setuptools>=77.0.3" "setuptools-scm>=8" wheel
python -m pip install -e . --no-build-isolation
```

To run the full regression test suite against a freshly built wheel:

```sh
python -m pip wheel --no-build-isolation --no-deps --no-index . -w dist
python -m pip install --no-index --no-deps --force-reinstall dist/typeast-*.whl
python -m unittest discover -s tests -v
```

- On Linux and macOS, activate the virtual environment with `source .venv/bin/activate`.
- Clear stale wheels in `dist/` before rebuilding so `dist/typeast-*.whl` matches the latest build.
- Git review tests require `git` on `PATH`.
- Desktop Microsoft Word export tests are opt-in and skipped by default. On Windows with Microsoft Word and `.[word]` installed, set `TYPEAST_TEST_WORD=1` to run them.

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
typeast inspect --builtins
typeast inspect renderers markdown --builtins --lang zh-CN
typeast inspect pipeline examples/pages/report.md --json
```

## Architecture boundaries

- `src/typeast/engine/` must stay independent and must not import `typeast.workspace`.
- Built-in extensions in `src/typeast/builtins/` register through the public `engine.register(...)` API.
- Core rendering and base DOCX generation must stay cross-platform; Windows desktop Word automation stays isolated under `requires_word=True` / `typeast[word]`.
- See [AGENTS.md](AGENTS.md) for the concise repository-specific development checklist.

## License

By contributing, you agree that your contributions will be licensed under the [Apache License 2.0](LICENSE).
