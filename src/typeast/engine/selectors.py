"""Selectors over Pandoc nodes. Arrays such as Table rows do not introduce ancestors."""
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
import re
from typing import Any, TypeVar, cast

from .diagnostics import DiagnosticError
from .validation import CONTENT_TYPES, is_content


_ATTR_FIRST = frozenset('Div Span Table Figure Link Image Code CodeBlock'.split())
_NAME = r'[\w-]+'
_TOKEN = re.compile(
    rf'(?P<id>#{_NAME})|(?P<classname>\.{_NAME})|(?P<root>:root\b)|'
    rf'''\[\s*(?P<attr>[\w:-]+)\s*(?:=\s*(?:"([^"]*)"|'([^']*)'|({_NAME}))\s*)?\]''')
_TYPE = re.compile(r'[a-zA-Z][\w-]*|\*')


def attributes(node):
    kind = node.get('t')
    if kind == 'Header':
        return node['c'][1]
    if kind in _ATTR_FIRST:
        return node['c'][0]
    return '', (), ()


@dataclass(frozen=True)
class Simple:
    kind: str
    tests: tuple

    def matches(self, frame):
        if self.kind != '*' and self.kind != frame.kind:
            return False
        if not self.tests:
            return frame.parent is not None or self.kind != '*'
        identifier, classes, attrs = attributes(frame.node)
        for key, value in self.tests:
            if key == '#':
                if value != identifier:
                    return False
            elif key == '.':
                if value not in classes:
                    return False
            elif key == ':root':
                if frame.parent is not None:
                    return False
            elif not any(k == key and (value is None or v == value) for k, v in attrs):
                return False
        return True


@dataclass(frozen=True)
class Branch:
    steps: tuple
    specificity: tuple

    def matches(self, frame, index=-1):
        relation, simple = self.steps[index]
        if not simple.matches(frame):
            return False
        if not relation:
            return True
        ancestor = frame.parent
        while ancestor is not None:
            if self.matches(ancestor, index - 1):
                return True
            if relation == '>':
                break
            ancestor = ancestor.parent
        return False


@dataclass(frozen=True)
class Selector:
    branches: tuple

    def score(self, frame):
        return max((b.specificity for b in self.branches if b.matches(frame)), default=None)


@lru_cache(maxsize=512)
def compile_selector(text):
    """Parse once. Reject malformed or unsupported syntax rather than partially matching."""
    pos = 0

    def invalid():
        return DiagnosticError('invalid_selector', f'Invalid selector {text!r} at character {pos + 1}',
                               field='selector', hint='Use Pandoc types, :root, .class, #id, [attr], space, > or comma.')

    if not isinstance(text, str) or not text.strip():
        raise invalid()
    text = text.strip()
    branches = []
    while True:
        steps, relation = [], ''
        ids = qualifiers = types = 0
        while True:
            kind = _TYPE.match(text, pos)
            if kind:
                if kind[0] not in ('*', 'Document') and kind[0] not in CONTENT_TYPES:
                    raise invalid()
                pos = kind.end()
                types += kind[0] != '*'
            tests = []
            while match := _TOKEN.match(text, pos):
                pos = match.end()
                if match['attr']:
                    value = next((v for v in match.groups()[-3:] if v is not None), None)
                    tests.append((match['attr'], value))
                elif match['root']:
                    tests.append((':root', None))
                else:
                    tests.append((match[0][0], match[0][1:]))
                ids += bool(match['id'])
                qualifiers += not match['id']
            if not (kind or tests):
                raise invalid()
            steps.append((relation, Simple(kind[0] if kind else '*', tuple(tests))))
            end = pos
            while pos < len(text) and text[pos].isspace():
                pos += 1
            if pos == len(text) or text[pos] == ',':
                break
            if text[pos] == '>':
                relation = '>'
                pos += 1
                while pos < len(text) and text[pos].isspace():
                    pos += 1
            elif pos != end:
                relation = ' '
            else:
                raise invalid()
        branches.append(Branch(tuple(steps), (ids, qualifiers, types)))
        if pos == len(text):
            return Selector(tuple(branches))
        pos += 1
        while pos < len(text) and text[pos].isspace():
            pos += 1


def child_slots(items):
    """Yield each content node with its slot, through Pandoc arrays and citation maps."""
    entries = enumerate(items) if isinstance(items, list) else items.items()
    for key, item in entries:
        if isinstance(item, dict) and 't' in item:
            if is_content(item):
                yield items, key, item
        elif isinstance(item, (list, dict)):
            yield from child_slots(item)


def children(value):
    """Yield immediate tagged children, including inlines in citations and table cells."""
    if isinstance(value, dict) and 't' in value:
        if is_content(value):
            yield value
    elif isinstance(value, (list, dict)):
        for _, _, node in child_slots(value):
            yield node


_Cursor = TypeVar('_Cursor', bound='Cursor')


@dataclass(slots=True, eq=False)
class Cursor:
    node: dict[str, Any]
    parent: 'Cursor | None' = None

    @property
    def kind(self) -> str:
        return self.node.get('t', 'Document')

    @property
    def contents(self) -> Any:
        return self.node.get('c') if self.parent is not None else self.node['blocks']

    def matches(self, selector: str) -> bool:
        return compile_selector(selector).score(self) is not None

    def closest(self: _Cursor, selector: str) -> _Cursor | None:
        pattern = compile_selector(selector)
        current: Cursor | None = self
        while current is not None:
            if pattern.score(current) is not None:
                # A scope's ancestors use the same cursor class as the scope.
                return cast(_Cursor, current)
            current = current.parent
        return None

    def select(self, selector: str) -> list[dict[str, Any]]:
        """Return a snapshot of descendant nodes, preserving the outer ancestry."""
        return [frame.node for frame in self.matching(selector)]

    def matching(self, selector: str, *, include_self: bool = False) -> Iterator['Cursor']:
        """Keep the ancestor chain available to callers that need the match's context."""
        pattern = compile_selector(selector)
        if include_self and pattern.score(self) is not None:
            yield self
        for frame in self.descendants():
            if pattern.score(frame) is not None:
                yield frame

    def descendants(self) -> Iterator['Cursor']:
        for node in children(self.contents):
            frame = Cursor(node, self)
            yield frame
            yield from frame.descendants()


def select(value: dict | list, selector: str) -> list[dict]:
    """Query a Pandoc document, list of blocks or individual node, including the supplied root."""
    root = Cursor(value if isinstance(value, dict) and 'blocks' in value else {'blocks': value})
    return [frame.node for frame in root.matching(selector, include_self=value is root.node)]
