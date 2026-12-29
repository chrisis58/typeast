"""Invocation-local writes and the read-only snapshot shared by layouts on a section."""
from collections.abc import Mapping
from dataclasses import dataclass
import json
from typing import Literal, TypeAlias, overload

from .diagnostics import DiagnosticError
from .providers import freeze


def _export_snapshot(value):
    """Copy mappings and lists, rejecting keys and values that would be coerced."""
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise ValueError('exports keys must be strings')
        return {k: _export_snapshot(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_export_snapshot(v) for v in value]
    if value is None or isinstance(value, (str, int, bool, float)):
        return value
    raise ValueError(f'exports contains a non-JSON value of type {type(value).__name__}')


_MISSING = object()
_PageBreak: TypeAlias = Literal['none', 'before', 'after', 'all']


@dataclass(frozen=True)
class SectionMark:
    transform: str
    exclusive: bool
    page_break: _PageBreak


class SectionWriter:
    """Stage a logical section request and exports for one Transform invocation."""

    def __init__(self, name):
        self._name = name
        self._pending = {}
        self._mark = None

    def mark(self, *, exclusive: bool = False, page_break: _PageBreak = 'none') -> None:
        """Delimit the matched document or Div if it survives the final AST scan."""
        if self._pending is None:
            raise ValueError('section.mark is only available during rule execution')
        if not isinstance(exclusive, bool):
            raise DiagnosticError('invalid_section_mark', 'exclusive must be a bool', field='exclusive')
        if page_break not in ('none', 'before', 'after', 'all'):
            raise DiagnosticError('invalid_section_mark', 'page_break must be none, before, after or all',
                                  field='page_break')
        if self._mark is not None:
            raise DiagnosticError('section_overlap', 'A node can only be marked once', field='section')
        self._mark = SectionMark(self._name, exclusive, page_break)

    @overload
    def export(self, key: Mapping[str, object]) -> None: ...

    @overload
    def export(self, key: str, value: object) -> None: ...

    def export(self, key: str | Mapping[str, object], value: object = _MISSING) -> None:
        if self._pending is None:
            raise ValueError('section.export is only available during rule execution')
        if value is _MISSING:
            if not isinstance(key, Mapping):
                raise TypeError('section.export expects a mapping or a key and value')
            values = key
        else:
            if not isinstance(key, str):
                raise TypeError('section.export expects a string key')
            values = {key: value}
        try:
            copied = _export_snapshot(values)
            json.dumps(copied, allow_nan=False, ensure_ascii=False).encode('utf-8')
        except (TypeError, ValueError, RecursionError) as error:
            raise DiagnosticError('invalid_section_export', str(error), field='exports') from error
        for name in copied:
            if name in self._pending:
                raise DiagnosticError('duplicate_section_export', f'Duplicate section export {name!r}',
                                      field='exports')
        self._pending.update(copied)

    def _close(self):
        pending, self._pending = self._pending, None
        return pending, self._mark


class SectionData:
    """Merge successful contributions before exposing one immutable view per section."""

    def __init__(self, section_id=None):
        self.section_id = section_id
        self._values = {}
        self._sources = {}

    def include(self, origin, path, values):
        for key in values:
            if key in self._sources:
                raise DiagnosticError('duplicate_section_export',
                                      f'Section export {key!r} written by {self._sources[key]} and {origin}',
                                      field='exports', path=path)
        self._values.update(values)
        self._sources.update(dict.fromkeys(values, origin))

    def snapshot(self):
        return freeze(self._values)
