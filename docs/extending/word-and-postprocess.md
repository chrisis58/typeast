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
| `post-render` | `ctx.meta`, `ctx.data` (DOCX `bytes`), `ctx.warn()`, `ctx.log`, `ctx.report` |
| `pre-publish` | `ctx.data`, `ctx.entry`, `ctx.meta`, `ctx.input`, `ctx.render_bytes`, `ctx.state`, `ctx.profile`, `ctx.destination`, `ctx.config_path`, `ctx.writers`, `ctx.document` (open Word COM doc for ordinary Word hooks, else `None`), `ctx.warn()`, `ctx.log`, `ctx.report` |
| `post-publish` | `ctx.meta`, `ctx.workspace`, `ctx.profile`, `ctx.docx` (actual published `Path`), `ctx.build_report` (actual `.build.json` `Path`), `ctx.warn()`, `ctx.log`, `ctx.report` |

- A byte hook must return DOCX `bytes`, even if unchanged. For a `@hook.pre_publish("name", read_only=True)` check, return `ctx.data` directly. Changes raise `read_only_violation`. A read-only declaration cannot be combined with `requires_word=True`.
- During `pre-publish`, `ctx.render_bytes(input="git::HEAD", profile=ctx.profile)` renders a second input through `post-render` without writing files. See [Metadata & CLI Options](./metadata-and-cli).
- The entry’s effective queues determine execution order. During `pre-publish`, `ctx.state` is shared only by calls to the same named hook in this build. `ctx.writers` lists all non-read-only pre-publish steps. Use `ctx.destination` for the intended path and `ctx.docx` in `post-publish` for the final path.

## DOCX package integrity {#docx-integrity}

Typeast validates the generated DOCX—and any replacement bytes returned by a byte hook or Word step—before handing it downstream. Checks verify ZIP entries and CRCs, `[Content_Types].xml`, `_rels/.rels`, and `word/document.xml` root/body structure.

