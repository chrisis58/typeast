"""Live terminal view for the workspace CLI. Imported only in Rich mode."""
from dataclasses import dataclass, field
from importlib.metadata import version
import os
from pathlib import Path
from threading import Lock
from time import monotonic

from rich import box
from rich.console import Console, Group
from rich.filesize import decimal
from rich.live import Live
from rich.panel import Panel
from rich.padding import Padding
from rich.progress_bar import ProgressBar
from rich.spinner import Spinner
from rich.style import Style
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from typeast.engine.diagnostics import DiagnosticError


_STAGES = {
    'INIT': 'Initialize workspace',
    'LOAD': 'Load entry template',
    'PARSE': 'Parse Markdown',
    'RENDER': 'Render DOCX',
    'PUBLISH': 'Publish document',
    'VERIFY': 'Verify document',
}
_ACCENT = '#7bb6fc'


@dataclass
class _Step:
    name: str
    status: str = 'pending'
    started: float = 0
    elapsed: float = 0
    hooks: list = field(default_factory=list)
    count: str = ''


def _short(path):
    path = Path(path)
    if path.is_relative_to(Path.cwd()):
        return str(path.relative_to(Path.cwd()))
    if path.is_absolute() and len(str(path)) > 36:
        return str(Path('...', *path.parts[-2:]))
    return str(path)


