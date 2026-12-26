"""Render the existing inspection results without loading extensions a second time."""
from collections import Counter
from pathlib import Path

from rich import box
from rich.cells import cell_len
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from ._rich_output import ACCENT, display_path
from ._terminal import supports_symbols
from .inspection import _detail_fields

_TITLES = {'parsers': 'Parser', 'renderers': 'Renderer', 'layouts': 'Layout',
           'hooks': 'Hook', 'styles': 'Style set'}


def _heading(console, title, context=''):
    line = Text.assemble(('Typeast  ', f'bold {ACCENT}'), (title, 'bold'))
    if context:
        line.append('  /  ' + context, style='dim')
    console.print(line)


def _field(console, label, value):
    console.print(Text.assemble((f'{label:<9}  ', 'dim'), value))


def _count(items, noun):
    return f"{len(items)} {noun}{'s' if len(items) != 1 else ''}"


def _group(console, heading, detail='', style=ACCENT):
    console.print()
    console.print(Text.assemble((heading, f'bold {style}'), ('   ' + detail if detail else '', 'dim')))


def _resolved(console, requested, actual):
    if not requested or requested == actual:
        return actual
    arrow = ' → ' if supports_symbols(console) else ' -> '
    return requested + arrow + actual


def _catalog(console, kind, result):
    title = _TITLES[kind]
    rows = list(result[kind])
    if kind == 'renderers':
        rows.extend(dict(item, name=_resolved(console, item['name'], item['target']))
                    for item in result['aliases'])
    if not rows:
        console.print(Text(f'No registered {title.lower()}s.', style='dim'))
        return

    hooks = kind == 'hooks'
    styles = kind == 'styles'
    # Keep extension names intact. Stack summaries underneath when the first
    # columns would leave too little room for text (including wide names).
    name_width = max(cell_len(row['name']) for row in rows)
    stacked = console.width < max(60, name_width + (52 if hooks else 38))
    table = Table(box=box.SIMPLE_HEAD if supports_symbols(console) else box.ASCII,
                  show_edge=False, expand=True, collapse_padding=True, header_style='bold', border_style='dim')
    if hooks:
        table.add_column('Stage', style='dim', no_wrap=True)
    table.add_column(title, style=f'bold {ACCENT}', no_wrap=True)
    if hooks:
        table.add_column('Word', no_wrap=True)
    if styles:
        table.add_column('Styles', justify='right')
        table.add_column('Renderers', ratio=1)
        layouts = any(item.get('layouts') for item in rows)
        if layouts:
            table.add_column('Layouts', ratio=1)
    else:
        table.add_column('Summary', ratio=1)
    if stacked:
        console.print(Text(title.upper() + 'S', style='bold'))

    previous = None
    for item in rows:
        stage = item.get('stage')
        word = item.get('requires_word')
        if stage != previous:
            if stacked:
                console.print(Text(stage, style='bold'))
            elif previous:
                table.add_section()
        name = Text(item['name'])
        if styles:
            count = str(len(item['keys']))
            users = 'global' if item['global_scope'] else ', '.join(item['renderers']) or '-'
            consumers = ', '.join(item.get('layouts', ())) or '-'
            details = [count, users] + ([consumers] if layouts else [])
            summary = f"{_count(item['keys'], 'style')}   Renderers  {users}"
            if layouts:
                summary += '   Layouts  ' + consumers
        else:
            summary = item['summary'] or '-'
            details = [summary]
        if stacked:
            name.stylize(f'bold {ACCENT}')
            if word:
                name.append('   Word', style='yellow')
            console.print(Padding(name, (0, 0, 0, 2)))
            console.print(Padding(Text(summary), (0, 0, 0, 2)))
        elif hooks:
            table.add_row(stage if stage != previous else '', name,
                          Text('Yes', style='yellow') if word else '-', Text(summary))
        else:
            table.add_row(name, *(Text(value) for value in details))
        previous = stage
    if not stacked:
        console.print(table)


def _detail(console, item):
    title = item['kind'].replace('_', ' ').capitalize()
    _heading(console, title + '  ' + item['name'], item.get('stage'))
    if item['kind'] == 'style_set':
        from rich.pretty import Pretty

        _field(console, 'Global', str(item['global_scope']))
        _field(console, 'Renderers', ', '.join(item['renderers']) or '-')
        if item.get('layouts'):
            _field(console, 'Layouts', ', '.join(item['layouts']))
        for key, style in item['styles'].items():
            _group(console, key, style['type'])
            if style['display_name']:
                _field(console, 'Name', style['display_name'])
            console.print(Pretty(style['options']))
        return

    help_text = item['documentation']
    if item['summary'] and not help_text.startswith(item['summary']):
        console.print(Text(item['summary']))
    for label, value in _detail_fields(item):
        if label == 'Source' and item.get('signature') and cell_len(value) + 11 > console.width:
            module, _, callback = item['source'].rpartition('.')
            _field(console, 'Module', module)
            _field(console, 'Call', callback + item['signature'])
        else:
            _field(console, label, value)
    if help_text:
        console.print()
        from rich.markdown import Markdown
        # Package-relative links aren't terminal URLs. Keep the target visible.
        console.print(Markdown(help_text, hyperlinks=False) if item['docs'] else Text(help_text.rstrip()))


