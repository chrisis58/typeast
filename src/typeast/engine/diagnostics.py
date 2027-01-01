"""Structured diagnostics shared by library callers and the CLI."""
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def match_trail(match):
    """Format the selector-visible path from a rule match snapshot."""
    def label(item):
        suffix = '#' + item['id'] if item['id'] else ''
        return item['node'] + suffix + ''.join('.' + name for name in item['classes'])

    return ' > '.join(label(item) for item in [*match['ancestors'], match])


class DiagnosticError(ValueError):
    def __init__(self, code: str, message: str, *, path: str | Path | None = None, field: str | None = None,
                 hint: str | None = None, stage: str | None = None, extension: str | None = None,
                 line: int | None = None, column: int | None = None, pandoc_event: str | None = None) -> None:
        self.code = code
        self.message = message
        self.path = str(path) if path is not None else None
        self.line = line
        self.column = column
        self.pandoc_event = pandoc_event
        self.field = field
        self.hint = hint
        self.stage = stage
        self.extension = extension
        self.input: dict[str, Any] | None = None
        self.cycle: tuple[Path, ...] = ()
        # A caller checking independent declarations may carry other findings
        # with the first failure. as_dict() still describes one location.
        self.related: tuple[DiagnosticError, ...] = ()
        self.warnings: tuple[DiagnosticError, ...] = ()
        self.coverage: dict[str, list[str]] | None = None
        self.match: dict[str, Any] | None = None
        self.origin: dict[str, Any] | None = None
        super().__init__(message)

    @classmethod
    def ambiguous_node(cls, path: str | Path) -> 'DiagnosticError':
        return cls('ambiguous_node', 'A node occurs twice. Use deepcopy for another occurrence.',
                   path=path, field='blocks',
                   hint='Each occurrence needs its own node objects and starts with empty local state.')

    @classmethod
    def template_cycle(cls, paths: tuple[Path, ...]) -> 'DiagnosticError':
        chain = ' -> '.join(map(str, paths))
        error = cls('template_cycle', f'Circular template reference: {chain}', path=paths[-1],
                    hint='Remove the circular template link or recursive parser call.')
        error.cycle = paths
        return error

    @property
    def match_location(self) -> str | None:
        if not self.match:
            return None

        match = self.match
        location = f"{match['ast_stage']} AST, node {match['index']} ({match_trail(match)})"
        for rule in match['candidates']:
            if rule['selected'] and rule['identifier'] == self.extension:
                return f"{location}, selector {rule['selector']!r}"
        return location

    @property
    def origin_location(self) -> str | None:
        if not self.origin:
            return None
        origin = self.origin
        label = origin['node'] + ('#' + origin['id'] if origin['id'] else '')
        location = f"node {origin['index']} ({label}), selector {origin['selector']!r}"
        if self.stage == 'defer':
            return f"registered by {origin['identifier']} at {location}"
        return location

    @property
    def input_label(self) -> str | None:
        if not self.input:
            return None
        reference = self.input.get('identity') or self.input.get('selector')
        return f"{self.input['provider']}::{reference}" if reference else self.input['provider']

    def __str__(self):
        message = self.message
        if self.origin:
            message = f'{message} ({self.origin_location})'
        if self.match:
            message = f'{message} at {self.match_location}'
        if self.input and any(self.input.get(key) for key in ('identity', 'selector', 'role')):
            message = f'{self.input_label}: {message}'
        if self.path and not message.startswith(self.path):
            message = f'{self.path}: {message}'
        if self.input and self.input.get('role'):
            message = f"[{self.input['role']}] {message}"
        label = self.stage
        if self.extension:
            label = self.extension if self.extension.startswith(f'{self.stage}::') else f'{self.stage} {self.extension}'
        return f'[{label}] {message}' if label else message

    def at(self, path: str | Path) -> 'DiagnosticError':
        if self.path is None:
            self.path = str(path)
        return self

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = dict(code=self.code, message=self.message, path=self.path,
                                      field=self.field, hint=self.hint)
        if self.pandoc_event:
            result['pandoc_event'] = self.pandoc_event
        if self.line is not None:
            result['line'] = self.line
        if self.column is not None:
            result['column'] = self.column
        if self.input:
            result['input'] = dict(self.input)
        if self.origin:
            result['origin'] = dict(self.origin)
        if self.match:
            result['match'] = self.match
        if self.stage:
            result.update(stage=self.stage, extension=self.extension)
        return result


@contextmanager
def source_errors(path, *, field=None):
    """Keep the innermost file or package reference when loading nested YAML."""
    try:
        yield
    except DiagnosticError as error:
        error.at(path)
        raise
    except (ValueError, OSError) as error:
        raise DiagnosticError('template_io' if isinstance(error, OSError) else 'invalid_template',
                              str(error).removeprefix(f'{path}: '), path=path, field=field,
                              hint='Check the template path, frontmatter and includes.') from error


def _rule_origin(record):
    # Project only the execution identity, never the report, exports or input path.
    if record is not None:
        return {k: record[k] for k in ('identifier', 'stage', 'name', 'plugin', 'selector', 'node', 'index', 'id')}


def locate_diagnostic(item, stage, name, path, *, rule=None):
    """Fill only missing context, preserving a nested callback's own location."""
    item.at(path)
    if item.stage is None:
        item.stage = stage
        if item.extension is None:
            item.extension = name
        if item.origin is None and item.match is None and item.input is None:
            item.origin = _rule_origin(rule)


def attached_diagnostic(error):
    """Read context added at an inner boundary without walking unrelated exception chains."""
    if isinstance(error, DiagnosticError):
        return error
    detail = getattr(error, '_typeast_diagnostic', None)
    return detail if isinstance(detail, DiagnosticError) else None


def attach_diagnostic(error, detail):
    """Preserve a native exception for Python callers until a diagnostic boundary is reached."""
    error._typeast_diagnostic = detail
    return error


@contextmanager
def extension_boundary(stage, name, path, *, rule=None):
    """Attach the innermost invocation to errors without hiding an existing diagnostic."""
    try:
        yield
    except Exception as error:
        diagnostic = attached_diagnostic(error)
        if diagnostic is None:
            code = 'io_error' if isinstance(error, OSError) else 'extension_failed'
            diagnostic = DiagnosticError(code, str(error) or type(error).__name__, path=path,
                                         stage=stage, extension=name,
                                         hint='Check this extension and its input values.')
            diagnostic.origin = _rule_origin(rule)
        else:
            for item in (diagnostic, *diagnostic.related):
                if item.stage is None and item.code == 'invalid_ast' and stage in ('parser', 'transform'):
                    item.code = f'invalid_{stage}_result'
                locate_diagnostic(item, stage, name, path, rule=rule)
            if error is diagnostic:
                raise
        raise diagnostic from error