class RichDisplay:
    def __init__(self, stream, interactive, command, source, profile):
        self.console = Console(file=stream, force_terminal=interactive, markup=False, highlight=False,
                               color_system=None if 'NO_COLOR' in os.environ else 'auto')
        try:
            '✓✗⠋└'.encode(getattr(stream, 'encoding', None) or 'utf-8')
            self.ascii = False
        except UnicodeEncodeError:
            self.ascii = True
        self.spinner = Spinner('line' if self.ascii else 'dots', style=_ACCENT)
        self.command = command
        self.heading = Text('Typeast ', style='bold #2563eb')
        self.heading.append(version('typeast').partition('+')[0], style='dim')
        self.heading.append(f'  {command}', style='bold')
        if profile:
            self.heading.append(f' / {profile}', style=_ACCENT)
        if source:
            self.heading.append(f'  {_short(source)}', style='dim')
        self.heading.no_wrap = True
        self.heading.overflow = 'ellipsis'
        stages = list(_STAGES)[:5 if command == 'publish' else 4]
        if command == 'verify':
            stages = ['VERIFY']
        self.steps = {name: _Step(name) for name in stages}
        self.updated = self.started = monotonic()
        self.current = self.steps[stages[0]]
        self.current.status = 'running'
        self.current.started = self.started
        self.templates = 0
        self.message = ''
        self.work = None
        self.outputs = []
        self.finished = None
        self.lock = Lock()
        self.live = Live(console=self.console, get_renderable=self.frame, refresh_per_second=8,
                         redirect_stdout=False) if interactive else None

    def start(self):
        if self.live:
            self.live.start(refresh=True)

    def finish(self, failed):
        with self.lock:
            self.finished = monotonic()
            self.current.status = 'failed' if failed else 'completed'
            self.current.elapsed = self.finished - self.current.started
        if self.live:
            self.live.stop()
        else:
            self.console.print(self.frame())

    def update(self, message):
        with self.lock:
            self.message = message
            self.updated = monotonic()

    def event(self, event):
        if event.kind == 'warning':
            self.console.print(Text(event.name, style='yellow'))
            return
        with self.lock:
            self.updated = monotonic()
            if event.kind == 'stage' and self.current.name != event.name:
                now = monotonic()
                self.current.elapsed = now - self.current.started
                self.current.status = 'completed'
                self.current = self.steps[event.name]
                self.current.started = now
                self.current.status = 'running'
                self.work, self.message = None, ''
            elif event.kind == 'hook':
                self.work, self.message = None, ''
                if event.status == 'running':
                    self.current.hooks.append(_Step(f'{event.queue} / {event.name}', 'running', monotonic()))
                else:
                    hook = self.current.hooks[-1]
                    hook.status, hook.elapsed = event.status, event.elapsed or 0
            elif event.kind == 'template':
                self.templates += 1
                self.steps['PARSE'].count = f'{self.templates} template' + ('s' if self.templates != 1 else '')
            elif event.kind == 'work':
                self.work = event if event.total and event.current < event.total else None
                owner = self.current
                if owner.hooks and owner.hooks[-1].status == 'running':
                    owner = owner.hooks[-1]
                if event.total:
                    owner.count = f'{event.current}/{event.total} {event.name}'
                if event.path:
                    self.message = _short(event.path)
            elif event.kind == 'output':
                self.outputs.append((event.name, event.path))

    def _indicator(self, status):
        if status == 'running':
            return self.spinner
        if status == 'completed':
            return Text('+' if self.ascii else '✓', style='green')
        if status == 'failed':
            return Text('x' if self.ascii else '✗', style='bold red')
        return Text('-' if self.ascii else '·', style='dim')

    def _row(self, table, item, now, *, hook=False):
        style = {'pending': 'dim', 'running': _ACCENT, 'failed': 'red'}.get(item.status, 'default')
        elapsed = now - item.started if item.status == 'running' else item.elapsed
        label = Text(item.name, style=style if hook else f'bold {style}')
        if not hook and self.console.width >= 60:
            label.append(' ' * (9 - len(item.name)) + _STAGES[item.name], style=style)
        if item.count:
            label.append('  ' + item.count, style='dim')
        indicator = self._indicator(item.status)
        if hook:
            indicator = Padding(indicator, (0, 0, 0, 2))
            label = Padding(label, (0, 0, 0, 2))
        table.add_row(indicator, label,
                      Text(f'{elapsed:.1f}s' if item.started else '', style='dim'))

    def frame(self):
        with self.lock:
            now = self.finished or monotonic()
            table = Table.grid(padding=(0, 1), expand=True)
            table.add_column(width=3)
            table.add_column(ratio=1, no_wrap=True, overflow='ellipsis')
            table.add_column(justify='right', no_wrap=True)
            for step in self.steps.values():
                self._row(table, step, now)
                hooks = step.hooks
                if not self.finished and len(hooks) > 3:
                    table.add_row('', Text(f'  + {len(hooks) - 3} earlier hooks', style='dim'), '')
                    hooks = hooks[-3:]
                for hook in hooks:
                    self._row(table, hook, now, hook=True)
            rows = [self.heading, table]
            if self.finished is None:
                if self.work:
                    # A bare ProgressBar emits no newline and can hide the next message.
                    bar = ProgressBar(total=self.work.total, completed=self.work.current,
                                      complete_style=_ACCENT)
                    rows.append(Padding(bar, (0, 0, 0, 4)))
                if self.message:
                    rows.append(Text('    ' + self.message, style='dim', no_wrap=True, overflow='ellipsis'))
                elapsed = f'    Elapsed {now - self.started:.1f}s'
                if now - self.updated >= 5:
                    elapsed += f'   Waiting {now - self.updated:.0f}s'
                rows.append(Text(elapsed, style='dim'))
            else:
                failed = self.current.status == 'failed'
                action = 'Verification' if self.command == 'verify' else 'Build'
                result = 'failed' if failed else 'succeeded'
                rows.append(Text(f'{action} {result} in {now - self.started:.1f}s',
                                 style='bold red' if failed else 'bold green'))
                for name, path in self.outputs:
                    try:
                        size = path.stat().st_size
                    except OSError:
                        continue
                    line = Text(f'  {name:<12} ', style='bold')
                    link = path.absolute().as_uri() if self.console.color_system else None
                    line.append(_short(path), style=Style(link=link))
                    line.append('  ' + decimal(size), style='dim')
                    rows.append(line)
            return Group(*rows)

    def error(self, error):
        title = Text('Error')
        if isinstance(error, DiagnosticError):
            title.append(' / ' + error.code)
            if error.cycle:
                tree = node = Tree(Text('Circular template reference'))
                for path in error.cycle:
                    node = node.add(Text(_short(path)))
                body = Group(tree, Text(f'Hint  {error.hint}'))
            else:
                body = Text(error.message)
                for label, value in [('Source', error.path), ('Field', error.field), ('Hint', error.hint)]:
                    if value:
                        body.append(f'\n{label}  ', style='bold')
                        body.append(str(value))
        else:
            body = Text(str(error))
        self.console.print(Panel(body, title=title, title_align='left', border_style='red',
                                 box=box.ASCII if self.ascii else box.ROUNDED))
