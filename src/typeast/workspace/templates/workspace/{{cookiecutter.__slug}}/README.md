# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

{% if cookiecutter.starter == 'plugin' -%}
A Typeast plugin package with three reading rules: `transform::reading-note` (label), `write::note-body` (12 pt indent on direct child paragraphs), and `layout::reading-header` (header for `.reading-page`). Edit [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) and register extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py).
{% else -%}
Write chapters in [manuscript/chapters](manuscript/chapters/), order them in [main.md](manuscript/main.md), and configure shared styles in [defaults.yml](manuscript/defaults.yml). Runs without desktop Word.

- **`parse`** — runs through `post-parse` and validates parameters (writes no file by default).
- **`render`** — writes an intermediate DOCX to an unused path (default `output/intermediate/main.docx`).
- **`publish`** — writes the final DOCX and `.build.json` report.
{% if cookiecutter.starter == 'combined' %}
Includes local rules `transform::reading-note`, `write::note-body` (12 pt indent), and `layout::reading-header`, enabled via [the reading preset](src/{{ cookiecutter.__module }}/presets/reading.yml).
{% endif -%}
{% endif %}
## Get started

Requires Python 3.10+ and `{{ cookiecutter._typeast_requirement }}`. Run commands from the project root.

### uv (recommended)

```sh
{% if cookiecutter.starter != 'manuscript' -%}
uv run typeast inspect renderer transform::reading-note
uv run python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
uv run typeast parse manuscript/main.md
uv run typeast render manuscript/main.md
uv run typeast publish manuscript/main.md
{% endif -%}
```

Commit `uv.lock` and sync on other machines with `uv sync --locked`.

### Conda or venv + pip

In a fresh environment, {% if cookiecutter.starter == 'manuscript' %}install Typeast with `python -m pip install --pre "{{ cookiecutter._typeast_requirement }}"`.{% else %}install the package with `python -m pip install -e .`.{% endif %}

```sh
{% if cookiecutter.starter != 'manuscript' -%}
typeast inspect renderer transform::reading-note
python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
typeast parse manuscript/main.md
typeast render manuscript/main.md
typeast publish manuscript/main.md
{% endif -%}
```

### Poetry 2

```sh
poetry install --no-root
{% if cookiecutter.starter != 'manuscript' -%}
poetry run typeast inspect renderer transform::reading-note
poetry run python -m unittest discover -s tests -v
{% endif -%}
{% if cookiecutter.starter != 'plugin' -%}
poetry run typeast parse manuscript/main.md
poetry run typeast render manuscript/main.md
poetry run typeast publish manuscript/main.md
{% endif -%}
```

In the commands below, replace `uv run` with `poetry run`, or omit it in an active Conda/venv environment.

## Inspect & debug

- **Export Pandoc JSON**: {% if cookiecutter.starter == 'plugin' %}`typeast parse entry.md -o output/main.ast.json --json` (in a consuming workspace){% else %}`uv run typeast parse manuscript/main.md -o output/main.ast.json --json`{% endif %} writes standard Pandoc JSON to a new file and prints diagnostics to stdout. Check `output` before retrying. The file can survive a failure while closing the input.
- **Preview pipeline**: {% if cookiecutter.starter == 'plugin' %}`typeast inspect pipeline entry.md --json`{% else %}`uv run typeast inspect pipeline manuscript/main.md --json`{% endif %} checks `coverage.executed` / `coverage.planned`, `warnings`, and `diagnostics`. Add `--final` to confirm preview conflicts on the transformed AST.
- With `--json`, `init`, `parse`, `inspect`, `render` and `publish` write one UTF-8 JSON result to stdout. Exit `2` reports `invalid_arguments`.
- For `render` and `publish`, read `stage`, `outputs`, `warnings` and `diagnostics` even on failure. If `output_renamed` appears, open the numbered DOCX and matching report listed in `outputs`. A failed report update can leave `status` at `running`.
{% if cookiecutter.starter != 'plugin' %}
> `uv run typeast clean` deletes everything inside `output/`, including manual edits. Preview first with `uv run typeast clean --dry-run`.

## Output & chapters

- Open `output/main.docx` and check `schema_version` (3), `status`, `warnings` and `hooks` in `output/main.build.json`. Use the full identifiers in `renderer.transform`, `renderer.write` and `renderer.layout` to look up definitions in `renderer.definitions`. Keep manual edits outside `output/`. Use `--keep-intermediate` to retain the pre-publication draft.
- **Add a chapter**: Create `manuscript/chapters/results.md`, add `[Results](chapters/results.md){.compose}` as its own paragraph in [main.md](manuscript/main.md), or publish it standalone with `uv run typeast publish manuscript/chapters/results.md`.
- **Git review (optional)**: {% if cookiecutter.starter == 'combined' %}List both `{{ cookiecutter.__module }}::presets/reading.yml` and `typeast::presets/review.yml` under `include:` in `manuscript/defaults.yml`{% else %}Add `include: typeast::presets/review.yml` to `manuscript/defaults.yml`{% endif %}, then run `uv run typeast publish manuscript/main.md --profile review -o output/review.docx`.
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## Plugin basics

- **Imports**: Import `renderer`, `hook`, `toolkit`, and `read_source` from `typeast`; use `typeast.builtins` for Markdown helpers (`parse_markdown`) and `typeast.workspace` for `parse`, `ParsedDocument`, `render_bytes`, and `publish`.
- **Rules & hooks**: Declare rules with `@renderer.transform`, `@renderer.write`, and `@renderer.layout` (register in `Plugin.install(engine)`), and whole-document callbacks with `@hook.post_render` (queued via `build.post-render`). Validate labels with `toolkit.text(..., nonempty=True)`.
- **AST inspection & resume**: Call `tree = parse(source)` and `read_source(source, tree)` for scoped lookups, or serialize with `tree.to_json()` / `ParsedDocument.from_json(...)` to resume `render_bytes(...)` in another process.
- Snapshots record local resource fingerprints. Keep image targets relative in `post-parse`. Use `ctx.resource_base` to locate files and recreate temporary images in `pre-render` when needed. Clean up after the Writer has embedded them.
- **Tests**: Run `uv run python -m unittest discover -s tests -v` ([test_plugin.py](tests/test_plugin.py)).
{% endif -%}
{% if cookiecutter.starter == 'combined' %}
## Local customization

[Next steps](manuscript/chapters/next-steps.md) exercises `reading-note`. Override the label in `manuscript/defaults.yml` (`params.transform.reading-note.label`), per run with `--note-label "Discussion"`, or locally on a Div.
{% elif cookiecutter.starter == 'plugin' %}
## Use in another workspace

Build with `uv build --wheel` (ensuring [the reading preset](src/{{ cookiecutter.__module }}/presets/reading.yml) is packaged), install in the target environment, and declare the plugin in `pyproject.toml`:

```toml
[[tool.typeast.plugins]]
factory = "{{ cookiecutter.__module }}::Plugin"
```

Then include `{{ cookiecutter.__module }}::presets/reading.yml` in an entry file and override defaults with `--note-label "Discussion"`.
{% endif %}
See [AGENTS.md](AGENTS.md) for detailed agent conventions and [Typeast documentation](https://chrisis58.github.io/typeast/) for the full reference.
