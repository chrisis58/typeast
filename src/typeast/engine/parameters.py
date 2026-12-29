"""Per-invocation views of document fields, extension options and lexical providers."""
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .diagnostics import DiagnosticError
from .providers import Scope, overlay


KINDS = ('parser', 'transform', 'write', 'layout', 'hook')
CONTROL_FIELDS = {'build', 'docx', 'include', 'classes', 'params', 'parser', 'profiles', 'provide',
                  'typeast'}


def namespaces(fields, path):
    """Check the shape even for unselected extensions, without requiring them to be installed."""
    def mapping(data, field):
        if not isinstance(data, Mapping):
            raise DiagnosticError('invalid_params', f'{field} must be a mapping', field=field, path=path)
        if not all(isinstance(k, str) and k.strip() and '.' not in k for k in data):
            raise DiagnosticError('invalid_params', f'{field} keys must be nonempty names without dots',
                                  field=field, path=path)
        return data

    result = mapping(fields.get('params', {}), 'params')
    for kind, entries in result.items():
        if kind not in KINDS:
            raise DiagnosticError('invalid_params', f'Unknown extension kind {kind!r}', path=path,
                                  field=f'params.{kind}', hint='Choose one of ' + ', '.join(KINDS))
        for name, options in mapping(entries, f'params.{kind}').items():
            mapping(options, f'params.{kind}.{name}')
    return result


class Metadata(Mapping):
    """Read-only snapshot. Access returns independent YAML values, even for mutable fields."""

    def __init__(self, fields: Mapping[str, Any] | None = None, *, params: Mapping[str, Any] | None = None,
                 scope: Scope | None = None) -> None:
        values = {k: v for k, v in (fields or {}).items() if k not in CONTROL_FIELDS}
        # A local value can also be a parameter. Snapshot each shared subtree once.
        self._fields, self._params = deepcopy((values, params or {}))
        self._scope = scope if scope is not None else Scope()

    def __getitem__(self, key):
        return deepcopy(self._fields[key])

    def __iter__(self):
        return iter(self._fields)

    def __len__(self):
        return len(self._fields)

    def param(self, key: str, default: Any = None) -> Any:
        """Read a dotted path in this extension's namespace, preserving explicit nulls."""
        if not isinstance(key, str) or not all(s.strip() for s in key.split('.')):
            raise ValueError('param requires a nonempty dotted key')
        value = self._params
        for segment in key.split('.'):
            if not isinstance(value, Mapping) or segment not in value:
                return default
            value = value[segment]
        return deepcopy(value)

    def inject(self, key: str, *, default: Any) -> Any:
        """Resolve an immutable value in the current lexical provide scope."""
        return self._scope.get(key, default=default)

    def _layout_options(self):
        # Dynamic write targets, validation and style selection use the same options.
        return deepcopy({**self._fields, **self._params})


def view(fields, kind, name, scope, *, entry=None, local=None):
    """Resolve inherited defaults, the local shorthand and the rule's own parameters."""
    options = (entry or {}).get(kind, {}).get(name, {})
    if local is not None:
        # Explicit attributes and typeast-params belong to this occurrence only.
        attrs = {k: v for k, v in fields.items() if k not in CONTROL_FIELDS}
        if attrs:
            options = overlay(options, attrs)
        own = local.get(kind, {}).get(name)
        if own:
            options = overlay(options, own)
    return Metadata(fields, params=options, scope=scope)
