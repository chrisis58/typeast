"""Default title for dynamic headers."""
import re

from typeast import nodes, renderer, toolkit


def running_title(text):
    return re.sub(r'[ \t\r\n]+', ' ', text).strip(' ')


def _title(ctx):
    for key in ('header-title', 'title'):
        # Structured Pandoc metadata is valid even when it cannot supply
        # a plain running title. Keep it intact for the writer.
        value = ctx.meta.param(key, ctx.meta.get(key))
        if type(value) in (str, int, float) and str(value).strip():
            return running_title(str(value))
    headings = list(nodes(ctx.node['blocks'], 'Header'))
    heading = next((h for h in headings if h[0] == 1), headings[0] if headings else None)
    return toolkit.plain(heading[2]).strip() if heading else ctx.path.stem


@renderer.transform(':root', name='running-title', key='page.title', when='leave',
                    summary='Derive a default running title from Markdown metadata or the first heading.',
                    docs='typeast::docs/running-title.md')
def running_header(ctx):
    ctx.state['typeast.title'] = _title(ctx)
    if isinstance(ctx.node['meta'].get('header-title'), str):
        ctx.node['meta']['header-title'] = running_title(ctx.node['meta']['header-title'])
