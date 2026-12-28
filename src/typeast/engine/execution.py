"""Per-render execution history, independent of the CLI and report storage."""
from contextlib import contextmanager
from dataclasses import dataclass, field
import logging
from pathlib import Path
from time import perf_counter
import warnings

from .parameters import Metadata


@dataclass(frozen=True)
class ProgressEvent:
    """Structured details for observers that opt in alongside string messages."""

    kind: str
    name: str
    status: str = 'running'
    queue: str | None = None
    elapsed: float | None = None
    current: int | None = None
    total: int | None = None
    path: Path | None = None
    diagnostic: dict | None = None


def emit_progress(progress, kind, name, **details):
    """Keep existing callbacks string-only, including callbacks used as log sinks."""
    observer = getattr(progress, 'on_progress_event', None)
    if callable(observer):
        observer(ProgressEvent(kind, name, **details))


class _ProgressHandler(logging.Handler):
    """Forward records to the caller without configuring the application's root logger."""

    def __init__(self, notify, progress):
        super().__init__()
        self.notify = notify
        self.progress = progress
        self.setFormatter(logging.Formatter('[%(name)s] %(levelname)s: %(message)s'))

    def emit(self, record):
        message = self.format(record)
        self.notify(message)
        if record.levelno >= logging.WARNING:
            emit_progress(self.progress, 'warning', message)


def extension_logger(notify=None, label='typeast', *, progress=None):
    # Each invocation has its own sink, even for concurrent renders of the same file.
    logger = logging.Logger(label, level=logging.DEBUG)
    logger.propagate = False
    logger.addHandler(_ProgressHandler(notify, progress) if notify is not None else logging.NullHandler())
    return logger


@dataclass(kw_only=True)
class Execution:
    meta: Metadata = field(default_factory=Metadata, repr=False, compare=False)
    log: logging.Logger = field(default_factory=extension_logger, repr=False, compare=False)
    report: dict = field(default_factory=dict, repr=False, compare=False)


class ExecutionTrace:
    """Keep duplicate queue entries distinct, including nested template calls."""

    def __init__(self, notify, *, progress=None):
        self.notify = notify
        self.progress = progress
        self.warnings = []
        self.hooks = {}
        self.parsers = []
        self.renderers = []
        self._layout_records = {}
        self._renderer_parent = None

    def warn(self, code, message, *, path, field, hint):
        detail = dict(code=code, message=message, path=str(path), field=field, hint=hint)
        self.warnings.append(detail)
        text = f'Warning [{code}] {message}'
        if self.progress is None:
            warnings.warn(text, stacklevel=3)
        else:
            self.notify(text)
            emit_progress(self.progress, 'warning', text, path=path, diagnostic=detail.copy())

    def parser(self, name, **details):
        self.parsers.append({name: details})
        return self._measure('parser', name, details)

    @contextmanager
    def run(self, stage, name, **details):
        self.hooks.setdefault(stage, []).append({name: details})
        emit_progress(self.progress, 'hook', name, queue=stage)
        try:
            with self._measure(stage, name, details) as run:
                yield run
        finally:
            emit_progress(self.progress, 'hook', name, queue=stage,
                          status=details.get('status', 'failed'), elapsed=details.get('elapsed_seconds'))

    @property
    def layouts(self):
        # Word section order can differ from declaration order. An unused
        # binding has no execution record, even when later bindings ran.
        return [self._layout_records[i] for i in sorted(self._layout_records)]

    @contextmanager
    def layout(self, name, *, scope_index, source, section_index, section_id):
        """Time a single callback and collect only its binding's section-specific data."""
        if scope_index not in self._layout_records:
            self._layout_records[scope_index] = {
                name: dict(source=source, sections=[], elapsed_seconds=0.0, report={})}
        record = self._layout_records[scope_index][name]
        record['sections'].append(section_index)
        key = str(section_index)
        if section_id != section_index:
            record.setdefault('section_ids', {})[key] = section_id

        call = {}
        try:
            with self._measure('layout', name, call) as run:
                yield run
        finally:
            record['elapsed_seconds'] = round(record['elapsed_seconds'] + call['elapsed_seconds'], 6)
            if call['report']:
                record['report'][key] = call['report']
            if call.get('status') == 'failed':
                record.update(status='failed', failed_section=section_index, error=call['error'])

    @contextmanager
    def renderer(self, name, details):
        """Open a node before descent and time only its own renderer callback."""
        parent = self._renderer_parent
        siblings = self.renderers if parent is None else parent.setdefault('children', [])
        siblings.append({name: details})
        self._renderer_parent = details
        try:
            yield self._measure('renderer', name, details)
        except Exception as error:
            # A failed descendant prevents this callback from starting.
            if 'status' not in details:
                details.update(status='failed', error=str(error), report={}, elapsed_seconds=0.0)
            raise
        finally:
            self._renderer_parent = parent

    @contextmanager
    def deferred(self, renderer, count):
        """Record late work separately from the renderer's own callback time."""
        record = renderer['deferred'] = dict(count=count)
        start = perf_counter()
        try:
            yield
        except Exception as error:
            record.update(status='failed', error=str(error))
            renderer.update(status='failed', error=str(error))
            raise
        else:
            record['status'] = 'completed'
        finally:
            record['elapsed_seconds'] = round(perf_counter() - start, 6)

    @contextmanager
    def _measure(self, stage, name, record):
        run = Execution(log=extension_logger(self.notify, f'{stage} {name}', progress=self.progress))
        record['report'] = run.report
        start = perf_counter()
        try:
            yield run
        except Exception as error:
            record.update(status='failed', error=str(error))
            raise
        else:
            record['status'] = 'completed'
        finally:
            record['elapsed_seconds'] = round(perf_counter() - start, 6)
