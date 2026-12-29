"""Named DOCX and Word postprocessors for workspace builds."""
from typeast import hook


@hook.pre_publish("close-output", docs="typeast::docs/output.md", read_only=True)
def close_published_output(ctx):
    """Close the saved Word window for the intended output, if open."""
    from typeast.workspace.open_output import close_open

    if ctx.destination is not None:
        close_open(ctx.destination)
    return ctx.data


@hook.pre_publish("word-update", docs="typeast::docs/word-update.md", requires_word=True, layout=True)
def word_update(ctx):
    """Update fields in desktop Word before publication."""
    # An explicit field update also applies to documents without directories.
    return lambda saved, document: None
