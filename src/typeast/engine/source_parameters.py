"""Entry and lexical parameter resolution shared by readers and builds."""
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

from .diagnostics import DiagnosticError, source_errors
from .metadata import (ProfileSelector, local_parameters, merge_metadata, parse_yaml_metadata,
                       resolve_metadata_includes, resolve_profile)
from .parameters import Metadata, namespaces, view
from .providers import Scope, overlay, provided
from .selectors import Cursor, child_slots
from .sources import LocalDiv, SourceDiv, classes, div_parameters, has_parameters, take_source
from .template import Template, pop_parser
from .validation import validate_document


@dataclass(frozen=True, slots=True)
class LoadedSource:
    """A source after parameter resolution, before any parser or hook has run."""
    path: Path
    body: str
    declared: dict
    params: dict
    profile: str | None
    parser: str | None
    identifier: str | None = None

    def _as_template(self):
        # The pipeline consumes queues and allows callbacks to edit their template.
        return Template(self.path, deepcopy(self.params), self.body, self.parser, self.identifier,
                        _declared=self.declared)


@dataclass(frozen=True, kw_only=True)
class ParameterLoader:
    """Resolve parameters without loading a pipeline, executing plugins or parsing the body.

    Defaults apply to every independent entry unless `entry` restricts them to one path.
    Only explicitly enabled packages can supply plugin presets.
    """
    defaults: str | Path | Mapping | None = None
    entry: str | Path | None = None
    packages: Mapping | None = None
    profile: str | ProfileSelector | None = None

    def __post_init__(self):
        if self.entry is not None:
            object.__setattr__(self, 'entry', Path(self.entry).resolve())
        if self.defaults is not None and not isinstance(self.defaults, Mapping):
            object.__setattr__(self, 'defaults', Path(self.defaults).resolve())

    def load(self, source: str | Path | Template, *, profile: str | ProfileSelector | None = None,
             overrides: Mapping | None = None) -> LoadedSource:
        """Load one independent entry, selecting a profile before applying runtime values."""
        requested = self.profile if profile is None else profile
        return self._load(source, profile=requested, overrides=overrides, child=False)

    def load_child(self, source: str | Path | Template, *, profile: str | None = None) -> LoadedSource:
        """Apply the entry's selected profile locally, without defaults or build queues."""
        return self._load(source, profile=profile, overrides=None, child=True)

    def _with_defaults(self, params, path):
        if self.defaults is None or (self.entry is not None and path != self.entry):
            return params
        if isinstance(self.defaults, Path):
            owner = self.defaults
            defaults = parse_yaml_metadata(owner)
        else:
            owner, defaults = path, self.defaults
        defaults = resolve_metadata_includes(defaults, owner, packages=self.packages)
        # Only the source, its selected profile or a runtime override chooses the parser.
        defaults.pop('parser', None)
        return merge_metadata(defaults, params)

    def _load(self, source, *, profile, overrides, child):
        path = Path(source.path if isinstance(source, Template) else source).resolve()
        with source_errors(path):
            template = (source._snapshot(path, self.packages) if isinstance(source, Template)
                        else Template.load(path, packages=self.packages))
            if child:
                if profile is not None and (not isinstance(profile, str) or not profile.strip()):
                    raise DiagnosticError('invalid_profile', 'Pass the selected entry profile name or None.',
                                          path=path, field='profiles')
                selected = profile
                params = local_parameters(template.params, selected, path)
            else:
                values = self._with_defaults(template.params, path)
                params, selected = resolve_profile(values, path, profile, overrides=overrides, packages=self.packages)
            parser = pop_parser(params, path, template.parser)
            classes(params, path)
            namespaces(params, path)
            try:
                provided(params, path)
            except ValueError as error:
                raise DiagnosticError('invalid_params', str(error), path=path, field='provide') from error
            return LoadedSource(path, template.body, template._declared, params, selected, parser, template.identifier)


