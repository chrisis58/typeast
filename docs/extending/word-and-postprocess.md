# Postprocessing & Word Automation

Typeast separates fast, cross-platform DOCX byte processing (`post-render`, `pre-publish`) from Windows desktop Microsoft Word automation (`requires_word=True`, `layout=True`) and post-publication actions (`post-publish`).

## Byte postprocessors (`post-render` & `pre-publish`)

Use `@post_render` for DOCX formatting that should appear in both `typeast render` previews and final publications. Use `@pre_publish` for checks, Git comparison, or Word steps that run only during `typeast publish`.

```python
from typeast import PostRenderContext, post_render


@post_render("inspect-size", summary="Record intermediate DOCX byte size.")
def inspect_size(ctx: PostRenderContext) -> bytes:
    ctx.report["bytes"] = len(ctx.data)
    return ctx.data
```

| Stage | Available context attributes |
| --- | --- |
| `post-render` | `ctx.meta`, `ctx.data` (DOCX `bytes`), `ctx.log`, `ctx.report` |
| `pre-publish` | `ctx.data`, `ctx.entry` (`Path`), `ctx.meta`, `ctx.input`, `ctx.render_bytes`, `ctx.state`, `ctx.profile`, `ctx.destination` (planned `Path`), `ctx.config_path`, `ctx.writers` (tuple of non-`read_only` writer names in order), `ctx.document` (Word COM doc for ordinary Word hooks, else `None`), `ctx.log`, `ctx.report` |
| `post-publish` | `ctx.meta`, `ctx.workspace`, `ctx.profile`, `ctx.docx` (actual published `Path`), `ctx.build_report` (actual `.build.json` `Path`), `ctx.log`, `ctx.report` |

All three phases see the entry fields after `pre-render`, including edits to the source and AST. Read ordinary fields through `ctx.meta`, the hook’s private options through `ctx.meta.param("key")` and shared values through `ctx.meta.inject("key", default=None)`. Each callback receives an independent view. During `pre-publish`, `ctx.render_bytes(input="git:HEAD", profile=ctx.profile)` renders a second input through `post-render` only. See [metadata and CLI options](./metadata-and-cli).

- Declare `@pre_publish("name", read_only=True)` for read-only validators or side-effect steps like `close-output` that must not alter DOCX bytes (returning modified bytes fails publication; cannot be combined with `requires_word=True`).
- Execution order is controlled strictly by the entry's `build.pre-publish` list (plugin registration order does not schedule hooks).

## DOCX package checks {#docx-integrity}

`render_docx()`, workspace rendering and publishing check the generated DOCX. When a byte hook or Word step replaces the document, Typeast checks the new bytes before the next consumer receives them. Checks cover ZIP entries and CRCs, the main content type in `[Content_Types].xml`, the internal main-document relationship in `_rels/.rels`, and the document root and body in `word/document.xml`. Use a separate verification step for layout, pagination or field results.

