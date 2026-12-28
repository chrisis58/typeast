"""Live terminal view for the workspace CLI. Imported only in Rich mode."""
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from threading import Lock
from time import monotonic

from rich.console import Group
from rich.filesize import decimal
from rich.live import Live
from rich.padding import Padding
from rich.progress_bar import ProgressBar
from rich.spinner import Spinner
from rich.style import Style
from rich.table import Table
from rich.text import Text

from ._rich_output import ACCENT, print_error
from ._terminal import console_for, supports_symbols, waiting_hint


_STAGES = {
    'INIT': 'Initialize workspace',
    'LOAD': 'Load entry template',
    'PARSE': 'Parse Markdown',
    'RENDER': 'Render DOCX',
    'PUBLISH': 'Publish document',
}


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
    def __init__(self, stream, interactive, command, source):
        self.console = console_for(stream)
        self.ascii = not supports_symbols(self.console)
        self.spinner = Spinner('line' if self.ascii else 'dots', style=ACCENT)
        self.heading = Text('Typeast ', style='bold #2563eb')
        self.heading.append(version('typeast').partition('+')[0], style='dim')
        self.heading.append(f'  {command}', style='bold')
        self.source_label = f'  {_short(source)}' if source else ''
        self.heading.no_wrap = True
        self.heading.overflow = 'ellipsis'
        self.steps = {name: _Step(name) for name in _STAGES if name != 'PUBLISH' or command == 'publish'}
        self.updated = self.started = monotonic()
        self.current = self.steps['INIT']
        self.current.status = 'running'
        self.current.started = self.started
        self.templates = 0
        self.message = ''
        self.work = None
        self.outputs = []
        self.finished = None
        self.build_elapsed = None
        self.lock = Lock()
        self.live = Live(console=self.console, get_renderable=self.frame, refresh_per_second=8,
                         redirect_stdout=False) if interactive else None

    def start(self):
        if self.live:
            self.live.start(refresh=True)

    def finish(self, failed):
        with self.lock:
            self.finished = monotonic()
            if self.current.status == 'running':
                self.current.elapsed = self.finished - self.current.started
            self.current.status = 'failed' if failed else 'completed'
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
            if event.kind == 'stage-end':
                step = self.steps[event.name]
                step.status, step.elapsed = event.status, event.elapsed
            elif event.kind == 'stage':
                self.current = self.steps[event.name]
                self.current.started = self.updated
                self.current.status = 'running'
                self.work, self.message = None, ''
            elif event.kind == 'build':
                self.build_elapsed = event.elapsed
            elif event.kind == 'profile':
                self.heading.append(f' / {event.name}', style=ACCENT)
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
        style = {'pending': 'dim', 'running': ACCENT, 'failed': 'red'}.get(item.status, 'default')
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
            rows = [self.heading.copy().append(self.source_label, style='dim'), table]
            if self.finished is None:
                if self.work:
                    # A bare ProgressBar emits no newline and can hide the next message.
                    bar = ProgressBar(total=self.work.total, completed=self.work.current,
                                      complete_style=ACCENT)
                    rows.append(Padding(bar, (0, 0, 0, 4)))
                if self.message:
                    rows.append(Text('    ' + self.message, style='dim', no_wrap=True, overflow='ellipsis'))
                elapsed = f'    Elapsed {now - self.started:.1f}s'
                if now - self.updated >= 5:
                    elapsed += f'   Waiting {now - self.updated:.0f}s'
                rows.append(Text(elapsed, style='dim'))
                hint = waiting_hint(self.message, now - self.updated)
                if hint:
                    rows.append(Text('    ' + hint, style='yellow'))
            else:
                failed = self.current.status == 'failed'
                result = 'failed' if failed else 'succeeded'
                elapsed = self.build_elapsed if self.build_elapsed is not None else now - self.started
                rows.append(Text(f'Build {result} in {elapsed:.1f}s',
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
        print_error(self.console, error)
