"""Per-document node identity and render state for resolved lexical scopes."""
from types import MappingProxyType

from .diagnostics import DiagnosticError
from .selectors import Cursor
from .source_parameters import Fields, walk_parameters
from .sources import LocalDiv, SourceDiv


_EMPTY = MappingProxyType({})


class NodeScope(Cursor):
    """A node in one occurrence of the document. State is never shared across builds."""
    __slots__ = ('fields', '_state', 'exports', 'section_mark', 'rules', 'index')

    def __init__(self, node, parent, fields, index, previous):
        super().__init__(node, parent)
        self.fields = fields
        self.index = index
        # Most words and spaces need no state, matches or section data.
        self._state = previous._state if previous else None
        self.exports = previous.exports if previous else ()
        self.section_mark = previous.section_mark if previous else None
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
        fields = Fields.entry(path, tree['meta'])
        self.root = NodeScope(tree, None, fields, 0, previous.root if previous else None)
        self.frames = {id(tree): self.root}
        self.sources = []

        def bind(owner, slot, node, parent, fields, typed):
            if typed is not None:
                node['c'][1].pop(0)
                if previous is None:
                    # Preserve typed options across hooks while keeping attributes editable.
                    # The final scan must retain the exact nodes returned by transform.
                    node = owner[slot] = LocalDiv(node)
                    attrs = dict(node['c'][0][2])
                    node.params = {k: v for k, v in typed.items() if k not in attrs or v != attrs[k]}
            return self._add(node, parent, fields, previous)

        walk_parameters(tree['blocks'], fields, profile, bind=bind, parent=self.root)

    def _add(self, node, parent, fields, previous):
        if isinstance(node, SourceDiv):
            self.sources.append(node)
        # Previous frames keep the original objects alive. Only object identity carries state.
        key = id(node)
        if key in self.frames:
            raise DiagnosticError('ambiguous_node', 'A node occurs twice. Use deepcopy for another occurrence.',
                                  path=fields.path, field='blocks',
                                  hint='Each occurrence needs its own node objects and starts with empty local state.')
        old = previous.frames.get(key) if previous else None
        frame = NodeScope(node, parent, fields, len(self.frames), old)
        self.frames[key] = frame
        return frame
