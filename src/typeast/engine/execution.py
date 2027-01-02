"""Per-render execution history, independent of the CLI and report storage."""
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine, Generator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
import logging
from pathlib import Path
from time import perf_counter
from typing import Literal, TypeVar
import warnings

from .diagnostics import DiagnosticError, extension_boundary, locate_diagnostic
from .json_values import InvalidJSONValue, check_json
from .parameters import Metadata


_Result = TypeVar('_Result')


def sync_result(result: _Result, role: str = 'Callback') -> _Result:
    """Reject work left unexecuted at a synchronous extension boundary."""
    if result is not None and isinstance(result, (Awaitable, Generator, AsyncGenerator)):
        # A wrapper or a compiled callable can return a coroutine even when
        # the callable itself is not recognizable as an async function.
        if isinstance(result, (Coroutine, Generator)):
            result.close()
        raise TypeError(f'{role} must run synchronously, got an awaitable or generator')
    return result


@dataclass(frozen=True)
class ProgressEvent:
    """Structured details for observers that opt in alongside string messages."""

    kind: Literal['stage', 'stage-end', 'profile', 'template', 'hook', 'work', 'warning', 'output', 'build']
    name: str
    status: Literal['running', 'completed', 'failed'] = 'running'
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


@dataclass
class _Invocation:
    stage: str
    extension: str
    rule: dict | None
    sink: Callable[[DiagnosticError], None]
    log: logging.Logger
    report: dict = field(default_factory=dict)
    path: Path | None = None

    def context(self, path):
        self.path = path
        return dict(log=self.log, report=self.report, _invocation=self)


class _WarningContext:
    _invocation: _Invocation | None

    def warn(self, code: str, message: str, *, path: str | Path | None = None,
             field: str | None = None, hint: str | None = None,
             line: int | None = None, column: int | None = None) -> None:
        """Report a recoverable diagnostic at this invocation without stopping the build."""
        for key, value in (('code', code), ('message', message)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f'warn: {key} must be a nonempty string')
        if path is not None and not isinstance(path, (str, Path)):
            raise TypeError('warn: path must be a string or Path')
        for key, text in (('field', field), ('hint', hint)):
            if text is not None and not isinstance(text, str):
                raise TypeError(f'warn: {key} must be a string')
        for key, position in (('line', line), ('column', column)):
            if position is not None and (type(position) is not int or position < 1):
                raise ValueError(f'warn: {key} must be a positive integer')
        item = DiagnosticError(code, message, path=path, field=field, hint=hint, line=line, column=column)
        run = self._invocation
        if run is None:  # A standalone context constructed by a caller, outside the pipeline.
            warnings.warn(f'Warning [{code}] {item}', stacklevel=2)
            return
        locate_diagnostic(item, run.stage, run.extension, run.path, rule=run.rule)
        run.sink(item)


@dataclass(kw_only=True)
class Execution(_WarningContext):
    _invocation: _Invocation | None = field(default=None, repr=False, compare=False)
    meta: Metadata = field(default_factory=Metadata, repr=False, compare=False)
    log: logging.Logger = field(default_factory=extension_logger, repr=False, compare=False)
    report: dict = field(default_factory=dict, repr=False, compare=False)


def check_report(report) -> None:
    """Diagnose the exact nested field while the caller still knows the owner."""
    try:
        check_json(report, 'report')
    except InvalidJSONValue as error:
        raise DiagnosticError('validation_error', f'Invalid build report at {error.field}: {error}',
                              field=error.field, hint='Use UTF-8 JSON values with string keys in ctx.report.') from error


_DEFINITION_FIELDS = ('stage', 'name', 'plugin', 'selector', 'key', 'when')


def _definition(record):
    return {key: record[key] for key in _DEFINITION_FIELDS if key in record}


def _renderer_call(record):
    return {key: value for key, value in record.items()
            if key not in _DEFINITION_FIELDS and (key not in ('id', 'report') or value)}


