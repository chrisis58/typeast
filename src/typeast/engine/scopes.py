"""Per-document AST ancestry and lexical metadata, independent of Word sections."""
from dataclasses import dataclass, field
from types import MappingProxyType

from .diagnostics import DiagnosticError
from .parameters import namespaces, view
from .providers import Scope, overlay, provided
from .selectors import Cursor, children
from .sources import SourceDiv, classes, div_parameters, has_parameters, take_source


class _LocalDiv(dict):
    """Keep typed options outside the JSON tree after consuming an authored parameter fence."""


@dataclass(eq=False)
class Fields:
    path: object
    values: dict
    providers: Scope
    defaults: dict
    local: dict | None
    cache: dict = field(default_factory=dict)

    def child(self, path, values):
        # An outer namespace is a default here. Only this occurrence's own
        # namespace takes precedence over its shorthand attributes.
        defaults = overlay(self.defaults, self.local) if self.local else self.defaults
        return Fields(path, values, self.providers.child(provided(values, path)),
                      defaults, namespaces(values, path))

    def metadata(self, stage='', name=''):
        key = stage, name
        if key not in self.cache:
            self.cache[key] = view(self.values, stage, name, self.providers, entry=self.defaults, local=self.local)
        return self.cache[key]


_EMPTY = MappingProxyType({})


class NodeScope(Cursor):
    """A node in one occurrence of the document. State is never shared across builds."""
    __slots__ = ('fields', '_state', 'exports', 'rules', 'index')

    def __init__(self, node, parent, fields, index, previous):
        super().__init__(node, parent)
        self.fields = fields
        self.index = index
        # Most words and spaces need no state, matches or section data.
        self._state = previous._state if previous else None
        self.exports = previous.exports if previous else ()
        self.rules = _EMPTY

    @property
    def state(self):
        if self._state is None:
            self._state = {}
        return self._state

    def add_rule(self, event, rule):
        if self.rules is _EMPTY:
            self.rules = {}
        self.rules.setdefault(event, []).append(rule)

    def add_exports(self, name, values):
        self.exports += ((name, self.path, values),)

    @property
    def path(self):
        return self.fields.path

    @property
    def meta(self):
        return self.fields.metadata()


class Scopes:
    """Index only content nodes. Attr triples, table geometry and enums are not content."""
    def __init__(self, tree, path, profile, *, previous=None):
        fields = tree['meta']
        classes(fields, path)
        entry = namespaces(fields, path)
        self.profile = profile
        self.root = NodeScope(tree, None, Fields(path, fields, Scope(provided(fields, path)), entry, None),
                              0, previous.root if previous else None)
        self.frames = {id(tree): self.root}
        self.sources = []
        if previous is None:
            # Typed options must survive further hooks and scans. The last scan
            # consumes any new parameter fences in place to preserve node identity.
            consume_parameters(tree['blocks'], path, profile)
        self._collect(tree['blocks'], self.root, previous)

    def _collect(self, items, parent, previous):
        for node in children(items):
            fields = parent.fields
            if node['t'] == 'Div':
                if isinstance(node, SourceDiv):
                    self.sources.append(node)
                    values = node.params
                    if not isinstance(values, dict):
                        raise DiagnosticError('invalid_params', 'Source parameters must be a mapping',
                                              path=node.source_path, field='params')
                    if node['c'][0][2]:
                        values = {**values, **div_parameters(node, node.source_path, self.profile, read_fence=False)}
                    classes(values, node.source_path)
                    fields = fields.child(node.source_path, values)
                elif node['c'][0][2] or isinstance(node, _LocalDiv) or has_parameters(node['c'][1]):
                    fence = not isinstance(node, _LocalDiv) and has_parameters(node['c'][1])
                    values = div_parameters(node, fields.path, self.profile, read_fence=fence)
                    if fence:
                        node['c'][1].pop(0)
                    if isinstance(node, _LocalDiv):
                        values = {**values, **node.params}
                    path = take_source(values, fields.path)
                    fields = fields.child(path, values)
            # The previous frames retain the original objects until this scan ends.
            # Neither Pandoc IDs, sibling positions nor structural equality carry state.
            old = previous.frames.get(id(node)) if previous else None
            if id(node) in self.frames:
                raise DiagnosticError('ambiguous_node', 'A node occurs twice. Use deepcopy for another occurrence.',
                                      path=fields.path, field='blocks',
                                      hint='Each occurrence needs its own node objects and starts with empty local state.')
            frame = NodeScope(node, parent, fields, len(self.frames), old)
            self.frames[id(node)] = frame
            if isinstance(node.get('c'), (list, dict)):
                self._collect(node['c'], frame, previous)


def consume_parameters(items, path, profile):
    """Consume only typed Div options. Source paths and options stay out of Pandoc JSON."""
    if isinstance(items, list):
        for index, node in enumerate(items):
            if not isinstance(node, (dict, list)):
                continue
            if (isinstance(node, dict) and node.get('t') == 'Div'
                    and not isinstance(node, (_LocalDiv, SourceDiv)) and has_parameters(node['c'][1])):
                values = div_parameters(node, path, profile)
                node['c'][1].pop(0)
                node = items[index] = _LocalDiv(node)
                attrs = dict(node['c'][0][2])
                # Preserve typed/profile overrides but keep ordinary attributes editable.
                node.params = {k: v for k, v in values.items() if k not in attrs or v != attrs[k]}
            consume_parameters(node, path, profile)
    elif isinstance(items, dict):
        if 't' in items:
            consume_parameters(items.get('c'), getattr(items, 'source_path', path), profile)
        else:
            for node in items.values():
                consume_parameters(node, path, profile)
