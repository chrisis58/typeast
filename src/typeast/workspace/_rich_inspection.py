"""Render the existing inspection results without loading extensions a second time."""
from pathlib import Path

from rich import box
from rich.cells import cell_len
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from ._rich_output import ACCENT, display_path
from ._terminal import supports_symbols
from .inspection import _detail_fields, rule_lines

_TITLES = {'inputs': 'Inputs', 'parsers': 'Parsers', 'renderer': 'Renderer',
           'hooks': 'Hooks', 'styles': 'Style sets'}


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
    if not rows:
        label = 'renderer rules' if kind == 'renderer' else title.lower()
        console.print(Text(f'No registered {label}.', style='dim'))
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
    table.add_column(title.removesuffix('s'), style=f'bold {ACCENT}', no_wrap=True)
    if hooks:
        table.add_column('Word', no_wrap=True)
    if styles:
        table.add_column('Styles', justify='right')
        table.add_column('Rules', ratio=1)
    else:
        table.add_column('Summary', ratio=1)
    if stacked:
        console.print(Text(title.upper(), style='bold'))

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
            users = 'global' if item['global_scope'] else ', '.join(item['rules']) or '-'
            details = [count, users]
            summary = f"{_count(item['keys'], 'style')}   Rules  {users}"
        else:
            summary = item['summary'] or '-'
            if kind == 'renderer':
                summary = f"{item['stage']}  {item['selector']}   {summary}"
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
        _field(console, 'Rules', ', '.join(item['rules']) or '-')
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
    parts = plan['parts']
    _group(console, 'DOCUMENT ORDER', _count(parts, 'part'))
    for index, item in enumerate(parts, 1):
        labels = ('#' + item['id'] if item['id'] else '') + ''.join('.' + s for s in item['classes'])
        console.print(Text.assemble((f'  {index:02}  ', 'dim'), display_path(item['path'], root),
                                    ('   ' + labels, ACCENT)))
    for line in rule_lines(plan, path_format=lambda path: display_path(path, root)):
        console.print(Text(line))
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

    final = plan.get('ast_stage') == 'final'
    _group(console, 'CHECKED', 'through final AST' if final else 'through post-parse', 'green')
    stage('INIT', display_path(plan['config'], root))
    stage('LOAD', display_path(plan['source'], root))
    hooks('pre-parse')
    parser = _resolved(console, plan['requested_parser'], plan['parser'])
    stage('PARSE', f"{parser}   /   {_count(plan['templates'], 'template')}")
    hooks('post-parse')
    if final:
        hooks('pre-render')
        stage('RENDER', 'Transform and defer complete')
    _group(console, 'PLANNED', 'runs on publish', 'yellow')
    if not final:
        hooks('pre-render')
    stage('DOCX' if final else 'RENDER', _count(plan['rules'], 'rule') +
          ('   /   Write and Layout' if final else '   /   DOCX'))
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
        group = _TITLES[kind] if kind else 'Extensions'
        title = group if kind == 'renderer' else 'Registered ' + group.lower()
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
