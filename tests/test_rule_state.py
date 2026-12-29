"""State belongs to the occurrence of a Pandoc node in one build."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document

import typeast
from typeast import DiagnosticError, RenderEngine, render_docx, renderer


class RuleStateTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.entry = Path(folder.name) / 'main.md'

    def render(self, text, engine):
        self.entry.write_text(text, encoding='utf8')
        return Document(BytesIO(render_docx(self.entry, engine=engine)))

    def test_rule_diagnostics_are_attached_by_the_engine_before_node_edits(self):
        self.assertFalse(hasattr(typeast, 'RuleOrigin'))
        self.assertNotIn('RuleOrigin', typeast.__all__)
        self.assertFalse(hasattr(typeast.engine, 'RuleOrigin'))
        for register, stage, failure, code in (
            (renderer.transform, 'transform', DiagnosticError('unknown_key', 'Missing key', field='key'), 'unknown_key'),
            (renderer.write, 'write', OSError('Cannot read file'), 'io_error'),
            (renderer.layout, 'layout', ValueError('Bad spacing'), 'layout_failed'),
        ):
            with self.subTest(stage=stage):
                @register('Div.card')
                def apply(ctx):
                    self.assertFalse(hasattr(ctx, 'origin'))
                    ctx.report['private'] = 'hidden'
                    ctx.node['c'][0][0] = 'after'
                    raise failure

                engine = RenderEngine(apply)
                with self.assertRaises(DiagnosticError) as caught:
                    self.render('::: {#before .card private="hidden"}\n\nText\n\n:::', engine)
                error = caught.exception
                self.assertEqual((error.stage, error.extension, error.code), (stage, f'{stage}::apply', code))
                self.assertEqual(error.path, str(self.entry.resolve()))
                self.assertIsInstance(error.origin['index'], int)
                self.assertEqual(error.origin, dict(identifier=f'{stage}::apply',
                                                    stage=stage, name='apply', plugin='python',
                                                    selector='Div.card', node='Div', id='before',
                                                    index=error.origin['index']))
                self.assertNotIn('hidden', repr(error.as_dict()))
                self.assertIn('Div#before', str(error))
                if stage == 'transform':
                    self.assertIs(error, failure)
                    self.assertEqual(error.field, 'key')
                else:
                    self.assertIs(error.__cause__, failure)
                if stage == 'layout':
                    trace = engine.trace.layouts[0]['layout::apply']
                    self.assertEqual(trace['failed_section'], 0)
                else:
                    trace, = (r for r in engine.trace.rules if r['name'] == 'apply')
                    self.assertEqual(trace['index'], error.origin['index'])
                self.assertIn('Div#before', trace['error'])

    def test_deferred_diagnostic_uses_the_registering_occurrence_even_after_removal(self):
        @renderer.transform('Div.item')
        def collect(ctx):
            key = ctx.node['c'][0][0]

            def finish():
                if key == 'b':
                    raise DiagnosticError('missing_key', 'Unknown key', field='key', hint='Check the index.')

            ctx.defer(finish)
            ctx.node['c'][0][0] = 'changed'
            return []

        child = self.entry.with_name('part.md')
        child.write_text('---\nclasses: [item]\n---\nText', encoding='utf8')
        engine = RenderEngine(collect)
        with self.assertRaises(DiagnosticError) as caught:
            self.render('[First](part.md){.compose #a}\n\n[Second](part.md){.compose #b}', engine)
        error = caught.exception
        first, second = (r for r in engine.trace.rules if r['name'] == 'collect')
        self.assertNotEqual(first['index'], second['index'])
        self.assertEqual((error.path, error.stage, error.extension),
                         (str(child.resolve()), 'defer', 'transform::collect'))
        self.assertEqual((error.code, error.field, error.hint), ('missing_key', 'key', 'Check the index.'))
        self.assertEqual(error.origin, dict(identifier='transform::collect',
                                            stage='transform', name='collect', plugin='python',
                                            selector='Div.item', node='Div', index=second['index'], id='b'))
        self.assertEqual(first['deferred']['status'], 'completed')
        self.assertEqual(second['deferred']['status'], 'failed')
        self.assertIn('Div#b', second['deferred']['error'])
        second['id'] = 'edited'
        self.assertEqual(error.origin['id'], 'b')

    def test_defer_keeps_the_innermost_rule_failure_of_a_nested_render(self):
        nested = self.entry.with_name('nested.md')
        nested.write_text('::: {#inside .ref}\n\nText\n\n:::', encoding='utf8')

        @renderer.transform('Div.ref')
        def validate(ctx):
            raise LookupError('Unknown label')

        @renderer.transform(':root')
        def load(ctx):
            ctx.defer(lambda: RenderEngine(validate).render(nested))

        with self.assertRaises(DiagnosticError) as caught:
            self.render('Outer', RenderEngine(load))
        error = caught.exception
        self.assertEqual((error.stage, error.extension, error.path),
                         ('transform', 'transform::validate', str(nested.resolve())))
        self.assertEqual((error.origin['selector'], error.origin['id']), ('Div.ref', 'inside'))
        self.assertIsInstance(error.__cause__, LookupError)

    def test_one_object_across_rules_defer_and_final_scan_with_typed_parameters(self):
        events = []
        locals_seen = []

        @renderer.transform('Div.card')
        def start(ctx):
            self.assertEqual(ctx.local, {})
            ctx.local['steps'] = ['start']
            # State may hold objects unsuitable for JSON or copying.
            ctx.local['opaque'] = object()
            locals_seen.append(ctx.local)
            ctx.section.mark()
            ctx.section.export('label', 'Chapter')

        @renderer.transform('Div.card')
        def prepare(ctx):
            ctx.local['steps'].append('prepare')
            ctx.node['c'][0][1].append('ready')
            return ctx.node

        @renderer.transform('Div.card', when='leave')
        def finish(ctx):
            ctx.local['steps'].append('leave')

            def late():
                ctx.local['steps'].append('defer')
                ctx.node['c'][1].insert(0, {
                    't': 'CodeBlock', 'c': [['', ['typeast-params'], []], 'size: 12']})
            ctx.defer(late)

        @renderer.write('Div.ready')
        def first(ctx):
            self.assertIs(ctx.local, locals_seen[-1])
            self.assertEqual(ctx.meta.param('size'), 12)
            ctx.local['steps'].append('first')

        @renderer.write('Div.ready')
        def second(ctx):
            ctx.local['steps'].append('second')

        @renderer.layout('Div.ready')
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

        @renderer.transform(':root')
        def start(ctx):
            ctx.local['written'] = []
            ctx.local['sections'] = []
            ctx.state['root'] = ctx.local

        @renderer.write('.sheet > Para')
        def write_text(ctx):
            self.assertIs(ctx.state['root'], ctx.root.state)
            ctx.root.state['written'].append(ctx.native.text)
            ctx.closest('.sheet').state['text'] = ctx.native.text

        @renderer.layout(':root')
        def document(ctx):
            self.assertIs(ctx.local, ctx.state['root'])
            self.assertEqual(ctx.local['written'], ['One', 'Two'])
            ctx.local['sections'].append(ctx.section_index)

        @renderer.layout('Div.sheet')
        def page(ctx):
            self.assertNotIn('visited', ctx.local)
            ctx.local['visited'] = True
            events.append((tuple(ctx.root.state['sections']), ctx.local['text']))

        self.render('::: {.sheet .section}\n\nOne\n\n:::\n\n::: {.sheet .section}\n\nTwo\n\n:::',
                    RenderEngine(start, write_text, document, page))
        self.assertEqual(events, [((0,), 'One'), ((0, 1), 'Two')])

    def test_returning_a_wrapper_keeps_the_original_child_and_changes_its_ancestry(self):
        events = []

        @renderer.transform('Para')
        def wrap(ctx):
            ctx.local['label'] = 'inner'
            ctx.section.export('label', 'exported')
            return {'t': 'Div', 'c': [['', ['generated'], []], [ctx.node]]}

        @renderer.transform('Para', when='leave')
        def leave(ctx):
            self.fail('the original was nested in a new wrapper during enter')

        @renderer.transform('Str')
        def inside(ctx):
            self.fail('replacement subtrees must not trigger another Transform pass')

        @renderer.write('.generated > Para')
        def child(ctx):
            parent = ctx.closest('.generated')
            self.assertEqual(parent.state, {})
            parent.state['child'] = ctx.local['label']
            events.append('child')

        @renderer.write('Div.generated')
        def parent(ctx):
            self.assertEqual(ctx.local, {'child': 'inner'})
            ctx.local['seen'] = True
            events.append('parent')

        @renderer.layout('Div.generated')
        def page(ctx):
            self.assertEqual(ctx.local, {'child': 'inner', 'seen': True})
            self.assertEqual(ctx.exports['label'], 'exported')
            events.append('page')

        self.render('Paragraph', RenderEngine(wrap, leave, inside, parent, child, page))
        self.assertEqual(events, ['child', 'parent', 'page'])

    def test_replacement_and_deepcopy_keep_neither_local_state_nor_exports(self):
        events = []

        @renderer.transform('Div#same', when='leave')
        def replace(ctx):
            ctx.local['old'] = True
            ctx.section.export('old', 1)
            ctx.defer(lambda: ctx.state.update(deferred=ctx.local['old']))
            return deepcopy(ctx.node)

        @renderer.transform('Para')
        def original_child(ctx):
            ctx.local['old'] = True

        @renderer.write('Div#same > Para, Div#same')
        def observe(ctx):
            self.assertEqual(ctx.local, {})
            self.assertTrue(ctx.state['deferred'])
            ctx.local['written'] = ctx.node['t']
            events.append(ctx.node['t'])

        @renderer.layout('Div#same')
        def page(ctx):
            self.assertNotIn('old', ctx.exports)
            self.assertEqual(ctx.local, {'written': 'Div'})
            events.append('layout')

        self.render('::: {#same}\n\nText\n\n:::', RenderEngine(replace, original_child, observe, page))
        self.assertEqual(events, ['Para', 'Div', 'layout'])

    def test_defer_moves_original_and_inserts_copy_at_the_original_position(self):
        events = []

        @renderer.transform('.from > Para')
        def mark(ctx):
            ctx.local['saved'] = 'original'
            source = ctx.closest('.from').node
            destination, = ctx.root.select('.to')

            def move():
                destination['c'][1].append(ctx.node)
                source['c'][1][:] = [deepcopy(ctx.node)]
            ctx.defer(move)

        @renderer.write('.from > Para, .to > Para')
        def read(ctx):
            owner = ctx.closest('.from, .to')
            events.append((owner.node['c'][0][1][0], ctx.native.text, ctx.local.get('saved'),
                           ctx.meta.param('side')))

        self.render('::: {.from side="left"}\n\nText\n\n:::\n\n::: {.to side="right"}\n\n:::\n',
                    RenderEngine(mark, read))
        self.assertEqual(events, [('from', 'Text', None, 'left'), ('to', 'Text', 'original', 'right')])

    def test_removed_node_has_no_final_scope_but_its_deferred_work_still_runs(self):
        events = []

        @renderer.transform('Div.hide')
        def drop(ctx):
            ctx.local['saved'] = 7
            ctx.defer(lambda: events.append(ctx.local['saved']))
            return []

        @renderer.write('.hide')
        def unexpected(ctx):
            self.fail('removed nodes must not be written')

        @renderer.write('Para')
        def show(ctx):
            self.assertEqual(ctx.local, {})
            events.append(ctx.native.text)

        self.render('::: hide\n\nSkip\n\n:::\n\nKeep', RenderEngine(drop, unexpected, show))
        self.assertEqual(events, [7, 'Keep'])

    def test_leave_only_replaces_the_original_among_new_siblings(self):
        seen = []

        @renderer.transform('Para')
        def surround(ctx):
            ctx.local['saved'] = True
            before, after = deepcopy(ctx.node), deepcopy(ctx.node)
            before['c'][0]['c'], after['c'][0]['c'] = 'Before', 'After'
            return [before, ctx.node, after]

        @renderer.transform('Para', when='leave')
        def remove_or_replace(ctx):
            self.assertTrue(ctx.local['saved'])
            return [] if remove else deepcopy(ctx.node)

        @renderer.write('Para')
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

        @renderer.transform('Para')
        def repeat(ctx):
            self.assertEqual(ctx.local, {})
            self.assertEqual(ctx.state, {})
            ctx.local['visited'] = ctx.state['visited'] = True
            if mode == 'alias':
                return [ctx.node, ctx.node]
            if mode == 'shallow':
                return [ctx.node, dict(ctx.node)]
            return [ctx.node, deepcopy(ctx.node)]

        @renderer.write('Para')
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
