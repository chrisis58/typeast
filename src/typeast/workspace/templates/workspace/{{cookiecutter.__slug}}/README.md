# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

Edit the chapters in [manuscript/chapters](manuscript/chapters/) and publish them as one editable Word document. [manuscript/main.md](manuscript/main.md) is the recommended main entry setting chapter order (you can rename or add entries freely). The sample runs without desktop Word.

## First build

Use [uv](https://docs.astral.sh/uv/) and Python 3.10+ from this workspace root. If you generated this workspace from an unreleased checkout, first run `uv add --editable ../typeast` with the path to that checkout.

```sh
uv sync
{% if cookiecutter.starter == 'renderer' -%}
uv run typeast inspect renderers reading-note
{% endif -%}
uv run typeast check manuscript/main.md
uv run typeast publish manuscript/main.md
```

Set workspace paths and register plugins under `[tool.typeast]` in [pyproject.toml](pyproject.toml). Keep shared styles and build profiles in [manuscript/defaults.yml](manuscript/defaults.yml).

Commit `uv.lock` alongside `pyproject.toml`. On another machine, use `uv sync --locked` to recreate the environment.

Open `output/main.docx`. The matching `output/main.build.json` records the build and may contain local paths. Both files are generated.

## Add a chapter

Create a new Markdown file under `manuscript/chapters/` such as `manuscript/chapters/results.md` (ordinary Markdown needs no front matter), then add `[Results](chapters/results.md){.compose}` as a paragraph separated by blank lines in [manuscript/main.md](manuscript/main.md) and publish again. For a standalone draft, run `uv run typeast publish manuscript/chapters/results.md`. Adjust shared styles in [manuscript/defaults.yml](manuscript/defaults.yml).

## Customize the plugin & commands

{% if cookiecutter.starter == 'markdown' -%}
The sample uses built-in Markdown only. To enable the local plugin, run `uv sync` and uncomment the `[[tool.typeast.plugins]]` and `factory` lines in [pyproject.toml](pyproject.toml). Then add this block to [next-steps.md](manuscript/chapters/next-steps.md).
{% else -%}
[Next steps](manuscript/chapters/next-steps.md) uses the local plugin. Try changing the label or the Markdown inside the block.
{% endif %}
```markdown
::: {renderer="reading-note" label="Before the meeting"}
Bring **one passage** to share.
:::
```

Edit [renderers.py](src/{{ cookiecutter.__module }}/renderers.py) to change how the label is styled, and register new extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) via `engine.register(...)`. You can also declare custom workspace CLI commands under `[project.scripts]` in [pyproject.toml](pyproject.toml).

Run `uv run python -m unittest discover -s tests -v` to run the isolated plugin regression test in [tests/test_plugin.py](tests/test_plugin.py). See the [Typeast documentation](https://chrisis58.github.io/typeast/) and [plugin tutorial](https://chrisis58.github.io/typeast/extending/plugin-tutorial) for parsers, hooks, and layouts.
