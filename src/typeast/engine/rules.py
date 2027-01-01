"""Resolve selector conflicts before running a single document-order transformation."""
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .diagnostics import DiagnosticError, extension_boundary
from .execution import Execution, emit_progress, sync_result
from .extensions import Rule
from .scopes import NodeScope
from .sections import SectionWriter
from .selectors import Cursor, attributes, compile_selector
from .sources import source_name
from .styles import ResolvedStyles
from .validation import validate_document, validate_replacement

if TYPE_CHECKING:
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    _NativeBlock = Paragraph | Table
else:
    # Keep python-docx out of the import path for parsing and static checks.
    _NativeBlock = Any


@dataclass(frozen=True, eq=False)
class Registration:
    declaration: Rule
    callback: Callable[..., Any]
    source: str
    order: int

    @property
    def key(self):
        return self.declaration.key or f'{self.source}:{self.declaration.name}'

    @cached_property
    def identifier(self):
        return f'{self.declaration.stage}::{self.declaration.name}'

    def matches_callback(self, callback):
        # Each lookup can create a fresh bound method. Never compare plugins by value.
        if self.callback is callback:
            return True
        owner = getattr(self.callback, '__self__', None)
        return (owner is not None and owner is getattr(callback, '__self__', None)
                and getattr(self.callback, '__func__', self.callback) is getattr(callback, '__func__', callback))

    def describe(self):
        d = self.declaration
        return dict(identifier=self.identifier, stage=d.stage, name=d.name, plugin=self.source,
                    when=d.when, selector=d.selector, key=self.key)


class RuleIndex:
    """Index each branch by its rightmost type, class or ID. Never traverse per rule."""

    def __init__(self, registrations):
        self.index = defaultdict(list)
        for ordinal, rule in enumerate(registrations):
            for branch in compile_selector(rule.declaration.selector).branches:
                simple = branch.steps[-1][1]
                token = next(((key, value) for key, value in simple.tests if key in ('#', '.')), None)
                kind = 'Document' if (':root', None) in simple.tests else simple.kind
                self.index[token or ('type', kind)].append((ordinal, rule, branch))
        self.universal = self.index.get(('type', '*'), ())

    @cached_property
    def root_layouts(self):
        # Document has no attributes or ancestors. Its winners depend only on
        # registrations, so use the ordinary cascade once per index, without a tree.
        matches = self.resolve(Cursor({}), ('layout',), explain=True)
        return frozenset(item['identifier'] for item in matches if item['selected'])

    def explain(self, frame, stages):
        """Snapshot only selector identity. Never expose attributes, metadata or plugin state."""
        def describe(item):
            identifier, classes, _ = attributes(item.node)
            return dict(node=item.kind, index=item.index, id=identifier, classes=list(classes))

        ancestors = []
        parent = frame.parent
        while parent is not None:
            ancestors.append(describe(parent))
            parent = parent.parent
        return dict(**describe(frame), ancestors=ancestors[::-1],
                    candidates=self.resolve(frame, stages, explain=True))

    def resolve(self, frame, stages, *, explain=False, report=None):
        identifier, classes, _ = attributes(frame.node)
        by_type = self.index.get(('type', frame.kind), ())
        if not (by_type or self.universal or identifier or classes):
            return [] if explain else ()
        matches = [self.universal, by_type]
        if identifier:
            matches.append(self.index.get(('#', identifier), ()))
        for name in classes:
            matches.append(self.index.get(('.', name), ()))
        groups = defaultdict(dict)
        for ordinal, rule, branch in chain.from_iterable(matches):
            d = rule.declaration
            if d.stage not in stages or not branch.matches(frame):
                continue
            group = groups[d.stage, d.when, rule.key]
            rank = (rule.order >= 0, branch.specificity, rule.order)
            if rule not in group or group[rule][0] < rank:
                group[rule] = rank, ordinal
        winners, details = [], []
        for (_, when, key), group in groups.items():
            rank = max(score for score, _ in group.values())
            selected = [r for r, (score, _) in group.items() if score == rank]
            if len(selected) != 1 and not explain:
                names = ', '.join(f'{r.identifier} ({r.declaration.selector})' for r in selected)
                error = DiagnosticError('rule_conflict', f'{key!r} on {frame.kind} matches {names} at equal priority',
                                        path=frame.path, field='key', stage=selected[0].declaration.stage,
                                        hint='Use a more specific selector or give independent operations different keys.')
                if report is None:
                    raise error
                report(frame, error, conflict=True, key=key, when=when)
                # Never choose an arbitrary winner. Other keys remain independent.
                continue
            if not explain:
                winner, = selected
                winners.append((group[winner][1], winner))
            else:
                # A preview may contain a tie that later AST callbacks remove.
                winner = selected[0] if len(selected) == 1 else None
                for rule, (score, _) in group.items():
                    if winner is None and score == rank:
                        reason = 'equal_priority'
                    elif rule is winner:
                        reason = 'only_match' if len(group) == 1 else 'highest_priority'
                    elif score[0] != rank[0]:
                        reason = 'builtin'
                    elif score[1] != rank[1]:
                        reason = 'lower_specificity'
                    else:
                        reason = 'earlier_plugin'
                    details.append(dict(**rule.describe(), selected=rule is winner,
                                        specificity=list(score[1]), reason=reason))
        if explain:
            return details
        for _, rule in sorted(winners):
            d = rule.declaration
            frame.add_rule(d.when or d.stage, rule)
        return details


