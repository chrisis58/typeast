"""Lexical configuration for extension invocations, independent of execution order."""
from collections.abc import Mapping
from types import MappingProxyType

from .metadata import metadata_mapping


def freeze(value):
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(freeze(item) for item in value)
    if value is not None and not isinstance(value, (bool, int, float, str)):
        raise TypeError(f'Unsupported configuration value: {value!r}')
    return value


def provided(params, where):
    values = metadata_mapping(params.get('provide', {}), f'{where}: provide')

    def validate(mapping, path):
        for key, item in mapping.items():
            if not isinstance(key, str) or not key.strip() or '.' in key:
                raise ValueError(f'{where}: {path} keys must be nonempty names without dots')
            if isinstance(item, Mapping):
                validate(item, f'{path}.{key}')

    validate(values, 'provide')
    return values


def overlay(parent, local):
    """Merge nested configuration maps without mutating either layer. Explicit nulls, lists and scalars replace values."""
    result = dict(parent)
    for key, value in local.items():
        if isinstance(value, Mapping) and isinstance(parent.get(key), Mapping):
            value = overlay(parent[key], value)
        result[key] = value
    return result


class Scope:
    """An immutable snapshot shared by descendants with no overrides."""

    def __init__(self, values=None):
        self._values = freeze(values or {})

    def child(self, *layers):
        # Combining descendant layers first would lose an intermediate
        # replacement (e.g. mapping -> null -> mapping).
        effective = self._values
        for layer in layers:
            if layer:
                effective = overlay(effective, layer)
        return self if effective is self._values else Scope(effective)

    def get(self, key, default):
        if not isinstance(key, str) or not all(segment.strip() for segment in key.split('.')):
            raise ValueError('inject requires a nonempty dotted key')
        value = self._values
        for segment in key.split('.'):
            if not isinstance(value, Mapping) or segment not in value:
                return default
            value = value[segment]
        return value
