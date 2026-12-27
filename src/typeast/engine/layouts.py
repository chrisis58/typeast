"""Map logical layout scopes to native Word sections after Pandoc writes the document."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from .bindings import source_name
from .diagnostics import DiagnosticError, extension_boundary
from .execution import Execution
from .metadata import from_meta, to_meta
from .sections import SectionData
from .styles import ResolvedStyles

if TYPE_CHECKING:
    from docx.document import Document
    from docx.section import Section


@dataclass
class LayoutContext(Execution):
    """One invocation. Mutate the existing section; its identity belongs to the writer."""
    document: Document
    section: Section
    is_first: bool
    styles: ResolvedStyles
    path: Path
    section_index: int
    _exports: Mapping = field(repr=False)

    @property
    def exports(self) -> Mapping:
        """Immutable data contributed to this section by its renderers."""
        return self._exports


@dataclass
class Boundary:
    scopes: tuple = ()
    options: dict = field(default_factory=dict)
    data: SectionData = field(default_factory=SectionData)


def mark_flow(parsed, engine):
    """Plan implicit Markdown in layout flows identically for inspection and DOCX."""
    root, tree, plan, containers = parsed
    if not containers or (len(containers) == 1 and None in containers and not any(b.outer for b in plan.values())):
        return parsed

    default = engine.default_renderer

    def wrap(items, inside=False):
        result, pending = [], []

        def flush():
            if pending:
                from .bindings import parameter_block, renderer_params
                if default is None:
                    raise DiagnosticError('missing_renderer', 'Set default_renderer for unbound layout content',
                                          field='renderer', path=root.path)
                values = renderer_params(root.params) if root.renderer == default else {}
                values.pop('typeast', None)
                body = [parameter_block(values), *pending]
                result.append({'t': 'Div', 'c': [['', [], [['renderer', default]]], body]})
                pending.clear()

        for block in items:
            item = containers.get(id(block))
            if item or id(block) in plan:
                flush()
                if item and id(block) not in plan:
                    body = block['c'][1]
                    offset = len(body) - len(item.blocks)
                    body[offset:] = wrap(item.blocks, True)
                result.append(block)
            elif inside:
                pending.append(block)
            else:
                result.append(block)
        flush()
        return result

    tree['blocks'] = wrap(tree['blocks'], inside=root.renderer == default)
    return root, tree, *engine._scan(root, tree)


@dataclass(frozen=True)
class BreakRequest:
    """A missing target requests a page break without starting another section."""
    target: Boundary | None
    new_page: bool


class LayoutPlan:
    """Translate renderer ownership into document-flow markers for the Word writer."""

    def __init__(self, parsed, engine):
        root, _, bindings, containers = parsed
        self.source_dir = root.path.parent
        self.engine = engine
        self.defaults = engine._docx_defaults() if engine._docx_defaults else None
        self.boundaries = {}
        entry = containers.get(None)
        self.initial = Boundary((entry,) if entry else (), data=bindings.root.data or SectionData())

    def _marker(self, target, new_page):
        marker = 'section' + uuid4().hex
        self.boundaries[marker] = BreakRequest(target, new_page)
        xml = f"<w:p><w:r><w:t>{marker}</w:t></w:r></w:p>"
        return {'t': 'RawBlock', 'c': ['openxml', xml]}

    def mark(self, binding, ctx, blocks):
        from .docx_writer import docx_options

        before = binding.page_break in ('before', 'all')
        after = binding.page_break in ('after', 'all')
        target = resume = None
        if binding.node.starts_section:
            local = docx_options(to_meta(binding.params)['c'], str(ctx.path), defaults=self.defaults)
            options = self.defaults.part_options(local, ctx.path) if self.defaults else {}
            target = Boundary(binding.scopes, options, binding.node.data)
            # A container may generate its own prose around the child. Do not
            # leak the child's exports into it or create empty intervening sections.
            resume = Boundary(binding.scopes if not binding.outer else self.initial.scopes)
        elif binding.outer and binding.node.role == 'container' and binding.scopes != self.initial.scopes:
            # A container can emit a prefix or suffix around its owned children.
            # Its own prose carries the layout binding, with no section exports.
            target = Boundary(binding.scopes)
            resume = Boundary(self.initial.scopes)
        if target is not None or before:
            blocks = [self._marker(target, before), *blocks]
        if resume is not None or after:
            blocks = [*blocks, self._marker(resume, after)]
        return blocks


def dispatch_layouts(doc, sections, plan, config):
    """Invoke each binding per physical section, outermost first."""
    styles = ResolvedStyles(from_meta(config['styles']) if 'styles' in config else {})
    previous = Boundary()
    seen = set()
    expected = tuple(s._sectPr for s, _, _ in sections)
    specials = ('first_page_header', 'first_page_footer', 'even_page_header', 'even_page_footer')
    for index, (section, current, created) in enumerate(sections):
        if previous.scopes and not current.scopes:
            section.header.is_linked_to_previous = False
            section.footer.is_linked_to_previous = False
        if plan.defaults:
            plan.defaults.begin_section(index, section, current, previous, created)
        exports = current.data.snapshot()
        for scope in current.scopes:
            name = scope.name
            first = scope not in seen
            seen.add(scope)
            with (extension_boundary('layout', name, scope.path),
                  plan.engine.trace.layout(name, scope_index=scope.index,
                                          source=source_name(scope.path, plan.source_dir),
                                          section_index=index, section_id=current.data.section_id) as run):
                context = LayoutContext(doc, section, first, styles, scope.path, index, exports,
                                        meta=scope.meta, log=run.log, report=run.report)
                try:
                    callback = plan.engine.layouts[name]
                    if plan.defaults:
                        callback = plan.defaults.bind(callback, scope.writes)
                    if callback(context) is not None:
                        raise ValueError('layout must modify the section in place and return None')
                    if tuple(s._sectPr for s in doc.sections) != expected:
                        raise ValueError('layout must preserve the number and order of Word sections')
                except DiagnosticError:
                    raise
                except (ValueError, TypeError, KeyError) as error:
                    raise DiagnosticError('layout_failed', f'layout {name}: {error}', path=scope.path,
                                          field='layout') from error
        if previous.scopes and any(s not in current.scopes for s in previous.scopes):
            for story in (section.header, section.footer):
                if story.is_linked_to_previous:
                    story.is_linked_to_previous = False
            for key in specials:
                story = getattr(section, key)
                if story.is_linked_to_previous and any(
                        not getattr(s, key).is_linked_to_previous for s, _, _ in sections[:index]):
                    story.is_linked_to_previous = False
        if plan.defaults:
            plan.defaults.end_section(section, current, previous)
        previous = current
