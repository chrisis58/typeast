"""Per-render execution history, independent of the CLI and report storage."""
from contextlib import contextmanager
from dataclasses import dataclass, field
import logging
from time import perf_counter


class _ProgressHandler(logging.Handler):
    """Forward records to the caller without configuring the application's root logger."""

    def __init__(self, notify):
        super().__init__()
        self.notify = notify
        self.setFormatter(logging.Formatter('[%(name)s] %(levelname)s: %(message)s'))

    def emit(self, record):
        self.notify(self.format(record))


def extension_logger(notify=None, label='typeast'):
    # Each invocation has its own sink, even for concurrent renders of the same file.
    logger = logging.Logger(label, level=logging.DEBUG)
    logger.propagate = False
    logger.addHandler(_ProgressHandler(notify) if notify is not None else logging.NullHandler())
    return logger


@dataclass(kw_only=True)
class Execution:
    log: logging.Logger = field(default_factory=extension_logger, repr=False, compare=False)
    report: dict = field(default_factory=dict, repr=False, compare=False)


class ExecutionTrace:
    """Keep duplicate queue entries distinct, including nested template calls."""

    def __init__(self, notify):
        self.notify = notify
        self.hooks = {}
        self.parsers = []
        self.renderers = []
        self._layout_records = {}
        self._renderer_parent = None

    def parser(self, name, **details):
        self.parsers.append({name: details})
        return self._measure('parser', name, details)

    @contextmanager
    def run(self, stage, name, **details):
        self.hooks.setdefault(stage, []).append({name: details})
        with self._measure(stage, name, details) as run:
            yield run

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
    def renderer(self, name, **details):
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
    def _measure(self, stage, name, record):
        run = Execution(log=extension_logger(self.notify, f'{stage} {name}'))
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