@dataclass(kw_only=True)
class RuleContext(Execution):
    """A rule sees the current node, its ancestors, and document-local services."""
    _frame: NodeScope = field(repr=False)
    root: NodeScope
    state: dict[Any, Any]
    styles: ResolvedStyles

    @property
    def path(self) -> Path:
        return self._frame.path

    @property
    def node(self) -> dict[str, Any]:
        return self._frame.node

    @property
    def local(self) -> dict[Any, Any]:
        """Build-local state of this node object, shared across rules and stages.

        Retain the node to retain its state. New nodes, including copies with
        the same Pandoc ID, start empty. State is never embedded in the AST.
        """
        return self._frame.state

    def closest(self, selector: str) -> NodeScope | None:
        return self._frame.closest(selector)

    def select(self, selector: str) -> list[dict[str, Any]]:
        return self._frame.select(selector)

    def matches(self, selector: str) -> bool:
        return self._frame.matches(selector)


@dataclass(kw_only=True)
class TransformContext(RuleContext):
    section: SectionWriter
    _callbacks: list[Callable[[], object]] | None = field(default_factory=list, repr=False)

    def defer(self, callback: Callable[[], object]) -> None:
        if self._callbacks is None:
            raise RuntimeError('defer is only available during a transform')
        if not callable(callback):
            raise TypeError('deferred callback must be callable')
        self._callbacks.append(callback)


@dataclass(kw_only=True)
class WriteContext(RuleContext):
    elements: tuple[_NativeBlock, ...]

    @property
    def native(self) -> _NativeBlock:
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        objects = self.elements
        if self.node['t'] in ('Table', 'Header', 'Para', 'Plain'):
            kind = Table if self.node['t'] == 'Table' else Paragraph
            objects = tuple(o for o in objects if isinstance(o, kind))
        if len(objects) != 1:
            raise DiagnosticError('docx_mapping_invalid', f'Expected a single {self.node["t"]} object, got {len(objects)}',
                                  field='native', hint='Use ctx.elements to visit a block range.')
        return objects[0]


def context_fields(engine, rule, frame, run):
    d = rule.declaration
    return dict(_frame=frame, root=engine.scopes.root, state=engine.state, styles=engine.resolved_styles,
                meta=frame.fields.metadata(d.stage, d.name), **run.context(frame.path))


def rule_record(rule, frame):
    """Capture the match before a callback can edit or remove its node."""
    record = rule.describe()
    if not record['when']:
        del record['when']
    record.update(node=frame.kind, index=frame.index, id=attributes(frame.node)[0])
    return record


def trace_rule(engine, rule, frame):
    record = rule_record(rule, frame)
    record['source'] = source_name(frame.path, engine._source.parent)
    return engine.trace.rule(record)


