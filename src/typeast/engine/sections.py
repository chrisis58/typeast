"""Invocation-local writes and the read-only snapshot shared by layouts on a section."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
import json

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


class SectionWriter:
    """A renderer can submit data during its own call, but cannot read the section."""

    def __init__(self):
        self._pending = {}

    def export(self, key, value=_MISSING):
        if self._pending is None:
            raise ValueError('section.export is only available during renderer execution')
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
        return pending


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


@dataclass
class SectionNode:
    """An invocation's place in the logical tree, independent of callback execution order."""

    name: str
    path: Path
    explicit: bool
    splittable: bool = True
    ordinal: int = 0
    children: list = field(default_factory=list, repr=False)
    role: str = 'container'
    section_id: int | None = None
    data: SectionData | None = field(default=None, repr=False)

    @property
    def starts_section(self):
        return self.role in ('explicit', 'leaf')

    def assign(self, ids=None, owner=None):
        """Stop allocating sections below the first owner on each branch."""
        if ids is None:
            ids = count()
        if self.explicit and (owner is not None or not self.splittable):
            raise DiagnosticError('invalid_section_boundary',
                                  f'Renderer {self.name!r} requires an independent document section',
                                  field='renderer', path=self.path,
                                  hint='Use render-disable-section=true to embed this instance.')
        if owner is not None:
            self.role = 'inherited'
            self.section_id, self.data = owner.section_id, owner.data
        elif self.splittable and (self.explicit or not any(c.splittable for c in self.children)):
            self.role = 'explicit' if self.explicit else 'leaf'
            self.section_id = next(ids)
            self.data = SectionData(self.section_id)
            owner = self
        for child in self.children:
            child.assign(ids, owner)
