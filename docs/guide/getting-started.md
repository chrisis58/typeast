# Quick Start

Turn two Markdown chapters into one editable Word document. You’ll need Python 3.10+. Typeast includes Pandoc, and the sample builds without Microsoft Word.

## 1. Create a workspace

Open an empty directory such as `my-report` in your terminal. We recommend [uv](https://docs.astral.sh/uv/getting-started/installation/). Choose one environment and run its commands.

::: code-group

```sh [uv (recommended)]
uvx typeast init .
```

```sh [Conda]
conda create -n my-report python=3.12 pip
conda activate my-report
python -m pip install --pre typeast
typeast init .
```

```bash [venv · Bash / Zsh]
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre typeast
typeast init .
```

```powershell [venv · PowerShell]
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --pre typeast
typeast init .
```

```sh [Poetry 2]
poetry init -n
poetry add typeast --allow-prereleases
poetry run typeast init .
```

:::

`init .` creates a manuscript workspace in the current directory by default. Here are the main files you’ll edit. Select `main.md` to see the chapter order or `overview.md` to preview the first chapter.

::: code-group

```text [Workspace preview]
my-report/
├── pyproject.toml          # Workspace settings
└── manuscript/
    ├── main.md             # Document entry
    ├── defaults.yml        # Shared styles
    └── chapters/
        ├── overview.md     # Project overview
        └── next-steps.md   # Next steps
```

```markdown [main.md]
[Project overview](chapters/overview.md){.compose}

[Next steps](chapters/next-steps.md){.compose}
```

```markdown [overview.md]
# Project overview

Our community library runs a weekly reading group. Readers choose a book on Monday and share their notes at the weekend.

| Day | Activity |
| --- | --- |
| Monday | Choose a book |
| Saturday | Discuss the book |
```

:::

## 2. Publish the document

From the workspace root, publish `manuscript/main.md` to combine both chapters.

::: code-group

```sh [uv]
uv run typeast publish manuscript/main.md
```

```sh [Conda / venv]
typeast publish manuscript/main.md
```

```sh [Poetry 2]
poetry run typeast publish manuscript/main.md
```

:::

Open **`output/main.docx`**. You’ll see a reading group schedule under “Project overview”, followed by “Next steps”. Typeast also writes a [build report](../reference/build-report) to `output/main.build.json`.

## 3. Edit the first chapter

Change line 1 of `manuscript/chapters/overview.md` to `# Community reading group`, save, close the DOCX, and rerun the publish command to see the updated heading.

> Keep lasting edits in Markdown or `manuscript/defaults.yml`—republishing overwrites `output/main.docx`. To validate without writing a DOCX, replace `publish` with [`parse`](../reference/cli#parse).

Next, [add a chapter](./writing-and-composition), [adjust page styles](./styling-and-layout), or try a [journal article](../examples/article), [multi-volume bid](../examples/tender) or [software manual](../examples/manual).
