"""State belongs to the occurrence of a Pandoc node in one build."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from typeast import DiagnosticError, RenderEngine, layout, render_docx, transform, write


class RuleStateTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.entry = Path(folder.name) / 'main.md'

    def render(self, text, engine):
        self.entry.write_text(text, encoding='utf8')
        return Document(BytesIO(render_docx(self.entry, engine=engine)))

    def test_one_object_across_rules_defer_and_final_scan_with_typed_parameters(self):
        events = []
        locals_seen = []

        @transform('Div.card')
        def start(ctx):
            self.assertEqual(ctx.local, {})
            ctx.local['steps'] = ['start']
            # State may hold objects unsuitable for JSON or copying.
            ctx.local['opaque'] = object()
            locals_seen.append(ctx.local)
            ctx.section.export('label', 'Chapter')

        @transform('Div.card')
        def prepare(ctx):
            ctx.local['steps'].append('prepare')
            ctx.node['c'][0][1].append('ready')
            return ctx.node

        @transform('Div.card', when='leave')
        def finish(ctx):
            ctx.local['steps'].append('leave')

            def late():
                ctx.local['steps'].append('defer')
                ctx.node['c'][1].insert(0, {
                    't': 'CodeBlock', 'c': [['', ['typeast-params'], []], 'size: 12']})
            ctx.defer(late)

        @write('Div.ready')
        def first(ctx):
            self.assertIs(ctx.local, locals_seen[-1])
            self.assertEqual(ctx.meta.param('size'), 12)
            ctx.local['steps'].append('first')

        @write('Div.ready')
        def second(ctx):
            ctx.local['steps'].append('second')

        @layout('Div.ready', section=True)
        def apply(ctx):
            self.assertIs(ctx.local, locals_seen[-1])
            self.assertEqual(ctx.exports['label'], 'Chapter')
            events.append(tuple(ctx.local['steps']))

        engine = RenderEngine(start, prepare, finish, first, second, apply)
        for _ in range(2):
            self.render('::: card\n\nText\n\n:::', engine)
        self.assertIsNot(*locals_seen)
        self.assertEqual(events, [('start', 'prepare', 'leave', 'defer', 'first', 'second')] * 2)

    def test_outer_layout_keeps_one_state_across_sections_while_children_are_independent(self):
        events = []

        @transform(':root')
        def start(ctx):
            ctx.local['written'] = []
            ctx.local['sections'] = []
            ctx.state['root'] = ctx.local

        @write('.sheet > Para')
        def write_text(ctx):
            self.assertIs(ctx.state['root'], ctx.root.state)
            ctx.root.state['written'].append(ctx.native.text)
            ctx.closest('.sheet').state['text'] = ctx.native.text

        @layout(':root')
        def document(ctx):
            self.assertIs(ctx.local, ctx.state['root'])
            self.assertEqual(ctx.local['written'], ['One', 'Two'])
            ctx.local['sections'].append(ctx.section_index)

        @layout('Div.sheet', section=True)
        def page(ctx):
            self.assertNotIn('visited', ctx.local)
            ctx.local['visited'] = True
            events.append((tuple(ctx.root.state['sections']), ctx.local['text']))

        self.render('::: sheet\n\nOne\n\n:::\n\n::: sheet\n\nTwo\n\n:::',
                    RenderEngine(start, write_text, document, page))
        self.assertEqual(events, [((0,), 'One'), ((0, 1), 'Two')])

    def test_returning_a_wrapper_keeps_the_original_child_and_changes_its_ancestry(self):
        events = []

        @transform('Para')
        def wrap(ctx):
            ctx.local['label'] = 'inner'
            ctx.section.export('label', 'exported')
            return {'t': 'Div', 'c': [['', ['generated'], []], [ctx.node]]}

        @transform('Para', when='leave')
        def leave(ctx):
            self.fail('the original was nested in a new wrapper during enter')

        @transform('Str')
        def inside(ctx):
            self.fail('replacement subtrees must not trigger another Transform pass')

        @write('.generated > Para')
        def child(ctx):
            parent = ctx.closest('.generated')
            self.assertEqual(parent.state, {})
            parent.state['child'] = ctx.local['label']
            events.append('child')

        @write('Div.generated')
        def parent(ctx):
            self.assertEqual(ctx.local, {'child': 'inner'})
            ctx.local['seen'] = True
            events.append('parent')

        @layout('Div.generated', section=True)
        def page(ctx):
            self.assertEqual(ctx.local, {'child': 'inner', 'seen': True})
            self.assertEqual(ctx.exports['label'], 'exported')
            events.append('page')

        self.render('Paragraph', RenderEngine(wrap, leave, inside, parent, child, page))
        self.assertEqual(events, ['child', 'parent', 'page'])

    def test_replacement_and_deepcopy_keep_neither_local_state_nor_exports(self):
        events = []

        @transform('Div#same', when='leave')
        def replace(ctx):
            ctx.local['old'] = True
            ctx.section.export('old', 1)
            ctx.defer(lambda: ctx.state.update(deferred=ctx.local['old']))
            return deepcopy(ctx.node)

        @transform('Para')
        def original_child(ctx):
            ctx.local['old'] = True

        @write('Div#same > Para, Div#same')
        def observe(ctx):
            self.assertEqual(ctx.local, {})
            self.assertTrue(ctx.state['deferred'])
            ctx.local['written'] = ctx.node['t']
            events.append(ctx.node['t'])

        @layout('Div#same', section=True)
        def page(ctx):
            self.assertNotIn('old', ctx.exports)
            self.assertEqual(ctx.local, {'written': 'Div'})
            events.append('layout')

        self.render('::: {#same}\n\nText\n\n:::', RenderEngine(replace, original_child, observe, page))
        self.assertEqual(events, ['Para', 'Div', 'layout'])

    def test_defer_moves_original_and_inserts_copy_at_the_original_position(self):
        events = []

        @transform('.from > Para')
        def mark(ctx):
            ctx.local['saved'] = 'original'
            source = ctx.closest('.from').node
            destination, = ctx.root.select('.to')

            def move():
                destination['c'][1].append(ctx.node)
                source['c'][1][:] = [deepcopy(ctx.node)]
            ctx.defer(move)

        @write('.from > Para, .to > Para')
        def read(ctx):
            owner = ctx.closest('.from, .to')
            events.append((owner.node['c'][0][1][0], ctx.native.text, ctx.local.get('saved'),
                           ctx.meta.param('side')))

        self.render('::: {.from side="left"}\n\nText\n\n:::\n\n::: {.to side="right"}\n\n:::\n',
                    RenderEngine(mark, read))
        self.assertEqual(events, [('from', 'Text', None, 'left'), ('to', 'Text', 'original', 'right')])

    def test_removed_node_has_no_final_scope_but_its_deferred_work_still_runs(self):
        events = []

        @transform('Div.hide')
        def drop(ctx):
            ctx.local['saved'] = 7
            ctx.defer(lambda: events.append(ctx.local['saved']))
            return []

        @write('.hide')
        def unexpected(ctx):
            self.fail('removed nodes must not be written')

        @write('Para')
        def show(ctx):
            self.assertEqual(ctx.local, {})
            events.append(ctx.native.text)

        self.render('::: hide\n\nSkip\n\n:::\n\nKeep', RenderEngine(drop, unexpected, show))
        self.assertEqual(events, [7, 'Keep'])

    def test_leave_only_replaces_the_original_among_new_siblings(self):
        seen = []

        @transform('Para')
        def surround(ctx):
            ctx.local['saved'] = True
            before, after = deepcopy(ctx.node), deepcopy(ctx.node)
            before['c'][0]['c'], after['c'][0]['c'] = 'Before', 'After'
            return [before, ctx.node, after]

        @transform('Para', when='leave')
        def remove_or_replace(ctx):
            self.assertTrue(ctx.local['saved'])
            return [] if remove else deepcopy(ctx.node)

        @write('Para')
        def read(ctx):
            self.assertEqual(ctx.local, {})
            seen.append(ctx.native.text)

        engine = RenderEngine(surround, remove_or_replace, read)
        for remove in (True, False):
            seen.clear()
            self.render('Original', engine)
            self.assertEqual(seen, ['Before', 'After'] if remove else ['Before', 'Original', 'After'])

    def test_duplicating_the_same_node_or_a_shallow_copy_fails_and_resets_on_next_build(self):
        mode = 'alias'

        @transform('Para')
        def repeat(ctx):
            self.assertEqual(ctx.local, {})
            self.assertEqual(ctx.state, {})
            ctx.local['visited'] = ctx.state['visited'] = True
            if mode == 'alias':
                return [ctx.node, ctx.node]
            if mode == 'shallow':
                return [ctx.node, dict(ctx.node)]
            return [ctx.node, deepcopy(ctx.node)]

        @write('Para')
        def stamp(ctx):
            ctx.native.add_run(' original' if ctx.local else ' copy')

        engine = RenderEngine(repeat, stamp)
        for mode in ('alias', 'shallow'):
            with self.subTest(mode=mode), self.assertRaises(DiagnosticError) as error:
                self.render('Text', engine)
            self.assertEqual(error.exception.code, 'ambiguous_node')
        mode = 'deep'
        result = self.render('Text', engine)
        self.assertEqual([p.text for p in result.paragraphs], ['Text original', 'Text copy'])
