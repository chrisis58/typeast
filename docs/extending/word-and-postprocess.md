# Postprocessing & Word Automation

Use [Write and Layout rules](./renderer) for selected native objects and section settings. For whole-document processing, Typeast provides cross-platform DOCX byte hooks (`post-render`, `pre-publish`), optional Windows desktop Word automation and `post-publish` actions.

## Byte postprocessors (`post-render` & `pre-publish`)

- Use **`@hook.post_render`** for cross-platform DOCX XML/style polish that should appear in both `typeast render` previews and final publications.
- Use **`@hook.pre_publish`** for final checks, Git comparison, or desktop Word steps that run only during `typeast publish`.

```python
from typeast import PostRenderContext, hook


@hook.post_render("inspect-size", summary="Record intermediate DOCX byte size.")
def inspect_size(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

| Stage | Key context attributes |
| --- | --- |
| `post-render` | `ctx.meta`, `ctx.data` (DOCX `bytes`), `ctx.log`, `ctx.report` |
| `pre-publish` | `ctx.data`, `ctx.entry`, `ctx.meta`, `ctx.input`, `ctx.render_bytes`, `ctx.state`, `ctx.profile`, `ctx.destination`, `ctx.config_path`, `ctx.writers`, `ctx.document` (open Word COM doc for ordinary Word hooks, else `None`), `ctx.log`, `ctx.report` |
| `post-publish` | `ctx.meta`, `ctx.workspace`, `ctx.profile`, `ctx.docx` (actual published `Path`), `ctx.build_report` (actual `.build.json` `Path`), `ctx.log`, `ctx.report` |

- Declare `@hook.pre_publish("name", read_only=True)` for read-only checks or side-effect hooks (like `close-output`); returning modified bytes fails publication, and `read_only=True` cannot be combined with `requires_word=True`.
- During `pre-publish`, `ctx.render_bytes(input="git:HEAD", profile=ctx.profile)` renders a second input through `post-render` without writing files. See [Metadata & CLI Options](./metadata-and-cli).
- Execution order is controlled strictly by the entry's `build` queues, never by plugin registration order.

## DOCX package integrity {#docx-integrity}

Typeast validates the generated DOCX—and any replacement bytes returned by a byte hook or Word step—before handing it downstream. Checks verify ZIP entries and CRCs, `[Content_Types].xml`, `_rels/.rels`, and `word/document.xml` root/body structure.

- **Footnote picture relationships**: Immediately after Pandoc generates the DOCX, the core writer checks [pictures in footnotes](../reference/docx-options#footnote-pictures) and repairs missing `word/_rels/footnotes.xml.rels` entries only when `word/_rels/document.xml.rels` uniquely identifies an existing internal media part under `word/media/`. Hooks that rewrite the DOCX must preserve these relationships.
- **Diagnostics**: Missing, duplicate, external, or conflicting relationships—or broken package structure—stop the build with `invalid_docx` pointing to `path`, `field` (the affected package part), and the image ID in `message`. A failure before publication leaves any previous DOCX and `.build.json` untouched.

## Windows Word automation (`requires_word=True`)

Desktop Word hooks require Windows, Microsoft Word, and `typeast[word]` (`pywin32`): install with `uv add "typeast[word]"`, `poetry add "typeast[word]"`, or `python -m pip install --pre "typeast[word]"`.

### Ordinary Word actions

```python
from typeast import hook


@hook.pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # Edit ctx.document in place and return None, or return replacement DOCX bytes.
    return None
```

Consecutive ordinary Word hooks share one Word session and save between steps.

### Iterative Word layout & field updates (`layout=True`)

A `@renderer.layout` rule sets section properties during rendering. Use `@hook.pre_publish(..., requires_word=True, layout=True)` when a task depends on Word’s actual pagination, such as splitting tables and updating the table of contents.

```python
from typeast import hook
from typeast.workspace import AppliedWordLayout


@hook.pre_publish("my-word-layout", requires_word=True, layout=True)
def my_word_layout(ctx):
    def paginate(saved_bytes, document):
        # Return:
        # - None if layout is stable,
        # - AppliedWordLayout(mirrored_bytes) for an in-place edit (no reopen), or
        # - new_docx_bytes to write and reopen the modified DOCX.
        return None

    return paginate
```

How the convergence loop works:

1. **Initial refresh**: Word refreshes all document stories, fields, and directories before the first callback.
2. **Layout passes**: Return `AppliedWordLayout(data)` to repaginate in place, or raw `bytes` to write and reopen (rely on live Word page positions during intermediate passes; set `accepts_loaded_docx` if you need the mirrored bytes). Default limit is 30 changes (`max_layout_changes` overrides it).
3. **Final refresh & verification**: Once stable, Word runs a full field/directory refresh, supports optional `page_number_verification` callbacks, and verifies final page counts and saved caches after reopening.

Detailed per-operation timings (`word_export.timings_seconds`), pass counts (`passes`, `field_update_passes`), and per-pass outcomes (`pass_history`) are written to the [build report](../reference/build-report). Word automation errors pinpoint the failing operation in `field` (e.g. `word.initial_pagination`, `word.save`).

## Post-publication actions (`@hook.post_publish`)

Post-publication hooks run after Typeast writes the DOCX (`ctx.docx`) and initial `.build.json` (`ctx.build_report`).

- Declare `requires_word=True` when the action launches Word (post-publish hooks manage their own Word session).
- Return `PostPublishResult(message, outputs=())` or `None`, listing any extra generated files in `outputs`.
- If an action fails, remaining actions stop and the command exits non-zero, while the published DOCX stays on disk and `.build.json` records the failure and structured `diagnostic` under `post_publish`.

### Report navigation checks {#navigation-checks}

To verify internal links or bookmarks on the final DOCX, write `ctx.report["word_navigation"]` in a `@hook.post_publish` hook:

```python
from typeast import hook


@hook.post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["word_navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["word_navigation"] = "passed" if count else "not-applicable"
```

Precedence is `failed` > `passed` > `not-applicable` (default `not-run`). Raise an exception when you want the failure to halt the queue and fail the CLI command.

### Reuse checks for new publications and existing DOCX files {#document-checks}

Keep your validation logic in a standalone function so both a `@hook.post_publish` hook and a direct CLI script can call it:

```python
from pathlib import Path
import sys

from docx import Document
from typeast import PostPublishResult, hook


def check_headings(path):
    doc = Document(path)
    count = sum(p.style.name == "Heading 1" for p in doc.paragraphs)
    if not count:
        raise ValueError("Missing a first-level heading")
    return count


@hook.post_publish("check-headings")
def check_report(ctx):
    ctx.report["headings"] = check_headings(ctx.docx)
    return PostPublishResult("Heading check passed")


if __name__ == "__main__":
    print(check_headings(Path(sys.argv[1])))
```

Register `check_report` in `Plugin.install(engine)` and add `check-headings` to `build.post-publish` (use a `read_only=True` `@hook.pre_publish` hook instead if the check must block writing the DOCX). To re-check an existing file without rebuilding, run `python src/my_plugin/checks.py output/report.docx`.

## Output locking & atomic publishing

- Place disposable outputs under `output-dir`; [`typeast clean`](../reference/cli#clean) empties the entire directory regardless of `.build.json`.
- `render` and `publish` can run concurrently; cleanup acquires an exclusive lock (`.typeast/locks/outputs.lock`) and skips if a build is active.
- Each publication locks its destination path, validates JSON serializability of `.build.json` before replacing the DOCX, falls back to a numbered filename (`report-1.docx`) if locked by Word or another process, and attempts rollback if writing the initial report fails.
