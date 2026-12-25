# {{ cookiecutter.__slug }}

**English** · [简体中文](README.zh-CN.md)

Edit the two chapters in [pages](pages/) and publish them as one editable Word document. [The entry](pages/report.md) sets chapter order. The sample runs without desktop Word.

## First build

Use an active Python 3.10+ virtual environment with Typeast installed. If needed, install Typeast from a local checkout or run `python -m pip install "git+https://github.com/chrisis58/typeast.git"` with Git available. Run these commands from this workspace.

```sh
{% if cookiecutter.starter == 'renderer' -%}
python -m pip install -e ./plugin
typeast inspect renderers reading-note
{% endif -%}
typeast check pages/report.md
typeast publish pages/report.md
```

Open `output/report.docx`. The matching `output/report.build.json` records the build and may contain local paths. Both files are generated.

## Add a chapter

Copy [templates/chapter.md](templates/chapter.md) to `pages/results.md`. Edit the heading and text. Add `- [Results](results.md)` on its own line in [report.md](pages/report.md). Publish again. For a standalone draft, run `typeast publish pages/results.md`. Change shared styles in [defaults.yml](defaults.yml).

## Customize the renderer

{% if cookiecutter.starter == 'markdown' -%}
The sample uses built-in Markdown only. To try the optional plugin, run `python -m pip install -e ./plugin` and uncomment the two lines starting with `# plugins:` and `#   - factory:` in [workspace.yml](workspace.yml). Then add this block to [next-steps.md](pages/next-steps.md).
{% else -%}
[Next steps](pages/next-steps.md) uses the local plugin. Try changing the label or the Markdown inside the block.
{% endif %}
```markdown
::: {renderer="reading-note" label="Before the meeting"}
Bring **one passage** to share.
:::
```

Edit [renderers.py](plugin/src/{{ cookiecutter.__module }}/renderers.py) to change how the label is styled. To add a renderer, give its `@renderer` decorator a unique name, import the function in [__init__.py](plugin/src/{{ cookiecutter.__module }}/__init__.py) and pass it to `engine.register`. Select it with `renderer: your-name` in a chapter's front matter or `renderer="your-name"` on a Div.

Run `typeast inspect renderers reading-note` and repeat the build. Editable installation picks up Python edits on the next run. See the [extension guide](https://github.com/chrisis58/typeast/blob/main/EXTENDING.md) for parsers, hooks and layouts.
