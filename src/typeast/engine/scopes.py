"""Per-document node identity and render state for resolved lexical scopes."""
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .diagnostics import DiagnosticError
from .parameters import Metadata
from .selectors import Cursor
from .source_parameters import Fields, SourceView, walk_parameters
from .sources import LocalDiv, SourceDiv


_EMPTY: MappingProxyType[str, list] = MappingProxyType({})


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
    def state(self) -> dict[Any, Any]:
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
    def path(self) -> Path:
        return self.fields.path

    @property
    def meta(self) -> Metadata:
        return self.fields.metadata()


def _unique_key(node, path, seen, consumed=()):
    key = id(node)
    if key in seen or key in consumed:
        raise DiagnosticError.ambiguous_node(path)
    return key


def checked_divs(tree):
    """Validate every content occurrence without consuming fences or allocating render frames."""
    seen = {id(tree)}
    divs = []

    def collect(owner, slot, node, parent, fields, typed):
        seen.add(_unique_key(node, fields.path, seen))
        if node['t'] == 'Div':
            divs.append(node)

    root = Fields.entry(tree.source_path, tree['meta'])
    walk_parameters(tree['blocks'], root, tree.profile, bind=collect)
    return divs


class Scopes:
    """Index only content nodes. Attr triples, table geometry and enums are not content."""
    def __init__(self, tree, path, profile, *, previous=None):
        fields = Fields.entry(path, tree['meta'])
        self.root = NodeScope(tree, None, fields, 0, previous.root if previous else None)
        self.frames = {id(tree): self.root}
        self.sources = []

        # Keep consumed nodes alive until the walk ends. A parameter fence and
        # the Div it promotes still count as occurrences in the original tree.
        consumed = {}

        def bind(owner, slot, node, parent, fields, typed):
            key = _unique_key(node, fields.path, self.frames, consumed)
            if typed is not None:
                attr, blocks = node['c']
                fence = blocks[0]
                consumed[_unique_key(fence, fields.path, self.frames, consumed)] = fence
                if previous is None:
                    # Preserve typed options across hooks while keeping attributes editable.
                    # The final scan must retain the exact nodes returned by transform.
                    consumed[key] = node
                    node = owner[slot] = LocalDiv(node)
                    key = id(node)
                    attrs = dict(attr[2])
                    node.params = {k: v for k, v in typed.items() if k not in attrs or v != attrs[k]}
                node['c'] = [attr, blocks[1:]]
            return self._add(key, node, parent, fields, previous)

        self.view = SourceView._index(tree, fields, profile, bind=bind, parent=self.root)

    def _add(self, key, node, parent, fields, previous):
        if isinstance(node, SourceDiv):
            self.sources.append(node)
        # Previous frames keep the original objects alive. Only object identity carries state.
        old = previous.frames.get(key) if previous else None
        frame = NodeScope(node, parent, fields, len(self.frames), old)
        self.frames[key] = frame
        return frame
