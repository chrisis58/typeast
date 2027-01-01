"""Resolve layout rules against final semantic scopes, then dispatch per physical section."""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from itertools import count
from typing import TYPE_CHECKING, Any

from .diagnostics import DiagnosticError, extension_boundary
from .execution import sync_result
from .rules import RuleContext, context_fields, rule_record
from .metadata import metadata_mapping
from .sections import SectionData
from .sources import SourceDiv, source_name

if TYPE_CHECKING:
    from docx.document import Document as _Document
    from docx.section import Section as _Section
else:
    _Document = _Section = Any


@dataclass(kw_only=True)
class LayoutContext(RuleContext):
    document: _Document
    section: _Section
    is_first: bool
    section_index: int
    _exports: Mapping[str, Any]
    docx: dict
    section_options: dict
    previous_options: dict
    targets: tuple[str, ...]
    written: tuple[str, ...]
    created: bool
    continuation: bool

    @property
    def exports(self) -> Mapping[str, Any]:
        return self._exports


@dataclass(eq=False)
class LayoutScope:
    rule: object
    frame: object
    index: int
    writes: tuple


@dataclass(eq=False)
class Region:
    """A layout range. Only an explicit Transform mark gives it new section data."""
    frame: object = None
    parent: Region | None = None
    scopes: tuple = ()
    options: dict = field(default_factory=dict)
    data: SectionData = field(default_factory=SectionData)

    def marked_regions(self):
        region = self
        while region is not None:
            if region.frame.section_mark:
                yield region
            region = region.parent


def _validate(scope, params, style_keys):
    d = scope.rule.declaration
    try:
        if d.validate:
            sync_result(d.validate(deepcopy(params)), 'Layout validator')
        if d.style_keys:
            style_keys.update(d.style_keys(deepcopy(params)))
        scope.writes = d.targets(deepcopy(params))
    except DiagnosticError:
        raise
    except (KeyError, TypeError, ValueError) as error:
        raise DiagnosticError('invalid_layout_params', str(error), field='layout') from error


class LayoutPlan:
    """Bind layouts to explicit logical sections without creating any breaks."""

    def __init__(self, engine, scopes):
        self.source_dir = engine._source.parent
        self.engine = engine
        self.docx = scopes.root.fields.values.get('docx', {})
        self.initial = Region(scopes.root, data=SectionData(0))
        self.regions = {id(scopes.root.node): self.initial}
        self.scopes = []
        self.sections = []
        self._section_ids = count(1)
        self.docx_keys = set()
        self.options = set(self.docx)
        for source in scopes.sources:
            self.options.update(metadata_mapping(source.params.get('docx', {}), f'{source.source_path}: docx'))

    def owner(self, frame):
        while frame is not None:
            region = self.regions.get(id(frame.node))
            if region is not None:
                return region
            frame = frame.parent
        return self.initial

    def add(self, frame, report):
        mark = frame.section_mark
        rules = frame.rules.get('layout', ())
        if rules:
            for rule in rules:
                self.docx_keys.update(rule.declaration.docx_keys)
            rules = [r for r in rules if not r.declaration.docx_keys or
                     not self.options.isdisjoint(r.declaration.docx_keys)]
        options = {}
        if isinstance(frame.node, SourceDiv):
            options = {k: v for k, v in frame.fields.values.get('docx', {}).items() if k in self.docx_keys}
        if not (mark or rules or options):
            return
        try:
            region = self._region(frame, mark, rules, options)
        except DiagnosticError as error:
            report(frame, error)
            return
        for rule in rules:
            try:
                scope = self._scope(frame, rule)
            except DiagnosticError as error:
                report(frame, error)
                continue
            for ancestor in region.scopes:
                overlap = next(((a, b) for a in ancestor.writes for b in scope.writes
                                if a == b or a.startswith(b + '.') or b.startswith(a + '.')), None)
                if overlap:
                    first, second = overlap
                    error = DiagnosticError('layout_conflict',
                                            f'Layouts {ancestor.rule.identifier!r} and {rule.identifier!r} '
                                            f'both write {first!r} / {second!r}',
                                            field='writes', stage='layout', extension=rule.identifier)
                    report(frame, error, conflict=True)
            self.scopes.append(scope)
            region.scopes += (scope,)

    def _region(self, frame, mark, rules, options):
        region = self.initial
        if frame.parent is not None:
            if frame.kind != 'Div' or any(p.kind != 'Div' for p in _ancestors(frame) if p.parent):
                layout_id = rules[0].identifier if rules else None
                raise DiagnosticError('invalid_section_boundary', 'Sections and layouts require a document-level Div or :root',
                                      path=frame.path, field='section' if mark else 'selector',
                                      stage='transform' if mark else 'layout',
                                      extension=mark.transform if mark else layout_id)
            outer = self.owner(frame.parent)
            region = Region(frame, outer, outer.scopes, options or outer.options, outer.data)
            if mark:
                for ancestor in outer.marked_regions():
                    other = ancestor.frame.section_mark
                    if other.exclusive or mark.exclusive:
                        raise DiagnosticError('section_overlap',
                                              f'Section from {mark.transform!r} overlaps {other.transform!r} '
                                              f'at node {ancestor.frame.index}', path=frame.path, field='section',
                                              stage='transform', extension=mark.transform,
                                              hint='Remove a nested mark or make both sections non-exclusive.')
                region.data = SectionData(next(self._section_ids))
            self.regions[id(frame.node)] = region
        if mark:
            self.sections.append(dict(section_id=region.data.section_id, transform=mark.transform,
                                      index=frame.index, path=str(frame.path), exclusive=mark.exclusive,
                                      page_break=mark.page_break))
        return region

    def _scope(self, frame, rule):
        d = rule.declaration
        with extension_boundary('layout', rule.identifier, frame.path):
            params = frame.fields.metadata('layout', d.name)._layout_options()
            if d.docx_keys:
                params['docx'] = {k: v for k, v in self.docx.items() if k in d.docx_keys}
            scope = LayoutScope(rule, frame, len(self.scopes), ())
            _validate(scope, params, self.engine._style_keys)
            return scope

    def describe(self):
        return [dict(layout=s.rule.identifier, path=str(s.frame.path), selector=s.rule.declaration.selector,
                     scope_index=s.index, writes=list(s.writes))
                for s in self.scopes]

    def collect_exports(self, scopes):
        for frame in scopes.frames.values():
            if frame.exports:
                region = self.owner(frame)
                for name, path, values in frame.exports:
                    region.data.include(f'{name!r} ({path}, node {frame.index})', path, values)

    def requires_break(self, previous, current):
        """Only a change of logical section can split adjacent content."""
        if previous is current:
            return False
        if previous.data is not current.data:
            return True
        # When leaving a range, diagnose the inner Div rather than its parent.
        cursor = previous.parent
        while cursor is not None and cursor is not current:
            cursor = cursor.parent
        frame = previous.frame if cursor is current else current.frame
        rules = frame.rules.get('layout', ())
        error = DiagnosticError('partial_section', 'A layout must cover complete sections',
                                stage='layout', extension=rules[0].identifier if rules else None,
                                path=frame.path, field='selector' if rules else 'docx',
                                hint='Mark the range with ctx.section.mark() in a Transform or select whole sections.')
        error.match = dict(ast_stage='final', **self.engine._index.explain(frame, ('write', 'layout')))
        raise error

    def validate_ranges(self, blocks):
        """Check visible AST neighbours. The Writer checks again against actual Word content."""
        if not any(r.parent and r.data is r.parent.data for r in self.regions.values()):
            return

        def content(items, region):
            for block in items:
                if block['t'] == 'Div':
                    yield from content(block['c'][1], self.regions.get(id(block), region))
                elif block['t'] == 'RawBlock':
                    # Raw content may introduce a native Word section or disappear.
                    yield None
                elif block['t'] != 'Null':
                    yield region

        previous = None
        for current in content(blocks, self.initial):
            if previous is not None and current is not None:
                try:
                    self.requires_break(previous, current)
                except DiagnosticError as error:
                    self.engine._diagnose(error)
            previous = current