- **Footnote picture relationships**: Immediately after Pandoc generates the DOCX, the core writer checks [pictures in footnotes](../reference/docx-options#footnote-pictures) and repairs missing `word/_rels/footnotes.xml.rels` entries only when `word/_rels/document.xml.rels` uniquely identifies an existing internal media part under `word/media/`. Hooks that rewrite the DOCX must preserve these relationships.
- `invalid_docx` identifies structural damage, unresolved footnote pictures or [broken native chart references](../reference/docx-options#chart-relationships). Check `field` for the affected part and `message` for details. An unreadable embedded image can instead produce a non-blocking `invalid_image` warning. Failure before publication preserves the previous final DOCX and report.

## Windows Word automation (`requires_word=True`)

Desktop Word hooks require Windows, Microsoft Word and the `word` extra (pywin32). Keep the version range used by the workspace. For a starter project, use `uv add "typeast[word]>=0.2.0a14.dev0,<0.3"`, `poetry add "typeast[word]>=0.2.0a14.dev0,<0.3"` or `python -m pip install --pre "typeast[word]>=0.2.0a14.dev0,<0.3"`.

`typeast inspect pipeline manuscript/main.md --json` reports `requires_word` from the selected queues. It does not launch Word or check the installation.

### Ordinary Word actions

```python
from typeast import hook


@hook.pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # Edit ctx.document in place and return None, or return replacement DOCX bytes.
    return None
```

Consecutive ordinary Word hooks share a session. Word repaginates and saves in-place edits between callbacks. Changed replacement bytes cause a reopen. An ordinary action does not request the iterative field refresh below. Schedule [`word-update`](/builtins/word-update) after edits if fields need refreshing.

In `hooks.pre-publish`, each action has its own status, duration and `report`. The first call in each session also carries `word_session`. Its `word_actions` counts consecutive callbacks in the session and `timings_seconds` covers the whole session.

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

The outer hook receives `ctx.data` and `ctx.document` is `None`. It returns the pagination callback shown above, or `None` for the default update. Typeast can skip starting Word when there is no callback and no `TOC` field to update. A queued `word-update` supplies a callback even when the document has no `TOC` fields.

1. **Initial refresh**: Word paginates, updates fields across all stories (including TOCs and lists of figures), and saves before the first callback.
2. **Layout loop**: Return `None` when stable, `AppliedWordLayout(mirrored_bytes)` after editing `document` in place, or new DOCX `bytes` to write and reopen (returning unchanged bytes raises `invalid_docx`).
3. **Final verification**: Once stable, Word refreshes fields again, compares page counts and `TOC` results across passes, and reopens read-only to confirm cached results.

Optional attributes on `paginate`: `max_layout_changes` (default `30`), `accepts_loaded_docx = True` (reuse loaded bytes between layout-only passes), and `page_number_verification = True` (verify page numbers only when non-TOC fields are stable).

Find the pagination hook in `hooks.pre-publish` in the [build report](../reference/build-report#hook-records). Its `report` records `pages`, operation timings in `timings_seconds`, counts in `passes` and `field_update_passes`, and outcomes in `pass_history`. Values explicitly set in `ctx.report` take precedence over Word defaults with the same keys. For Word automation errors, `field` identifies the operation, such as `word.initial_pagination` or `word.save`.

## Post-publication actions (`@hook.post_publish`) {#post-publish-result}

Post-publication hooks run after Typeast writes the DOCX (`ctx.docx`) and initial `.build.json` (`ctx.build_report`).

- Declare `requires_word=True` when the action launches Word (post-publish hooks manage their own Word session).
- Return `None` to omit the result fields or `PostPublishResult("Checked")` for a message alone. After saving a file, return `PostPublishResult("Saved", (path,))`. The trailing comma makes a one-item tuple.
- `message` must be a string. `outputs` must be a tuple of `pathlib.Path` objects and defaults to `()`. The message and paths must be encodable as UTF-8. Paths cannot contain a null character (`NUL`). The plugin saves the files. Typeast registers the paths in order without checking for file existence.
- An invalid return value produces `invalid_post_publish_result`. Its `field` locates the problem, for example `result.outputs[1]` for the second path. Typeast omits the entire result for that call. It checks `ctx.report` separately, so the [build report](../reference/build-report#hook-records) and CLI still list files from a valid result if statistics fail validation.
- A failed action stops the queue and returns a nonzero exit code. The DOCX stays on disk. When the report update succeeds, `hooks.post-publish` contains the failed action’s `diagnostic`. If the update also fails, the CLI lists the action error first, followed by any related errors and the report diagnostic.

### Report navigation checks {#navigation-checks}

This example checks explicit internal hyperlinks in `word/document.xml` against the bookmarks in the same part. It excludes relationship-based links, field instructions and other parts such as headers. Set `ctx.report["navigation"]` to report the result.

```python
from xml.etree import ElementTree
from zipfile import ZipFile
from typeast import hook


def check_targets(path):
    with ZipFile(path) as package:
        root = ElementTree.fromstring(package.read("word/document.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    names = {item.get(w + "name") for item in root.iter(w + "bookmarkStart")}
    targets = [item.get(w + "anchor") for item in root.iter(w + "hyperlink")
               if item.get(w + "anchor") and not item.get(rel_id)]
    return len(targets), set(targets) - names


@hook.post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["navigation"] = "passed" if count else "not-applicable"
```

Check that `check-links` completed in `hooks.post-publish` before reading `report.navigation`. An absent entry means the check did not run. Inspect repeated calls separately. Writing `failed` to `ctx.report` only records data. Raise an exception to stop the queue and fail the command.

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

Register `check_report` in `Plugin.install(engine)` and add `check-headings` to `build.post-publish`. To check a saved file again, run `python src/my_plugin/checks.py output/report.docx`. To block publication before the DOCX is written, use `@hook.pre_publish` with `read_only=True`. Import `BytesIO` from `io`, call `check_headings(BytesIO(ctx.data))` and return the original `ctx.data` on success.

## Output locking & atomic publishing

- Place disposable outputs under `output-dir`; [`typeast clean`](../reference/cli#clean) empties the entire directory regardless of `.build.json`.
- `parse -o`, `render` and `publish` hold a shared workspace lock while writing outputs. Cleanup uses an exclusive lock (`.typeast/locks/outputs.lock`) and skips a busy workspace. A plain `parse` does not acquire this output lock.
- Typeast locks the destination and validates report data before replacing the DOCX. When Word or another process holds the target, read `ctx.docx` and `ctx.build_report` to find the numbered pair. The [`output_renamed` warning](../reference/build-report#diagnostic-codes) records both DOCX paths.