The core writer checks [pictures in footnotes](../reference/docx-options#footnote-pictures) once, immediately after Pandoc generates the DOCX. It resolves each embedded image ID in `word/_rels/footnotes.xml.rels` first. Only a missing ID can be copied from `word/_rels/document.xml.rels`, and only if it identifies one internal image backed by an existing image part under `word/media/`. A hook that replaces the DOCX must preserve these relationships.

For a missing, duplicate, external or conflicting image relationship, `invalid_docx` identifies the source in `path`, the affected package part in `field` and the image ID in `message`. For instance, if `rId7` is missing from both tables, inspect `word/footnotes.xml` for `r:embed="rId7"` and check the two tables and the target media file.

For example, a hook that writes only `word/document.xml` to a new ZIP stops the build with `invalid_docx`. The `field` points to the missing `[Content_Types].xml`. A failure before publication leaves the previous DOCX and build report in place. A `post-publish` failure happens after publication. It stops subsequent actions and adds a structured diagnostic to the existing report's `post_publish` records.

## Windows Word automation (`requires_word=True`)

Desktop Word hooks require Windows, Microsoft Word, and `typeast[word]` (`pywin32`). Install the optional dependencies with `uv add "typeast[word]"`, `poetry add "typeast[word]"` or `python -m pip install --pre "typeast[word]"`, depending on your environment.

### Ordinary Word actions

```python
from typeast import pre_publish


@pre_publish("adjust-fields", requires_word=True)
def adjust_fields(ctx):
    # ctx.document is the open Word COM document; ctx.data holds saved bytes.
    # Edit ctx.document in place and return None, or return replacement bytes.
    return None
```

Consecutive ordinary Word steps share a single Word session and save between steps.

### Iterative Word layout & field updates (`layout=True`)

For pagination-sensitive tasks—such as splitting long tables across page boundaries with continuation captions while keeping table-of-contents page numbers accurate—declare `requires_word=True, layout=True`:

```python
from typeast import pre_publish
from typeast.workspace.word import AppliedWordLayout


@pre_publish("my-word-layout", requires_word=True, layout=True)
def my_word_layout(ctx):
    def paginate(saved_bytes, document):
        # Inspect actual page positions in `document`.
        # Return:
        # - None if layout is stable (no further edits),
        # - AppliedWordLayout(mirrored_bytes) if you edited `document` in place, or
        # - new_docx_bytes to ask the builder to reopen the modified DOCX.
        return None

    return paginate
```

How the Word pagination loop converges:

1. **Initial refresh**: Word refreshes fields in all document stories and updates indexes/directories before calling pagination callbacks.
2. **Layout passes**:
   - Returning `AppliedWordLayout(data)` mirrors an in-place edit so Word repaginates directly without reopening the file.
   - Returning raw `bytes` causes the builder to write and reopen the document.
   - During intermediate passes, rely on current Word page positions rather than cached field values. Callbacks opting into `accepts_loaded_docx` may receive a mirror of the last edit.
3. **Final refresh & verification**:
   - Once layout settles, Word runs a full field & index refresh and invokes callbacks again.
   - Callbacks supporting `page_number_verification` can verify directory page numbers without rebuilding unchanged entries; any resulting change triggers another full refresh.
   - Final verification compares page counts and directory results and checks saved caches after reopening.
4. **Limits & reporting**:
   - Override the default limit of 30 layout iterations by setting `max_layout_changes` on the callback.
   - In the build report, `word_export.passes` counts all passes (including layout-only passes) while `word_export.field_update_passes` counts full field refreshes. Progress messages distinguish both phases.

Check `word_export.timings_seconds` to separate startup, file opening, initial pagination, field updates, saves and reopening. Each `pass_history` entry records `number`, `mode` (`fields`, `layout` or `page-numbers`), `outcome` and `elapsed_seconds`. For example, `changed-in-place` and `reopened` show how an edit took effect. A `full-refresh` after a page check gives the reason, such as `page-count`. The final `stable` entry includes the page count. Pass times include the operations they call.

Word automation errors identify the operation in `field`, such as `word.initial_pagination` or `word.save`. Typeast keeps the original diagnostic when a plugin callback fails. If multiple layout hooks run, inspect the `word_export` in each hook's `report` for its own session.

## Post-publication actions (`@post_publish`)

Post-publication hooks run after Typeast writes the DOCX and the initial `.build.json`. Their paths are available as `ctx.docx` and `ctx.build_report`.

- Declare `requires_word=True` for discovery when the action launches Word (post-publication hooks manage their own Word session).
- Return `PostPublishResult(message, outputs=())` or `None`. If the action creates files, pass their paths in the `outputs` tuple.
- If a post-publication action fails, subsequent actions stop and publication exits non-zero, while the published DOCX and report remain intact on disk with `post_publish` recording completed and failed steps.

### Report navigation checks {#navigation-checks}

A document can contain internal links without a table of contents. In a `@post_publish` hook, check the targets in `ctx.docx` and write `ctx.report["word_navigation"]`. Keep counts or the scope of the check in the same hook report. For example, if your plugin's `check_targets` returns the number checked and a list of missing targets, use the following hook.

```python
@post_publish("check-links")
def check_links(ctx):
    count, missing = check_targets(ctx.docx)
    ctx.report["targets"] = count
    if missing:
        ctx.report["word_navigation"] = "failed"
        raise ValueError(f"{len(missing)} unresolved targets")
    ctx.report["word_navigation"] = "passed" if count else "not-applicable"
```

An explicit `failed` takes precedence. Only completed hooks can report `passed` or `not-applicable`, in that order of precedence. Without a result, `word_navigation` stays `not-run`. Raise an exception to stop the queue and fail the command. Reporting a status alone leaves queue control with the plugin.

### Check new publications and existing DOCX files {#document-checks}

Suppose a report needs at least one first-level heading. Put the check and hook in `src/my_plugin/checks.py`. The hook uses `ctx.docx`, which points to the actual publication even when Typeast picks a numbered filename because the target is busy.

```python
from pathlib import Path
import sys

from docx import Document
from typeast import PostPublishResult, post_publish


def check_headings(path):
    doc = Document(path)
    count = sum(p.style.name == "Heading 1" for p in doc.paragraphs)
    if not count:
        raise ValueError("Missing a first-level heading")
    return count


@post_publish("check-headings")
def check_report(ctx):
    ctx.report["headings"] = check_headings(ctx.docx)
    return PostPublishResult("Heading check passed")


if __name__ == "__main__":
    print(check_headings(Path(sys.argv[1])))
```

In the plugin’s `install(engine)`, import `check_report` with `from .checks import check_report` and call `engine.register(check_report)`. Add `check-headings` to the entry’s `build.post-publish` queue. A successful publication records the heading count under `hooks.post-publish` in `.build.json`. If the check must block publication, inspect the bytes in a read-only `@pre_publish` hook.

To check an existing document, run `python src/my_plugin/checks.py output/report.docx` from the project root. The script reads that file directly without rebuilding the manuscript.

## Output locking & atomic publishing

Place disposable outputs anywhere under the workspace’s `output-dir`. [`typeast clean`](../reference/cli#clean) empties this directory without consulting the publication report. `PostPublishResult.outputs` tells users where to find the files. To keep a deliverable, write or copy it outside this tree.

- `render` and `publish` can run concurrently. Cleanup needs exclusive access through `.typeast/locks/outputs.lock`. A busy workspace skips cleanup. A writer that starts during cleanup reports an error.
- Individual publications also lock their actual output paths.
- The publisher holds the lock through the initial `.build.json` write and validates JSON serializability (string paths, finite numbers) before replacing the DOCX.
- If the destination is busy or locked by another publisher or Word window, `publish` automatically selects a numbered filename (`report-1.docx`) and reports the actual path.
- If the initial report write fails, Typeast attempts to restore the previous DOCX or remove the newly created file under the lock.
