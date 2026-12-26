# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

Edit the chapters in [manuscript/chapters](manuscript/chapters/) and publish them as one editable Word document. [manuscript/main.md](manuscript/main.md) sets the chapter order. The sample runs without desktop Word.

## First build

Run commands from the workspace root with Python 3.10+. Pass the Markdown template to each document command. Keep shared styles and profiles in [manuscript/defaults.yml](manuscript/defaults.yml).

### uv (recommended)

```sh
{% if cookiecutter.starter == 'renderer' -%}
uv run typeast inspect renderers reading-note
{% endif -%}
uv run typeast check manuscript/main.md
uv run typeast publish manuscript/main.md
```

`uv run` syncs project dependencies on first use. Commit `uv.lock` if you use uv. Run `uv sync --locked` to reproduce that environment on another machine. For an unreleased Typeast checkout, run `uv add --editable ../typeast` first, adjusting the path to your checkout.

### Conda or venv + pip

Reuse the environment where you ran `typeast init .`. For a fresh clone, choose one environment and skip initialization.

- **Conda** — run `conda create -n {{ cookiecutter.__slug }} python=3.12 pip` and `conda activate {{ cookiecutter.__slug }}`.
- **venv** — run `python -m venv .venv` and activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash or Zsh.

If the environment already includes Typeast, run the commands below. For a clone that uses the template's packaging settings, `python -m pip install -e .` installs the project and its dependencies.

```sh
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

### Poetry 2

Skip the first command if you just added Typeast with Poetry. In a fresh clone it installs dependencies from `pyproject.toml` using `poetry.lock` when present. Commit `poetry.lock`.

```sh
poetry install --no-root
poetry run typeast check manuscript/main.md
poetry run typeast publish manuscript/main.md
```

For the examples below, replace `uv run` with `poetry run` for Poetry or omit it in an active Conda or venv environment.

Open `output/main.docx`. Review `output/main.build.json` for build details and local paths before sharing it.

## Add a chapter

Create a new Markdown file under `manuscript/chapters/` such as `manuscript/chapters/results.md` (ordinary Markdown needs no front matter), then add `[Results](chapters/results.md){.compose}` as a paragraph separated by blank lines in [manuscript/main.md](manuscript/main.md) and publish again. For a standalone draft, run `uv run typeast publish manuscript/chapters/results.md`. Adjust shared styles in [manuscript/defaults.yml](manuscript/defaults.yml).

## Customize the plugin & commands

{% if cookiecutter.starter == 'markdown' -%}
The sample uses built-in Markdown only. To enable the local plugin, uncomment `[[tool.typeast.plugins]]`, `factory` and `path` in [pyproject.toml](pyproject.toml). Then add this block to [next-steps.md](manuscript/chapters/next-steps.md).
{% else -%}
[Next steps](manuscript/chapters/next-steps.md) uses the local plugin. Try changing the label or the Markdown inside the block.
{% endif %}
```markdown
::: {renderer="reading-note" label="Before the meeting"}
Bring **one passage** to share.
:::
```

`path = "src"` lets Typeast load the plugin directly from the workspace's `src/` directory without installing the workspace package. Use relative imports within the plugin. Edit [renderers.py](src/{{ cookiecutter.__module }}/renderers.py) to change styles and register extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) via `engine.register(...)`.

`typeast init .` keeps existing dependencies and packaging settings. To distribute the plugin or expose standalone commands via `[project.scripts]`, configure package discovery in your build backend and install the project.

Use `uv run python -m unittest discover -s tests -v` to run the isolated plugin regression test in [tests/test_plugin.py](tests/test_plugin.py). See the [Typeast documentation](https://chrisis58.github.io/typeast/) and [plugin tutorial](https://chrisis58.github.io/typeast/extending/plugin-tutorial) for parsers, hooks, and layouts.
