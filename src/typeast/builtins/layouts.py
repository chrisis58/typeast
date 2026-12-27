"""Optional running headers and page numbering for native Word sections."""
from functools import partial

from typeast.engine import LayoutTarget, layout
from typeast.engine.metadata import metadata_text, to_meta
from ._pages import (group_layout, header_style_name, numbering, page_number_position, prepare_headers,
                     set_group_header, set_page_numbers, style_existing_header)
from .renderers.markdown import running_title


def validate_page(params):
    group_layout(to_meta({k: v for k, v in params.items() if k in ('header', 'page-numbering')}), 'page-layout')


def style_keys(params):
    header = params.get('header')
    if isinstance(header, dict) and isinstance(header.get('style'), str):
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


@layout('page-layout', writes=page_targets, validate=validate_page, style_keys=style_keys,
        summary='Set a running header or page numbering.', docs='typeast::docs/layout.md')
def page_layout(ctx, *, defaults=None):
    """Render this binding using the native document's effective defaults."""
    settings = defaults or PageDefaults()
    missing = object()
    values = {key: value for key in ('header', 'page-numbering')
              if (value := ctx.meta.param(key, ctx.meta.get(key, missing))) is not missing}
    numbers, header = group_layout(to_meta(values), 'page-layout')
    if header:
        settings.header(ctx, header)
    if numbers:
        fmt, start = numbers
        settings.number(ctx.section, fmt, start if ctx.is_first else None, ctx.section_index)


class PageDefaults:
    """Per-document adapter for traditional docx.* options and the built-in page-layout."""

    keys = {'initial-header-style', 'header-style', 'page-numbering', 'page-number-position'}
    prepare = staticmethod(prepare_headers)

    def __init__(self):
        self.initial = self.local = self.position = None
        self.style = self.default_style = None
        self.fmt = 'decimal'
        self.written = set()
        self.continue_local = False
        self.style_written = False

    @staticmethod
    def validate(meta, options, where):
        if 'page-numbering' in meta and 'layout' not in meta:
            raise ValueError(f'{where}: move root page-numbering to docx.page-numbering')
        if 'header-style' in options:
            header_style_name(options['header-style'], f'{where}: docx.header-style')

    @staticmethod
    def style_keys(docx, *, part):
        if 'header-style' in docx:
            yield metadata_text(docx['header-style'], 'docx.header-style')
        if not part and 'initial-header-style' in docx:
            yield metadata_text(docx['initial-header-style'], 'docx.initial-header-style')

    @staticmethod
    def part_options(options, path):
        result = {}
        if 'header-style' in options:
            result['style'] = header_style_name(options['header-style'], f'{path}: docx.header-style')
        if 'page-numbering' in options:
            result['numbers'] = numbering(options['page-numbering'], f'{path}: docx.page-numbering')
        return result

    def configure(self, meta, config):
        # Pandoc also writes this Markdown value as a custom DOCX property.
        if meta.get('header-title', {}).get('t') == 'MetaString':
            meta['header-title']['c'] = running_title(meta['header-title']['c'])
        if 'page-numbering' in config:
            self.initial = numbering(config['page-numbering'], 'docx.page-numbering')
            self.fmt = self.initial[0] or 'decimal'
        if 'page-number-position' in config:
            self.position = page_number_position(config['page-number-position'])
        if 'header-style' in config:
            self.default_style = header_style_name(config['header-style'], 'docx.header-style')

    def begin_section(self, index, section, current, previous, created):
        from docx.oxml.ns import qn

        self.written.clear()
        self.style = current.options.get('style')
        self.local = current.options.get('numbers')
        if current is previous and self.local:
            self.local = (self.local[0], None)
        if not index and self.initial:
            set_page_numbers(section, self.fmt, self.initial[1], first_section=True, position=self.position)
        if created:
            page = section._sectPr.find(qn('w:pgNumType'))
            if page is not None:
                page.attrib.pop(qn('w:start'), None)
        if not current.scopes:
            if previous.scopes and not self.initial:
                self.fmt = 'decimal'
            if self.style or previous.options.get('style'):
                style_existing_header(section, self.style or self.default_style or 'Header')
        self.index = index

    def bind(self, callback, writes):
        # Only the built-in layout consumes legacy page options. Preserve
        # existing style-only writes when a second layout supplies content.
        self.style_written = LayoutTarget.HEADER_STYLE in self.written
        self.written.update(writes)
        return partial(callback, defaults=self) if callback is page_layout else callback

    def end_section(self, section, current, previous):
        # Consecutive unnumbered leaves used to share a native section with
        # the previous local selection. Continue its format without restarting.
        if current.scopes != previous.scopes:
            self.continue_local = False
        if LayoutTarget.PAGE_NUMBERING in self.written:
            self.continue_local = False
        elif self.local or self.continue_local:
            self.number(section, None, None, self.index)
            self.continue_local = True
        elif self.initial and (self.index or previous.scopes):
            self.number(section, self.initial[0] or 'decimal', None, self.index)

    def number(self, section, fmt, start, index):
        local_format, local_start = self.local or (None, None)
        self.fmt = local_format or fmt or self.fmt
        if local_start is not None:
            start = local_start
        if start is None and not index and self.initial:
            start = self.initial[1]
        set_page_numbers(section, self.fmt, start, first_section=index == 0, position=self.position)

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
                title = ctx.exports.get('header-title')
                if not isinstance(title, str) or not title.strip():
                    raise ValueError('dynamic header requires renderer export header-title')
                spec[key] = title
        pending = set_group_header(ctx.section, spec)
        if pending:
            for paragraph in ctx.section.iter_inner_content():
                if getattr(getattr(paragraph, 'style', None), 'style_id', None) == pending[0]:
                    title = ''.join(paragraph._p.xpath('.//w:t/text()'))
                    if title:
                        pending[1].text = title
                        break
