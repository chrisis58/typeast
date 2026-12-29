"""Shared Rich diagnostics and short workspace command results."""
from pathlib import Path

from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from typeast import DiagnosticError
from ._terminal import supports_symbols

ACCENT = '#7bb6fc'


def display_path(path, root=None):
    """Keep outside paths unambiguous, including files with identical names."""
    path = Path(path)
    root = root or Path.cwd()
    return str(path.relative_to(root) if path.is_relative_to(root) else path)


def print_error(console, error, *, title='Error', warning=False):
    heading = Text(title)
    if isinstance(error, DiagnosticError):
        heading.append(' / ' + error.code)
        if error.cycle:
            tree = node = Tree(Text('Circular template reference'))
            for path in error.cycle:
                label = path.as_posix() if error.input and not path.is_absolute() else display_path(path)
                node = node.add(Text(label))
            body = Group(tree, Text(f'Hint  {error.hint}'))
        else:
            body = Text(error.message)
            for label, value in [('Stage', error.stage), ('Extension', error.extension),
                                 ('Source', error.path), ('Origin', error.origin_location),
                                 ('Match', error.match_location),
                                 ('Field', error.field), ('Hint', error.hint)]:
                if value:
                    body.append(f'\n{label}  ', style='bold')
                    body.append(str(value))
        if error.input:
            source = Text('Input  ', style='bold')
            if error.input.get('role'):
                source.append(error.input['role'] + ' ')
            source.append(error.input_label, style='none')
            body = Group(source, body)
    else:
        body = Text(str(error))
    if heading.cell_len + 6 > console.width:
        body = Group(heading, body)
        heading = None
    console.print(Panel(body, title=heading, title_align='left', border_style='yellow' if warning else 'red',
                        box=box.ROUNDED if supports_symbols(console) else box.ASCII))


def _success(console, message, path):
    mark = '✓' if supports_symbols(console) else '+'
    console.print(Text.assemble((f'{mark} {message}  ', 'bold green'), display_path(path)))


def print_workspace(console, result):
    root = Path(result['path'])
    _success(console, 'Workspace created', root)
    project = Tree(Text(root.name + '/', style=f'bold {ACCENT}'))
    branches = {Path('.'): project}
    for name in result['files']:
        path = Path(name)
        for parent in reversed(path.parents):
            if parent not in branches:
                branches[parent] = branches[parent.parent].add(Text(parent.name + '/'))
        label = path.name + ('  [tool.typeast]' if name == 'pyproject.toml' else '')
        style = ACCENT if name in ('manuscript/main.md', 'tests/test_plugin.py') else ''
        branches[path.parent].add(Text(label, style=style))
    console.print(project)
    console.print(Text('Next steps', style='bold'))
    if root != Path.cwd().resolve():
        console.print(Text(f'  cd "{display_path(root)}"', style=ACCENT))
    console.print(Text('  Run in the project environment', style='dim'))
    if result['starter'] != 'manuscript':
        console.print(Text('  typeast inspect renderer reading-note', style=ACCENT))
        console.print(Text('  python -m unittest discover -s tests -v', style=ACCENT))
    if result['entry']:
        console.print(Text('  Choose a build command', style='dim'))
        for command in ('parse', 'render', 'publish'):
            console.print(Text(f'  typeast {command} manuscript/main.md', style=ACCENT))


def print_parse(console, result):
    _success(console, 'Template parsed', result['source'])
    console.print(Text(f"  Through post-parse  /  profile {result['profile'] or 'default'}", style='dim'))
    if 'output' in result:
        console.print(Text('  AST  ' + display_path(result['output']), style=ACCENT))


def print_cleanup(console, output, count, *, preview=None):
    if preview is not None:
        for path in preview:
            console.print(Text('  ' + display_path(path)))
    action = 'Would remove' if preview is not None else 'Removed'
    _success(console, f"{action} {count} item{'s' if count != 1 else ''} from", output)


def print_busy(console, paths):
    console.print(Text('Skipped cleanup of busy workspace outputs', style='bold yellow'))
    for path in paths:
        console.print(Text('  ' + display_path(path)))