def _document_order(console, plan, root):
    parts, bindings = plan['parts'], plan['bindings']
    _group(console, 'DOCUMENT ORDER', f"{_count(parts, 'part')}   /   {_count(bindings, 'binding')}")

    def row(index, item):
        line = Text.assemble((f'  {index:02}  ', 'dim'), display_path(item['path'], root))
        if item.get('id'):
            line.append('   #' + item['id'], style=ACCENT)
        line.append('   ' + item['renderer'], style='dim')
        return line

    for index, part in enumerate(parts, 1):
        console.print(row(index, part))

    # Only fold identical occurrences. Nested Divs, replayed templates and
    # repeated references need not have a one-to-one relationship with parts.
    remaining = Counter((part['path'], part['renderer']) for part in parts)
    for child in plan['templates'][1:]:
        key = child['path'], child['renderer']
        matched = remaining[key] > 0
        if matched:
            remaining[key] -= 1
        renderer = _resolved(console, child['requested_renderer'], child['renderer'])
        parser = _resolved(console, child['requested_parser'], child['parser'])
        if not matched or renderer != child['renderer'] or parser != 'markdown' or child['replay']:
            description = f"{display_path(child['path'], root)}   {parser} / {renderer}"
            _field(console, 'Template', description + ('   replay' if child['replay'] else ''))

    def identity(item):
        return item['path'], item.get('id', ''), item['renderer']

    if bindings and ([identity(b) for b in bindings] != [identity(p) for p in parts]
                     or any(b['section'] or b['page_break'] != 'none' for b in bindings)):
        _group(console, 'DIV BINDINGS')
        for index, binding in enumerate(bindings, 1):
            line = row(index, binding)
            if binding['section']:
                line.append('   section', style=ACCENT)
            if binding['page_break'] != 'none':
                line.append('   break=' + binding['page_break'])
            console.print(line)
    for layout in plan['layouts']:
        writes = ', '.join(layout['writes']) or '-'
        _field(console, 'Layout', f"{layout['layout']}   {display_path(layout['path'], root)}   writes={writes}")


def _pipeline(console, plan):
    root = Path(plan['config']).parent
    solid, dotted = ('┃', '┊') if supports_symbols(console) else ('|', ':')
    _heading(console, 'Pipeline plan', display_path(plan['source'], root))
    if root != Path.cwd():
        _field(console, 'Workspace', display_path(root))
    _field(console, 'Profile', plan['profile'] or 'default')
    access = 'read-only' if plan['output_read_only'] else 'writable'
    output = display_path(plan['output'], root)
    _field(console, 'Output', f'{output}   {access}')
    word = ('Word required for publication', 'yellow') if plan['requires_word'] else ('No Word steps', 'dim')
    _field(console, 'Tools', Text.assemble(plan['pandoc'] + '   ', word))
    if plan['plugins']:
        _field(console, 'Plugins', ', '.join(plan['plugins']))
    if plan['style_sets']:
        _field(console, 'Styles', ', '.join(plan['style_sets']))

    def stage(name, detail):
        console.print(Text.assemble((f'  {solid} ', ACCENT), (f'{name:<11}', 'bold'), detail))

    def hooks(queue):
        for name in plan['queues'][queue]:
            line = Text.assemble((f'  {dotted}   {queue:<15}', 'dim'), (name, ACCENT))
            if name in plan['word_steps']:
                line.append('   Word', style='yellow')
            console.print(line)

    _group(console, 'CHECKED', 'through post-parse', 'green')
    stage('INIT', display_path(plan['config'], root))
    stage('LOAD', display_path(plan['source'], root))
    hooks('pre-parse')
    parser = _resolved(console, plan['requested_parser'], plan['parser'])
    stage('PARSE', f"{parser}   /   {_count(plan['templates'], 'template')}")
    hooks('post-parse')
    _group(console, 'PLANNED', 'runs on publish', 'yellow')
    hooks('pre-render')
    stage('RENDER', _resolved(console, plan['requested_renderer'], plan['renderer']) + '   /   DOCX')
    hooks('post-render')
    hooks('pre-publish')
    stage('PUBLISH', output)
    hooks('post-publish')
    _document_order(console, plan, root)


def print_inspection(console, kind, result):
    if 'detail' in result:
        _detail(console, result['detail'])
    elif kind == 'pipeline':
        _pipeline(console, result)
    else:
        title = 'Registered ' + (_TITLES[kind].lower() + 's' if kind else 'extensions')
        context = display_path(result['config']) if result['config'] else 'built-ins'
        _heading(console, title, context)
        for category in (kind,) if kind else _TITLES:
            if category == 'styles' and not kind and not result['styles']:
                continue
            console.print()
            _catalog(console, category, result)
        console.print()
        if kind:
            _field(console, 'Help', f'typeast inspect {kind} NAME')
        else:
            _field(console, 'Help', 'typeast inspect CATEGORY NAME')