class TransformPass:
    """Visit the precomputed matches once. Output wrappers are not fresh transform inputs."""

    def __init__(self, engine):
        self.engine = engine
        self.scopes = engine.scopes
        self.pending = []
        self.seen = set()
        self.count = 0
        self.total = sum(len(rules) for f in self.scopes.frames.values() if f.rules
                         for rules in f.rules.values())
        self.visit_children = self.total > sum(map(len, self.scopes.root.rules.values()))

    def run(self):
        root = self.scopes.root
        if self.total:
            emit_progress(self.engine._progress, 'work', 'Transforms', current=0, total=self.total)
            self._visit(root)
        self.engine.trace.ast_steps.append('transform')
        for path, record, callbacks, run in self.pending:
            run.stage = 'defer'
            with (self.engine.trace.deferred(record, len(callbacks)),
                  extension_boundary('defer', record['identifier'], path, rule=record)):
                for callback in callbacks:
                    sync_result(callback(), 'Deferred callback')
        if self.pending:
            # A shared postcondition cannot be attributed to one of several matches.
            path, owner = self.pending[0][:2] if len(self.pending) == 1 else (root.path, None)
            try:
                with extension_boundary('defer', owner['identifier'] if owner else None, path, rule=owner):
                    validate_document(root.node)
                    self.engine.check_images(root.node['blocks'])
            except DiagnosticError as error:
                if owner:
                    owner.update(status='failed', error=str(error))
                    owner['deferred'].update(status='failed', error=str(error))
                raise
        self.engine.trace.ast_steps.append('defer')

    def _walk(self, items):
        if isinstance(items, list):
            result = []
            for item in items:
                frame = self.scopes.frames.get(id(item))
                if frame is not None:
                    result.extend(self._visit(frame))
                else:
                    if isinstance(item, (list, dict)):
                        self._walk(item)
                    result.append(item)
            items[:] = result
        elif isinstance(items, dict):
            for child in items.values():
                self._walk(child)

    def _visit(self, frame):
        if frame.index in self.seen:
            raise DiagnosticError('ambiguous_node', 'Transform duplicated a node', path=frame.path)
        self.seen.add(frame.index)
        result = [frame.node]
        slot = 0
        for when in ('enter', 'leave'):
            if when == 'leave':
                # Enter may have kept the original among new siblings. Leave
                # still owns only that occurrence, never the whole output list.
                if len(result) != 1 or result[0] is not frame.node:
                    slots = [i for i, node in enumerate(result) if node is frame.node]
                    if not slots:
                        break
                    if len(slots) > 1:
                        raise DiagnosticError('ambiguous_node', 'Transform duplicated a node', path=frame.path,
                                              field='blocks', hint='Use deepcopy for a second occurrence.')
                    slot, = slots
                if self.visit_children:
                    self._walk(frame.contents)
            replaced = False
            for rule in frame.rules.get(when, ()):
                with (trace_rule(self.engine, rule, frame) as (run, record),
                      extension_boundary('transform', rule.identifier, frame.path, rule=record)):
                    kind = frame.kind
                    ctx = TransformContext(**context_fields(self.engine, rule, frame, run),
                                           section=SectionWriter(rule.identifier))
                    callbacks = ctx._callbacks
                    if replaced:
                        raise DiagnosticError('rule_conflict', 'An earlier rule already replaced this node',
                                              field='key', hint='Move the replacement last or share a key.')
                    try:
                        value = sync_result(rule.callback(ctx))
                    finally:
                        ctx._callbacks = None
                        exports, mark = ctx.section._close()
                    if mark:
                        if frame.section_mark:
                            raise DiagnosticError('section_overlap',
                                                  f'Node already marked by {frame.section_mark.transform!r}',
                                                  field='section')
                        frame.section_mark = mark
                        record['section_mark'] = dict(exclusive=mark.exclusive, page_break=mark.page_break)
                    if exports:
                        record['exports'] = exports
                        frame.add_exports(rule.identifier, exports)
                    if callbacks:
                        self.pending.append((frame.path, record, callbacks, run))
                    if not frame.parent:
                        if value is not None:
                            raise DiagnosticError('invalid_ast', ':root must edit the document in place', field='ast')
                        validate_document(frame.node)
                    else:
                        values = [frame.node] if value is None else value if isinstance(value, list) else [value]
                        validate_replacement(kind, values)
                        if len(values) != 1 or values[0] is not frame.node:
                            replaced = True
                            result[slot:slot + 1] = values
                        self.engine.check_images(values)
                self.count += 1
                emit_progress(self.engine._progress, 'work', 'Transforms', current=self.count, total=self.total)
        return result