class ExecutionTrace:
    """Keep duplicate queue entries distinct, including nested template calls."""

    def __init__(self, notify, *, progress=None):
        self.notify = notify
        self.progress = progress
        self.warnings = []
        self.on_warning: Callable[[DiagnosticError], None] = self._diagnostic
        self.hooks = {}
        # Completed AST checkpoints, including empty queues. Callback records
        # remain separate so a failed or partially run queue is never inferred.
        self.ast_steps = []
        self.parsers = []
        self.rules = []
        self._layout_records = {}
        self._layout_definitions = {}
        self._report_sources = None

    def collect_reports(self):
        # Only PUBLISH consumes reports. Do not retain callback contexts or
        # change the validation boundary of parse, render and inspection.
        self._report_sources = []

    def validate_reports(self):
        # Deferred work and Word callbacks may have changed the same dictionaries.
        sources, self._report_sources = self._report_sources, None
        for report, stage, extension, path, rule in sources:
            if report:
                with extension_boundary(stage, extension, path, rule=rule):
                    check_report(report)

    def _diagnostic(self, item):
        self._record_warning(item.as_dict(), str(item))

    def warn(self, code, message, *, path, field, hint, **details):
        detail = dict(code=code, message=message, path=str(path), field=field, hint=hint, **details)
        self._record_warning(detail, message)

    def _record_warning(self, detail, message):
        self.warnings.append(detail)
        text = f"Warning [{detail['code']}] {message}"
        if self.progress is None:
            warnings.warn(text, stacklevel=3)
        else:
            self.notify(text)
            path = Path(detail['path']) if detail['path'] else None
            emit_progress(self.progress, 'warning', text, path=path, diagnostic=deepcopy(detail))

    def parser(self, name, **details):
        self.parsers.append({name: details})
        return self._measure('parser', name, details)

    @contextmanager
    def run(self, stage, name, *, record=None):
        # Workspace can attach the result or diagnostic to this exact queue entry.
        details = {} if record is None else record
        # Reserve the summary fields ahead of potentially long plugin statistics.
        details.update(status='running', elapsed_seconds=0.0)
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
        # scope has no execution record, even when later scopes ran.
        return [self._layout_records[i] for i in sorted(self._layout_records)]

    def renderer_report(self):
        """Project the trace without changing the full matches used by diagnostics."""
        definitions = {}
        result = {'definitions': definitions, 'transform': [], 'write': [], 'layout': []}
        for record in self.rules:
            identifier = record['identifier']
            if identifier not in definitions:
                definitions[identifier] = _definition(record)
            result[record['stage']].append(_renderer_call(record))
        definitions.update(self._layout_definitions)
        for scope in self.layouts:
            (identifier, record), = scope.items()
            result['layout'].append({identifier: _renderer_call(record)})
        return result

    @contextmanager
    def layout(self, rule, *, scope_index, source, section_index, section_id):
        """Time a single callback and collect only its scope's section-specific data."""
        identifier = rule['identifier']
        if identifier not in self._layout_definitions:
            self._layout_definitions[identifier] = _definition(rule)
        if scope_index not in self._layout_records:
            self._layout_records[scope_index] = {
                identifier: dict(source=source, sections=[], elapsed_seconds=0.0, report={})}
        record = self._layout_records[scope_index][identifier]
        record['sections'].append(section_index)
        key = str(section_index)
        if section_id != section_index:
            record.setdefault('section_ids', {})[key] = section_id

        call = {}
        try:
            with self._measure('layout', rule['name'], call, rule=rule) as run:
                yield run
        finally:
            record['elapsed_seconds'] = round(record['elapsed_seconds'] + call['elapsed_seconds'], 6)
            if call['report']:
                record['report'][key] = call['report']
            if call.get('status') == 'failed':
                record.update(status='failed', failed_section=section_index, error=call['error'])

    @contextmanager
    def rule(self, record):
        self.rules.append(record)
        with self._measure(record['stage'], record['name'], record, rule=record) as run:
            yield run, record

    @contextmanager
    def deferred(self, rule, count):
        """Record late work separately from the rule's own callback time."""
        record = rule['deferred'] = dict(count=count)
        start = perf_counter()
        try:
            yield
        except Exception as error:
            record.update(status='failed', error=str(error))
            rule.update(status='failed', error=str(error))
            raise
        else:
            record['status'] = 'completed'
        finally:
            record['elapsed_seconds'] = round(perf_counter() - start, 6)

    @contextmanager
    def _measure(self, stage, name, record, *, rule=None):
        log = extension_logger(self.notify, f'{stage} {name}', progress=self.progress)
        run = _Invocation(stage, rule['identifier'] if rule else name, rule, self.on_warning, log)
        start = perf_counter()
        try:
            yield run
        except Exception as error:
            record.update(status='failed', error=str(error))
            raise
        else:
            if self._report_sources is not None:
                self._report_sources.append((run.report, stage, run.extension, run.path, rule))
            record['status'] = 'completed'
        finally:
            record['report'] = run.report
            record['elapsed_seconds'] = round(perf_counter() - start, 6)
