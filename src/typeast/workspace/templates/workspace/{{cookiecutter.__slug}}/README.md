# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

Edit the chapters in [manuscript/chapters](manuscript/chapters/) and publish them as one editable Word document. [manuscript/main.md](manuscript/main.md) is the recommended main entry setting chapter order (you can rename or add entries freely). The sample runs without desktop Word.

## First build

Use an active Python 3.10+ virtual environment. From this workspace root, install dependencies and the local package, then preflight and publish:

```sh
{% if cookiecutter.starter == 'renderer' -%}
python -m pip install -e .
typeast inspect renderers reading-note
{% else -%}
python -m pip install --pre typeast
{% endif -%}
typeast check manuscript/main.md
typeast publish manuscript/main.md
```

Open `output/main.docx`. The matching `output/main.build.json` records the build and may contain local paths. Both files are generated.

## Add a chapter

Create a new Markdown file under `manuscript/chapters/` such as `manuscript/chapters/results.md` (ordinary Markdown needs no front matter), then add `[Results](chapters/results.md){.compose}` as a paragraph separated by blank lines in [manuscript/main.md](manuscript/main.md) and publish again. For a standalone draft, run `typeast publish manuscript/chapters/results.md`. Adjust shared styles in [manuscript/defaults.yml](manuscript/defaults.yml).

## Customize the plugin & commands

{% if cookiecutter.starter == 'markdown' -%}
The sample uses built-in Markdown only. To enable the local plugin, run `python -m pip install -e .` and uncomment the two lines starting with `# plugins:` and `#   - factory:` in [workspace.yml](workspace.yml). Then add this block to [next-steps.md](manuscript/chapters/next-steps.md).
{% else -%}
[Next steps](manuscript/chapters/next-steps.md) uses the local plugin. Try changing the label or the Markdown inside the block.
{% endif %}
```markdown
::: {renderer="reading-note" label="Before the meeting"}
Bring **one passage** to share.
:::
```

Edit [renderers.py](src/{{ cookiecutter.__module }}/renderers.py) to change how the label is styled, and register new extensions in [__init__.py](src/{{ cookiecutter.__module }}/__init__.py) via `engine.register(...)`. You can also declare custom workspace CLI commands under `[project.scripts]` in [pyproject.toml](pyproject.toml).

Run `python -m unittest discover -s tests -v` to run the isolated plugin regression test in [tests/test_plugin.py](tests/test_plugin.py). See the [Typeast documentation](https://chrisis58.github.io/typeast/) and [plugin tutorial](https://chrisis58.github.io/typeast/extending/plugin-tutorial) for parsers, hooks, and layouts.
