"""The default renderer passes ordinary Markdown blocks through."""
import re

from typeast.engine import nodes, plain, renderer


def running_title(text):
    return re.sub(r'[ \t\r\n]+', ' ', text).strip(' ')


def _title(ctx):
    for key in ('header-title', 'title'):
        # Structured Pandoc metadata is valid even when it cannot supply
        # a plain running title. Keep it intact for the writer.
        value = ctx.meta.param(key, ctx.meta.get(key))
        if type(value) in (str, int, float) and str(value).strip():
            return running_title(str(value))
    headings = list(nodes(ctx.blocks, 'Header'))
    heading = next((h for h in headings if h[0] == 1), headings[0] if headings else None)
    return plain(heading[2]).strip() if heading else ctx.path.stem


@renderer("markdown", summary="Pass Pandoc blocks through and export a running title for the section.",
          docs="typeast::docs/markdown.md")
def render_markdown(ctx):
    """Pass parsed Markdown blocks through to the document writer."""
    if ctx.section is not None:
        ctx.section.export("header-title", _title(ctx))
    return ctx.blocks