def _ancestors(frame):
    while frame.parent:
        frame = frame.parent
        yield frame


def dispatch_layouts(doc, sections, plan):
    """Invoke each enclosing scope once per section, from the outside in."""
    previous, seen = Region(), set()
    expected = tuple(s._sectPr for s, _, _ in sections)
    specials = ('first_page_header', 'first_page_footer', 'even_page_header', 'even_page_footer')
    for index, (section, current, created) in enumerate(sections):
        exited = [s for s in previous.scopes if s not in current.scopes]
        for story, target in (('header', section.header), ('footer', section.footer)):
            if any(any(k.split('.')[0] == story for k in s.writes) for s in exited):
                if target.is_linked_to_previous:
                    target.is_linked_to_previous = False
        exports = current.data.snapshot()
        written = ()
        targets = tuple(t for scope in current.scopes for t in scope.writes)
        for scope in current.scopes:
            rule, frame = scope.rule, scope.frame
            record = rule_record(rule, frame)
            with (plan.engine.trace.layout(record, scope_index=scope.index,
                                           source=source_name(frame.path, plan.source_dir),
                                           section_index=index, section_id=current.data.section_id) as run,
                  extension_boundary('layout', rule.identifier, frame.path, rule=record)):
                context = LayoutContext(
                    **context_fields(plan.engine, rule, frame, run), document=doc, section=section,
                    is_first=scope not in seen, section_index=index, _exports=exports, docx=plan.docx,
                    section_options=current.options, previous_options=previous.options, targets=targets,
                    written=written, created=created, continuation=current.data is previous.data)
                seen.add(scope)
                try:
                    if sync_result(rule.callback(context)) is not None:
                        raise ValueError('layout must modify the section in place and return None')
                    if tuple(s._sectPr for s in doc.sections) != expected:
                        raise ValueError('layout must preserve the number and order of Word sections')
                except DiagnosticError:
                    raise
                except (ValueError, TypeError, KeyError) as error:
                    raise DiagnosticError('layout_failed', str(error), field='layout') from error
                written += scope.writes
        if exited:
            for key in specials:
                story = getattr(section, key)
                if story.is_linked_to_previous and any(
                        not getattr(s, key).is_linked_to_previous for s, _, _ in sections[:index]):
                    story.is_linked_to_previous = False
        previous = current