@dataclass(eq=False)
class Fields:
    path: Path
    values: dict
    providers: Scope
    defaults: dict
    local: dict | None
    cache: dict = field(default_factory=dict)

    @classmethod
    def entry(cls, path, values):
        classes(values, path)
        defaults = namespaces(values, path)
        return cls(path, values, Scope(provided(values, path)), defaults, None)

    def div(self, node, profile):
        """Return the lexical fields and any leading parameter block to consume."""
        typed = None
        if isinstance(node, SourceDiv):
            path, values = node.source_path, node.params
            if not isinstance(values, dict):
                raise DiagnosticError('invalid_params', 'Source parameters must be a mapping', path=path, field='params')
            if node['c'][0][2]:
                values = {**values, **div_parameters(node, path, profile, read_fence=False)}
            classes(values, path)
        else:
            local = isinstance(node, LocalDiv)
            fence = not local and has_parameters(node['c'][1])
            if not (node['c'][0][2] or local or fence):
                return self, None
            values = div_parameters(node, self.path, profile, read_fence=fence)
            if fence:
                # Keep the relative source declaration so later scans can resolve
                # it again if an extension moves the Div under a different parent.
                typed = values.copy()
            if local:
                values = {**values, **node.params}
            path = take_source(values, self.path)
        # An outer namespace is a default here. Only this occurrence's own
        # namespace takes precedence over its shorthand attributes.
        defaults = overlay(self.defaults, self.local) if self.local else self.defaults
        fields = Fields(path, values, self.providers.child(provided(values, path)),
                        defaults, namespaces(values, path))
        return fields, typed

    def metadata(self, stage='', name=''):
        key = stage, name
        if key not in self.cache:
            self.cache[key] = view(self.values, stage, name, self.providers, entry=self.defaults, local=self.local)
        return self.cache[key]


@dataclass(frozen=True, slots=True, eq=False)
class SourceMatch:
    """A selected Pandoc node and the lexical fields visible at this occurrence."""
    node: dict
    _fields: Fields = field(repr=False)
    _cursor: Cursor = field(repr=False)
    _view: 'SourceView' = field(repr=False)

    def closest(self, selector: str) -> 'SourceMatch | None':
        """Match this occurrence or its nearest matching ancestor, with that node's fields."""
        match = self._cursor.closest(selector)
        if match is self._cursor:
            return self
        return self._view._match(match) if match is not None else None

    @property
    def path(self) -> Path:
        return self._fields.path

    @property
    def meta(self) -> Metadata:
        """Ordinary fields and inherited providers, without selecting an extension."""
        return self._fields.metadata()

    def meta_for(self, stage: Literal['parser', 'transform', 'write', 'layout', 'hook'], name: str) -> Metadata:
        """View an extension's options without registering or invoking it."""
        return self._fields.metadata(stage, name)


@dataclass(frozen=True, slots=True, eq=False)
class SourceView:
    """A scope index for one tree at query time. Only the root and declaring Divs retain fields."""
    tree: dict
    _scopes: dict[int, Fields] = field(repr=False)

    @classmethod
    def _read(cls, source: LoadedSource, tree, read_body):
        with source_errors(source.path):
            params = deepcopy(source.params)
            origin = take_source(params, source.path)
            if tree is None:
                tree = read_body(source.body, source.path.parent)
        return cls._from_tree(tree, origin, params, source.profile)

    @classmethod
    def _from_tree(cls, tree, origin, params, profile):
        with source_errors(origin):
            validate_document(tree)
            root = Fields.entry(origin, params)
            return cls._index(tree, root, profile)

    @classmethod
    def _index(cls, tree, root, profile, *, bind=None, parent=None):
        """Build the source index during the same walk that optionally binds render frames."""
        scopes = {id(tree): root}

        def collect(node, fields):
            key = id(node)
            if key in scopes:
                raise DiagnosticError.ambiguous_node(fields.path)
            scopes[key] = fields

        walk_parameters(tree['blocks'], root, profile, declare=collect, bind=bind, parent=parent)
        return cls(tree, scopes)

    @property
    def parameters(self) -> tuple[tuple[Path, dict], ...]:
        """Return independent declarations, starting with the source entry."""
        return tuple((fields.path, deepcopy(fields.values)) for fields in self._scopes.values())

    def select(self, selector: str) -> list[SourceMatch]:
        """Select in document order, including the document itself for :root."""
        return [self._match(cursor) for cursor in Cursor(self.tree).matching(selector, include_self=True)]

    def _match(self, cursor: Cursor) -> SourceMatch:
        # A match can itself be a declaration. The document always owns a scope.
        owner = cursor
        while (fields := self._scopes.get(id(owner.node))) is None:
            owner = cast(Cursor, owner.parent)
        return SourceMatch(cursor.node, fields, cursor, self)


def walk_parameters(items, inherited, profile, *, declare=None, bind=None, parent=None):
    """Visit scopes in document order. A binding callback sees each content occurrence."""
    for owner, slot, node in child_slots(items):
        fields, typed = inherited, None
        if node['t'] == 'Div':
            fields, typed = inherited.div(node, profile)
        frame = bind(owner, slot, node, parent, fields, typed) if bind is not None else None
        if typed is not None:
            # Binding can replace a raw Div with a scoped one, consuming its parameter block.
            node = owner[slot]
        # Index the surviving occurrence, including a Div promoted by bind().
        if declare is not None and fields is not inherited:
            declare(node, fields)
        if isinstance(node.get('c'), (list, dict)):
            walk_parameters(node['c'], fields, profile, declare=declare, bind=bind, parent=frame)
