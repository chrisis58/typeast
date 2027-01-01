"""Running headers and page numbering through ordinary public layout rules."""
from typeast import DiagnosticError, LayoutTarget, renderer, toolkit
from typeast.engine.docx_options import printable_area
from ._pages import (group_layout, header_style_name, numbering, page_number_position, prepare_headers,
                     set_group_header, set_page_numbers, style_existing_header)


def validate_page_defaults(classes, params, path):
    """Validate only declared page values. Resolving styles needs the generated document."""
    for key, value in params.get('docx', {}).items():
        field = 'docx.' + key
        try:
            if key == 'page-numbering':
                numbering(toolkit.to_meta(value), field)
            elif key == 'page-number-position':
                page_number_position(toolkit.to_meta(value))
            elif key in ('header-style', 'initial-header-style'):
                header_style_name(toolkit.to_meta(value), field)
        except DiagnosticError:
            raise
        except ValueError as error:
            raise DiagnosticError('invalid_layout_params', str(error), field=field) from error


def validate_page(params):
    group_layout(toolkit.to_meta({k: v for k, v in params.items() if k in ('header', 'page-numbering')}), 'page-layout')


def style_keys(params):
    header = params.get('header')
    if isinstance(header, dict) and 'style' in header:
        yield header['style']


def page_targets(params):
    header = params.get('header')
    if isinstance(header, dict):
        if 'style' in header:
            yield LayoutTarget.HEADER_STYLE
        if header.keys() - {'style'}:
            yield LayoutTarget.HEADER_CONTENT
    if 'page-numbering' in params:
        yield LayoutTarget.FOOTER
        yield LayoutTarget.PAGE_NUMBERING


def default_styles(params):
    for name in ('header-style', 'initial-header-style'):
        if name in params['docx']:
            yield toolkit.text(params['docx'][name], 'docx.' + name)


@renderer.layout(':root', name='page-defaults', key='page.defaults', style_keys=default_styles,
                 docx_keys=('initial-header-style', 'header-style', 'page-numbering', 'page-number-position'),
                 summary='Apply document header and page numbering defaults.', docs='typeast::docs/layout.md')
def page_defaults(ctx):
    """Run before local layout rules. Numbering can continue over several physical sections."""
    from docx.oxml.ns import qn

    settings = ctx.state.setdefault('typeast.pages', PageSettings())
    section, index = ctx.section, ctx.section_index
    if ctx.is_first:
        config = toolkit.to_meta(ctx.docx)['c']
        prepare_headers(ctx.document, config)
        if 'page-numbering' in config:
            settings.initial = numbering(config['page-numbering'], 'docx.page-numbering')
            settings.fmt = settings.initial[0] or 'decimal'
        if 'page-number-position' in config:
            settings.position = page_number_position(config['page-number-position'])
        if 'header-style' in config:
            settings.default_style = header_style_name(config['header-style'], 'docx.header-style')

    local = toolkit.to_meta(ctx.section_options)['c']
    settings.style = (header_style_name(local['header-style'], 'docx.header-style')
                      if 'header-style' in local else None)
    settings.local = (numbering(local['page-numbering'], 'docx.page-numbering')
                      if 'page-numbering' in local else None)
    if settings.local and settings.local[1] is not None:
        # The same source options can cover several marked sections, even around
        # a local override. A repeated composition has its own options object.
        source = id(ctx.section_options)
        if source in settings.numbered_sources:
            settings.local = (settings.local[0], None)
        settings.numbered_sources.add(source)
    if ctx.created:
        page = section._sectPr.find(qn('w:pgNumType'))
        if page is not None:
            page.attrib.pop(qn('w:start'), None)
    if not any(t.startswith('header') for t in ctx.targets):
        if settings.style or 'header-style' in ctx.previous_options:
            style_existing_header(section, settings.style or settings.default_style or 'Header')
    if LayoutTarget.PAGE_NUMBERING in ctx.targets:
        settings.continue_local = False
    elif settings.local or settings.continue_local:
        settings.number(ctx, None, None)
        settings.continue_local = True
    elif settings.initial:
        settings.number(ctx, settings.initial[0] or 'decimal', None)


@renderer.layout('.page-layout', name='page-layout', key='page.layout', writes=page_targets, validate=validate_page,
                 style_keys=style_keys, summary='Set a running header or page numbering.', docs='typeast::docs/layout.md')
def page_layout(ctx):
    settings = ctx.state.setdefault('typeast.pages', PageSettings())
    settings.style_written = LayoutTarget.HEADER_STYLE in ctx.written
    missing = object()
    values = {key: value for key in ('header', 'page-numbering')
              if (value := ctx.meta.param(key, ctx.meta.get(key, missing))) is not missing}
    numbers, header = group_layout(toolkit.to_meta(values), 'page-layout')
    if header:
        settings.header(ctx, header)
    if numbers:
        fmt, start = numbers
        settings.number(ctx, fmt, start if ctx.is_first else None)


class PageSettings:
    """Build-local state shared by the two page rules."""
    def __init__(self):
        self.initial = self.local = self.position = None
        self.style = self.default_style = None
        self.fmt = 'decimal'
        self.continue_local = False
        self.style_written = False
        self.numbered_sources = set()

    def number(self, ctx, fmt, start):
        local_format, local_start = self.local or (None, None)
        self.fmt = local_format or fmt or self.fmt
        if local_start is not None:
            start = local_start
        if start is None and not ctx.section_index and self.initial:
            start = self.initial[1]
        width, _ = printable_area(ctx.section, ctx.document.settings.element)
        set_page_numbers(ctx.section, self.fmt, start, first_section=ctx.section_index == 0,
                         position=self.position, width=width)

    def header(self, ctx, spec):
        if spec.keys() == {'style'}:
            ctx.section.header.is_linked_to_previous = False
            style_existing_header(ctx.section, self.style or spec['style'])
            return
        if self.style_written:
            spec['style'] = ctx.section.header.paragraphs[0].style.name
        if self.default_style:
            spec.setdefault('style', self.default_style)
        if self.style:
            spec['style'] = self.style
        for key in ('left', 'right'):
            if isinstance(spec.get(key), tuple):
                title = ctx.exports.get('header-title') or ctx.state.get('typeast.title')
                if not isinstance(title, str) or not title.strip():
                    raise ValueError('dynamic header requires section export header-title')
                spec[key] = title
        width, _ = printable_area(ctx.section, ctx.document.settings.element)
        pending = set_group_header(ctx.section, spec, width=width)
        if pending:
            for paragraph in ctx.section.iter_inner_content():
                if getattr(getattr(paragraph, 'style', None), 'style_id', None) == pending[0]:
                    title = ''.join(paragraph._p.xpath('.//w:t/text()'))
                    if title:
                        pending[1].text = title
                        break
