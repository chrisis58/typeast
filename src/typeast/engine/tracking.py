"""Associate selected Pandoc blocks with their Word ranges for a single DOCX conversion."""
from collections import defaultdict
from uuid import uuid4

from .diagnostics import DiagnosticError, extension_boundary
from .execution import sync_result
from .rules import WriteContext, context_fields, trace_rule


_SINGLE = frozenset(('Para', 'Plain', 'Header', 'Table'))
_RANGES = frozenset(('Div', 'Figure', 'BlockQuote', 'BulletList', 'OrderedList',
                     'DefinitionList', 'LineBlock', 'CodeBlock', 'HorizontalRule'))


def validate_target(frame):
    if frame.kind not in _SINGLE and frame.kind not in _RANGES:
        hint = 'Select the containing block or use a Transform rule for inline or raw content.'
    elif frame.closest('Note'):
        hint = 'Use Transform for note content. Write ranges belong to the main document.'
    elif frame.parent.closest('Figure'):
        hint = 'Select the enclosing Figure and read its picture and caption through ctx.elements.'
    else:
        return
    raise DiagnosticError('unsupported_write_target', f'Cannot map {frame.kind} here.',
                          path=frame.path, field='selector', stage='write', hint=hint,
                          extension=frame.rules['write'][0].identifier)


class Tracking:
    """Inject on the way to Pandoc only. The AST exposed to callbacks stays clean."""

    def __init__(self, engine):
        self.engine = engine
        self.plan = engine.layout_plan
        self.selected = {key: frame for key, frame in engine.scopes.frames.items() if 'write' in frame.rules}
        self.markers = {}
        self.boundaries = {}
        self.prefix = 'ta' + uuid4().hex[:20]
        self.offset = 1000000000 + uuid4().int % 900000000

    def encode(self, tree):
        if not self.selected and len(self.plan.regions) == 1:
            return tree
        return {**tree, 'blocks': self._encode(tree['blocks'])}

    def _encode(self, value):
        if isinstance(value, dict):
            return {key: self._encode(item) for key, item in value.items()}
        if not isinstance(value, list):
            return value
        result = []
        for node in value:
            output = self._encode(node)
            frame = self.selected.get(id(node))
            if frame is not None:
                number = str(self.offset + len(self.markers))
                self.markers[number] = frame
                start = f'<w:bookmarkStart w:id="{number}" w:name="{self.prefix}{number}"/>'
                end = f'<w:bookmarkEnd w:id="{number}"/>'
                blocks = [{'t': 'RawBlock', 'c': ['openxml', start]}, output,
                          {'t': 'RawBlock', 'c': ['openxml', end]}]
            else:
                blocks = [output]
            region = self.plan.regions.get(id(node))
            if region is not None:
                result.append(self._edge(region))
                result.extend(blocks)
                result.append(self._edge(region.parent))
            else:
                result.extend(blocks)
        return result

    def _edge(self, target):
        # Layout-only edges track coverage. They never request physical sections.
        token = 'section' + uuid4().hex
        self.boundaries[token] = target
        xml = f"<w:p><w:r><w:t>{token}</w:t></w:r></w:p>"
        return {'t': 'RawBlock', 'c': ['openxml', xml]}

    def apply(self, doc):
        if not self.selected:
            return
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        def invalid(frame, text):
            raise DiagnosticError('docx_mapping_invalid', f'{text} for {frame.kind} at node {frame.index}',
                                  field='selector', stage='write', extension=frame.rules['write'][0].identifier,
                                  path=frame.path)

        starts, ends, pending = {}, {}, []
        for marker in doc._element.body.iter(qn('w:bookmarkStart'), qn('w:bookmarkEnd')):
            number = marker.get(qn('w:id'))
            if number not in self.markers:
                continue
            frame = self.markers[number]
            if marker.tag == qn('w:bookmarkStart'):
                if number in starts or marker.get(qn('w:name')) != self.prefix + number:
                    invalid(frame, 'Duplicate or conflicting bookmark')
                starts[number] = marker
                pending.append(number)
            else:
                if not pending or pending.pop() != number:
                    invalid(frame, 'Unbalanced bookmarks')
                ends[number] = marker
        if len(ends) != len(self.selected):
            mapped = {self.markers[n] for n in ends}
            missing = next(frame for frame in self.selected.values() if frame not in mapped)
            invalid(missing, 'Pandoc lost a bookmark')
        # Cache the sibling indices once per parent. End order puts child ranges first.
        groups = defaultdict(list)
        for number, end in ends.items():
            parent = end.getparent()
            if starts[number].getparent() is not parent:
                invalid(self.markers[number], 'Bookmarks crossed document containers')
            groups[parent].append(number)
        ranges = {}
        for parent, numbers in groups.items():
            items = list(parent)
            positions = {element: i for i, element in enumerate(items)}
            for number in numbers:
                start, end = starts[number], ends[number]
                objects = []
                for element in items[positions[start] + 1:positions[end]]:
                    if element.tag == qn('w:p'):
                        if self.boundaries and ''.join(element.xpath('./w:r/w:t/text()')) in self.boundaries:
                            continue
                        objects.append(Paragraph(element, doc._body))
                    elif element.tag == qn('w:tbl'):
                        objects.append(Table(element, doc._body))
                ranges[number] = tuple(objects)
                parent.remove(start)
                parent.remove(end)
        for number in ends:
            frame = self.markers[number]
            for rule in frame.rules['write']:
                with (trace_rule(self.engine, rule, frame) as (run, record),
                      extension_boundary('write', rule.identifier, frame.path, rule=record)):
                    ctx = WriteContext(**context_fields(self.engine, rule, frame, run), elements=ranges[number])
                    if frame.kind in _SINGLE:
                        _ = ctx.native
                    if sync_result(rule.callback(ctx)) is not None:
                        raise DiagnosticError('invalid_write_result', 'write must edit native objects and return None',
                                              field='write')
