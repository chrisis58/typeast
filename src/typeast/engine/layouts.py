"""Resolve layout rules against final semantic scopes, then dispatch per physical section."""
from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from uuid import uuid4

from .sources import SourceDiv, source_name
from .diagnostics import DiagnosticError, extension_boundary
from .rules import RuleContext, context_fields
from .sections import SectionData
from .metadata import metadata_mapping


@dataclass(kw_only=True)
class LayoutContext(RuleContext):
    document: object
    section: object
    is_first: bool
    section_index: int
    _exports: object
    docx: dict
    section_options: dict
    previous_options: dict
    targets: tuple
    written: tuple
    created: bool
    continuation: bool

    @property
    def exports(self):
        return self._exports


@dataclass(eq=False)
class LayoutScope:
    rule: object
    frame: object
    index: int
    writes: tuple

    @property
    def name(self):
        return self.rule.declaration.name


@dataclass(eq=False)
class Boundary:
    scopes: tuple = ()
    options: dict = field(default_factory=dict)
    data: SectionData = field(default_factory=SectionData)
    parent: Boundary | None = None
    page_break: str = 'none'


@dataclass(frozen=True)
class BreakRequest:
    target: Boundary
    new_page: bool


def _validate(scope, params, style_keys):
    d = scope.rule.declaration
    try:
        if d.validate:
            d.validate(deepcopy(params))
        if d.style_keys:
            style_keys.update(d.style_keys(deepcopy(params)))
        scope.writes = d.targets(deepcopy(params))
    except DiagnosticError:
        raise
    except (KeyError, TypeError, ValueError) as error:
        raise DiagnosticError('invalid_layout_params', str(error), field='layout') from error


class LayoutPlan:
    """A matching Div delimits an area. Its enclosing rules run in every enclosed section."""

    def __init__(self, engine, scopes):
        self.source_dir = engine._source.parent
        self.engine = engine
        self.docx = scopes.root.fields.values.get('docx', {})
        self.initial = Boundary(data=SectionData(0))
        self.regions = {id(scopes.root.node): self.initial}
        self.scopes = []
        self.boundaries = {}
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

    def add(self, frame):
        rules = frame.rules.get('layout', ())
        options = {}
        if isinstance(frame.node, SourceDiv):
            # Only settings claimed by a layout can create a source-local section.
            options = {k: v for k, v in frame.fields.values.get('docx', {}).items() if k in self.docx_keys}
        if not rules and not options:
            return
        if frame.parent is not None:
            if frame.kind != 'Div' or any(p.kind != 'Div' for p in _ancestors(frame) if p.parent):
                raise DiagnosticError('invalid_section_boundary', 'Layouts require a document-level Div or :root',
                                      path=frame.path, field='selector', stage='layout',
                                      extension=rules[0].declaration.name if rules else None)
            outer = self.owner(frame.parent)
            region = Boundary(outer.scopes, options, SectionData(len(self.regions)), outer)
            self.regions[id(frame.node)] = region
        else:
            region = self.initial
        for rule in rules:
            d = rule.declaration
            with extension_boundary('layout', d.name, frame.path):
                self.docx_keys.update(d.docx_keys)
                if d.docx_keys and self.options.isdisjoint(d.docx_keys):
                    continue
                params = frame.fields.metadata('layout', d.name)._layout_options()
                if d.docx_keys:
                    params['docx'] = {k: v for k, v in self.docx.items() if k in d.docx_keys}
                scope = LayoutScope(rule, frame, len(self.scopes), ())
                _validate(scope, params, self.engine._style_keys)
                for ancestor in region.scopes:
                    for first in ancestor.writes:
                        for second in scope.writes:
                            if first == second or first.startswith(second + '.') or second.startswith(first + '.'):
                                raise DiagnosticError('layout_conflict',
                                    f'Layouts {ancestor.name!r} and {d.name!r} both write {first!r} / {second!r}',
                                    field='writes')
                self.scopes.append(scope)
                region.scopes += (scope,)
                request = d.page_break or ('all' if d.section else 'none')
                if request != 'none':
                    region.page_break = request if region.page_break in ('none', request) else 'all'

    def describe(self):
        return [dict(layout=s.name, path=str(s.frame.path), selector=s.rule.declaration.selector,
                     scope_index=s.index, writes=list(s.writes), section=s.rule.declaration.section)
                for s in self.scopes]

    def collect_exports(self, scopes):
        for frame in scopes.frames.values():
            if frame.exports:
                region = self.owner(frame)
                for name, path, values in frame.exports:
                    region.data.include(f'{name!r} ({path}, node {frame.index})', path, values)

    def _marker(self, target, new_page):
        token = 'section' + uuid4().hex
        self.boundaries[token] = BreakRequest(target, new_page)
        xml = f"<w:p><w:r><w:t>{token}</w:t></w:r></w:p>"
        return {'t': 'RawBlock', 'c': ['openxml', xml]}

    def wrap(self, node, blocks):
        region = self.regions.get(id(node))
        if not region or not region.parent:
            return blocks
        return [self._marker(region, region.page_break in ('before', 'all')), *blocks,
                self._marker(region.parent, region.page_break in ('after', 'all'))]


def _ancestors(frame):
    while frame.parent:
        frame = frame.parent
        yield frame


def dispatch_layouts(doc, sections, plan):
    """Invoke each enclosing scope once per section, from the outside in."""
    previous, seen = Boundary(), set()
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
            with (extension_boundary('layout', scope.name, frame.path),
                  plan.engine.trace.layout(scope.name, scope_index=scope.index,
                                           source=source_name(frame.path, plan.source_dir),
                                           section_index=index, section_id=current.data.section_id) as run):
                context = LayoutContext(
                    **context_fields(plan.engine, rule, frame, run), document=doc, section=section,
                    is_first=scope not in seen, section_index=index, _exports=exports, docx=plan.docx,
                    section_options=current.options, previous_options=previous.options, targets=targets,
                    written=written, created=created, continuation=current is previous)
                seen.add(scope)
                try:
                    if rule.callback(context) is not None:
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
