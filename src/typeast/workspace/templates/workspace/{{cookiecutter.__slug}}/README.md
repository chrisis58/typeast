# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

{% if cookiecutter.starter == 'plugin' -%}
This package provides three reading rules. Edit [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) to change the label style and register extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py). Tests create temporary documents.
{% else -%}
Write chapters in [manuscript/chapters](manuscript/chapters/), order them in [main.md](manuscript/main.md) and adjust shared styles in [defaults.yml](manuscript/defaults.yml). The sample runs without desktop Word.

Choose one command per build. `parse` runs through `post-parse` and checks source parameters. By default it writes no file. `render` writes an intermediate DOCX after `post-render`. `publish` runs through `post-publish` and writes the final DOCX and report. Each command includes the earlier phases. The default draft path `output/intermediate/main.docx` must be unused. To keep a previous draft, choose another path with `-o`.
{% endif %}
{% if cookiecutter.starter != 'manuscript' -%}
`transform::reading-note` adds a label, `write::note-body` indents paragraphs and `layout::reading-header` sets the header for `.reading-page`. The reading preset adds this class to the entry.

Run `typeast inspect renderer transform::reading-note --json` to see the selector and CLI flags. If only one type uses the name, `typeast inspect renderer reading-note` works too. Scripts should use `detail.identifier`, which always includes the type.
{% endif %}
## Get started

Use Python 3.10+ and `{{ cookiecutter._typeast_requirement }}`. If you ran `init .` in an existing Python project, check its dependencies. Typeast preserves them. Run the commands for one environment from the project root.

For scripts, add `--json` to `init`, `parse` or `inspect`. Read the single JSON object on stdout even when the command fails. Exit code `2` with `invalid_arguments` means you need to correct the command line.

{% if cookiecutter.starter == 'plugin' %}In a consuming workspace, run `typeast parse entry.md -o output/main.ast.json --json` with its actual entry path.{% else %}To inspect the assembled AST, run `uv run typeast parse manuscript/main.md -o output/main.ast.json --json`.{% endif %} `-o` writes standard Pandoc JSON to a new file. Choose another path for a second export. `--json` sends diagnostics and paths to stdout.

{% if cookiecutter.starter == 'plugin' %}In a consuming workspace, run `typeast inspect pipeline entry.md --json` with its actual entry path.{% else %}To check the plan, run `uv run typeast inspect pipeline manuscript/main.md --json`.{% endif %} Read `coverage.executed` and `coverage.planned` to see how far inspection went. Preview conflicts in `warnings` can change after Transform. Add `--final` to check them on the transformed tree. This runs AST callbacks and leaves DOCX creation to the build. If inspection fails, review all `diagnostics` together.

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

Commit `uv.lock` and use `uv sync --locked` to reproduce the environment on another machine.

### Conda or venv + pip

Reuse the active environment. In a fresh environment, {% if cookiecutter.starter == 'manuscript' %}install Typeast with `python -m pip install --pre "{{ cookiecutter._typeast_requirement }}"`.{% else %}use `python -m pip install -e .` to install the project and dependencies with the default packaging settings.{% endif %}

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

In the remaining examples, replace `uv run` with `poetry run` for Poetry or omit it in an active Conda or venv environment.
{% if cookiecutter.starter != 'plugin' %}
> `uv run typeast clean` empties `output/`, including files edited in Word. Save copies you want to keep elsewhere. Use `uv run typeast clean --dry-run` to preview the paths.

## Add a chapter

Open `output/main.docx` to see the result. The report in `output/main.build.json` groups calls under `renderer.transform`, `renderer.write` and `renderer.layout`. Check `schema_version` before reading the report. `typeast_version` identifies the engine that produced it.

Create `manuscript/chapters/results.md` and add `[Results](chapters/results.md){.compose}` as a separate paragraph in [main.md](manuscript/main.md). Run `uv run typeast publish manuscript/chapters/results.md` to publish just that chapter.
{% endif -%}
{% if cookiecutter.starter == 'manuscript' %}
## Optional review profile

Add `include: typeast::presets/review.yml` to `manuscript/defaults.yml` for a `review` profile. Inspect the queue with `uv run typeast inspect pipeline manuscript/main.md --profile review`. Normal builds keep their current queues.
{% endif -%}
{% if cookiecutter.starter != 'manuscript' %}
## Python imports

Use `from typeast import hook, renderer, toolkit`. The example uses `@renderer.transform` for the label, `@renderer.write` for paragraph indentation and `@renderer.layout` for the header. To run a callback on the whole DOCX, declare it with `@hook.post_render`.

Register the decorated functions on the pipeline passed to `Plugin.install(engine)`. Selectors activate rules. Give each rule a unique `name` within its stage. Use a shared `key` for alternatives. To schedule a registered hook, list its name under `build.post-render` in the entry or its defaults.

The note rule reads the effective label through `ctx.meta.param("label", fallback)` and checks it with `toolkit.text(..., nonempty=True)`. Strings and numbers work as labels. A blank string or boolean raises an error naming `reading-note.label`. Use `toolkit.plain(node)` to extract text from a Pandoc node.

Use `from typeast.builtins import parse_markdown` for a Markdown fragment. For other Pandoc formats use `from typeast import pandoc`. The [plugin test](tests/test_plugin.py) uses `from typeast.workspace import publish` to render a temporary workspace.

To inspect the in-memory AST after `post-parse`, import `parse` from `typeast.workspace` and call `tree = parse(source)`. Import `read_source` from `typeast` and query `read_source(source, tree)` for source paths and local parameters.
{% endif -%}
{% if cookiecutter.starter == 'combined' %}
## Customize the local plugin

[Next steps](manuscript/chapters/next-steps.md) uses `reading-note`. Edit [renderer.py](src/{{ cookiecutter.__module }}/renderer.py) to change the style and register extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py). Typeast loads the plugin directly via `path = "src"`. Use relative imports within the package.

`manuscript/defaults.yml` loads [the reading preset](src/{{ cookiecutter.__module }}/presets/reading.yml) with `include: {{ cookiecutter.__module }}::presets/reading.yml`. Set `params.transform.reading-note.label` in the same defaults file for a local override. Run `uv run typeast publish manuscript/main.md --note-label "Discussion"` to change it for one build. An explicit `label` on a Div wins. When both are absent, the transform rule reads `provide.reading.label` and finally uses its built-in label.
{% elif cookiecutter.starter == 'plugin' %}
## Use the package in another workspace

Use `path = "src"` for local development. Build the plugin with `uv build --wheel`. If you initialized an existing project, first check that its build backend includes [the reading preset](src/{{ cookiecutter.__module }}/presets/reading.yml) as package data. Install the wheel in the destination workspace’s Python environment and add this declaration to its `pyproject.toml`.

```toml
[[tool.typeast.plugins]]
factory = "{{ cookiecutter.__module }}::Plugin"
```

Use the Python package name in the entry front matter to load the preset. For one build, override `params.transform.reading-note.label` with `--note-label "Discussion"`. A `label` on a Div still takes precedence.

```markdown
---
include: {{ cookiecutter.__module }}::presets/reading.yml
---

::: {.reading-note}
Bring **one passage** to share.
:::
```
{% endif %}
[Typeast documentation](https://chrisis58.github.io/typeast/)
