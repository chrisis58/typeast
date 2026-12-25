"""Typed declarations for reusable Word styles."""
from collections.abc import Mapping
from dataclasses import dataclass, field
import re
from typing import Literal

from .providers import freeze
from .metadata import metadata_mapping, to_meta


def _thaw(value):
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class StyleSpec:
    """A stable configuration key with Word formatting and an optional display name.

    Omit kind for a style defined by the reference document, such as a
    display-name-only customization of an optional cover style.
    """

    key: str
    kind: Literal['paragraph', 'character', 'table'] | None = None
    display_name: str | None = None
    options: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.key, str) or not self.key or self.key != self.key.strip():
            raise ValueError('StyleSpec.key must be a nonempty, trimmed name')
        if self.kind not in {None, 'paragraph', 'character', 'table'}:
            raise ValueError(f'{self.key}: invalid style kind {self.kind!r}')
        if self.options.keys() & {'type', 'display-name'}:
            raise ValueError(f'{self.key}: specify kind and display_name on StyleSpec')
        object.__setattr__(self, 'options', freeze(self.options))

    def to_metadata(self):
        return to_meta(self.definition())

    def definition(self):
        options = dict(self.options)
        if self.kind is not None:
            options['type'] = self.kind
        if self.display_name is not None:
            options['display-name'] = self.display_name
        return _thaw(options)

    def attribute(self):
        """A Pandoc attribute that refers to the stable key."""
        return ['custom-style', self.key]

    def wrap(self, blocks):
        """Apply a paragraph style to Pandoc blocks."""
        if self.kind not in {None, 'paragraph'}:
            raise ValueError(f'{self.key}: use a paragraph style to wrap blocks')
        return {'t': 'Div', 'c': [['', [], [self.attribute()]], blocks]}


@dataclass(frozen=True, slots=True)
class StyleSet:
    """A named group of Word styles shared by renderer declarations."""

    name: str
    styles: tuple[StyleSpec, ...]

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', self.name):
            raise ValueError(f'Invalid style set name: {self.name!r}')
        specs = tuple(self.styles)
        if not specs:
            raise ValueError(f'{self.name}: expected at least one style')
        keys = set()
        for spec in specs:
            if not isinstance(spec, StyleSpec):
                raise TypeError(f'{self.name}: expected a StyleSpec')
            if spec.key in keys:
                raise ValueError(f'{self.name}: duplicate style key: {spec.key}')
            keys.add(spec.key)
        object.__setattr__(self, 'styles', specs)


def explicit_style_keys(meta, *, part=False, generated=(), defaults=None):
    """Collect direct style references and explicit document overrides."""
    docx = metadata_mapping(meta.get('docx', {}), 'docx')
    if defaults:
        yield from defaults.style_keys(docx, part=part)
    if not part:
        yield from metadata_mapping(docx.get('styles', {}), 'docx.styles').keys() - generated


class ResolvedStyles(Mapping):
    """Read-only definitions, including workspace and entry overrides."""

    def __init__(self, styles):
        self._styles = freeze(styles)

    def __iter__(self):
        return iter(self._styles)

    def __len__(self):
        return len(self._styles)

    def __getitem__(self, key):
        return self._styles[key]

    def display_name(self, style):
        from .docx_writer import style_display_name
        key = style.key if isinstance(style, StyleSpec) else style
        return style_display_name({key: to_meta(self.get(key, {}))}, key)


class StyleRegistry:
    """Per-engine registrations. An empty scope applies to every document."""

    def __init__(self):
        self.groups = {}
        self.specs = {}
        # Preserve declared dependencies even when global registration clears the scope.
        self.by_renderer = {}

    def copy(self):
        other = StyleRegistry()
        other.groups = self.groups.copy()
        other.specs = self.specs.copy()
        other.by_renderer = self.by_renderer.copy()
        return other

    @staticmethod
    def _union(first, second):
        return first | second if first and second else frozenset()

    def add(self, items, renderers=()):
        scope = frozenset(renderers)
        for item in items:
            if isinstance(item, StyleSet):
                previous = self.groups.get(item.name)
                if previous and previous[0] is not item:
                    raise ValueError(f'Duplicate style set name: {item.name}')
                combined = self._union(previous[1], scope) if previous else scope
                self.groups[item.name] = item, combined
                for spec in item.styles:
                    self._add_spec(spec, scope)
                for renderer in scope:
                    names = self.by_renderer.get(renderer, ())
                    if item.name not in names:
                        self.by_renderer[renderer] = (*names, item.name)
            elif isinstance(item, StyleSpec):
                self._add_spec(item, scope)
            else:
                raise TypeError('Expected a StyleSpec or StyleSet')

    def _add_spec(self, spec, scope):
        previous = self.specs.get(spec.key)
        if previous:
            if previous[0] is not spec:
                raise ValueError(f'Duplicate style key: {spec.key}')
            scope = self._union(previous[1], scope)
        self.specs[spec.key] = spec, scope

    def active_names(self, renderers, explicit_keys):
        return sorted(name for name, (group, scope) in self.groups.items()
                      if not scope or scope & renderers or any(s.key in explicit_keys for s in group.styles))

    def metadata(self, renderers, active_names):
        selected = {spec.key for name in active_names for spec in self.groups[name][0].styles}
        return {key: spec.definition() for key, (spec, scope) in self.specs.items()
                if key in selected or not scope or scope & renderers}
