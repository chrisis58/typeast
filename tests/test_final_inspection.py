"""Preview and final inspection share the build path without entering the DOCX writer."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import CliOption, DiagnosticError, hook, input_provider, renderer
from typeast.workspace import parse, inspect_pipeline, render_bytes
from typeast.workspace.cli import main


class FinalInspectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / 'pyproject.toml'
        self.project.write_text('[tool.typeast]\nplugins = [{factory = "example::Plugin"}]\n', encoding='utf8')
        self.entry = self.root / 'main.md'
        self.entry.write_text('::: {#item .original}\n\nExample\n\n:::\n', encoding='utf8')
        self.rules = []
        plugin = SimpleNamespace(install=lambda engine: engine.register(*self.rules))
        registry = patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin)
        registry.start()
        self.addCleanup(registry.stop)
        # A full os.environ restore can drop empty Git settings on Windows.
        if 'COLUMNS' in os.environ:
            self.addCleanup(os.environ.__setitem__, 'COLUMNS', os.environ['COLUMNS'])
        else:
            self.addCleanup(os.environ.pop, 'COLUMNS', None)
        os.environ['COLUMNS'] = '160'

    def cli(self, *args, error=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            argv = ['inspect', 'pipeline', str(self.entry), *args]
            if error:
                with self.assertRaises(SystemExit) as raised:
                    main(argv)
                self.assertEqual(raised.exception.code, 1)
            else:
                main(argv)
        self.assertNotIn('Traceback', err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_final_inspection_runs_the_ast_callbacks_once_and_only_plans_the_docx_steps(self):
        calls = []

        @hook.post_parse('initial')
        def initial(ctx):
            calls.append('post-parse')

        @hook.pre_render('prepare')
        def prepare(ctx):
            calls.append('pre-render')
            ctx.select('Div.original')[0]['c'][0][1].append('prepared')

        @renderer.transform('Div.prepared', name='decorate', cli={'--tone': CliOption('tone')})
        def decorate(ctx):
            calls.append(('transform', ctx.meta.param('tone')))
            ctx.local['secret'] = object()
            ctx.report['detail'] = 'private-report'
            ctx.section.mark(page_break='all')
            ctx.section.export('key', 'private-export')
            ctx.node['c'][0][1].clear()

            def done():
                calls.append('defer')
                ctx.node['c'][0][1].extend(['ready', 'keep-together'])
            ctx.defer(done)

        @renderer.transform('.ready')
        def not_revisited(ctx):
            self.fail('a generated match must not be reported as an executed transform')

        @renderer.write('Div.ready', name='mark', key='pagination.keep-together')
        def mark(ctx):
            self.fail('unexpected write')

        @renderer.layout('.ready', name='chapter', writes=('footer',))
        def chapter(ctx):
            self.fail('unexpected layout')

        @hook.post_render('finish')
        def finish(ctx):
            self.fail('unexpected post-render')

        @hook.pre_publish('publish-step', requires_word=True)
        def publish_step(ctx):
            self.fail('unexpected pre-publish')

        self.rules.extend([initial, prepare, decorate, not_revisited, mark, chapter, finish, publish_step])
        self.entry.write_text('---\nprofiles:\n  proof:\n    build:\n      post-parse: [initial]\n'
                              '      pre-render: [prepare]\n      post-render: [finish]\n'
                              '      pre-publish: [publish-step]\n---\n'
                              '::: {#item .original title="private-value"}\n\nprivate-text\n\n:::\n', encoding='utf8')
        args = ('--profile', 'proof', '--explain', '#item', '--json')
        preview = json.loads(self.cli(*args)[0])
        self.assertEqual(calls, ['post-parse'])
        self.assertEqual(preview['ast_stage'], 'post-parse')
        self.assertNotIn('transforms', preview)
        self.assertNotIn('explain_post_parse', preview)
        self.assertEqual(preview['explain'][0]['classes'], ['original'])
        self.assertFalse(preview['explain'][0]['candidates'])
        calls.clear()
        with patch('typeast.engine.docx_writer._render_docx_from_ast', side_effect=AssertionError('unexpected DOCX')):
            stdout, _ = self.cli(*args, '--final', '--tone=soft')
        result = json.loads(stdout)
        self.assertTrue(result['ok'])
        self.assertEqual(calls, ['post-parse', 'pre-render', ('transform', 'soft'), 'defer'])
        self.assertNotIn('private-', stdout)
        self.assertNotIn('secret', stdout)
        self.assertFalse(Path(result['output']).exists())
        self.assertFalse((self.root / 'output').exists())
        self.assertEqual(result['ast_stage'], 'final')
        self.assertTrue(result['requires_word'])
        self.assertEqual(result['profile'], 'proof')
        self.assertEqual(result['queues']['pre-publish'], ['publish-step'])
        self.assertEqual([r['name'] for r in result['rules'] if r['stage'] == 'write'], ['mark'])
        self.assertTrue(all(r['stage'] in ('write', 'layout') for r in result['rules']))
        self.assertIn('layout::chapter', [item['layout'] for item in result['layouts']])
        mark, = result['sections']
        self.assertEqual((mark['transform'], mark['page_break'], mark['exclusive']),
                         ('transform::decorate', 'all', False))
        self.assertNotIn('section', result['layouts'][0])
        transform_run, = [r for r in result['transforms'] if r['plugin'] == 'example::Plugin']
        self.assertEqual(transform_run['identifier'], 'transform::decorate')
        for rule in result['rules']:
            self.assertEqual(rule['identifier'], f"{rule['stage']}::{rule['name']}")
        for group in ('explain', 'explain_post_parse'):
            for match in result[group]:
                for rule in match['candidates']:
                    self.assertEqual(rule['identifier'], f"{rule['stage']}::{rule['name']}")
        self.assertEqual((transform_run['name'], transform_run['calls'], transform_run['deferred']), ('decorate', 1, 1))
        before, = result['explain_post_parse']
        after, = result['explain']
        self.assertEqual(before['classes'], ['original'])
        self.assertEqual(after['classes'], ['ready', 'keep-together'])
        self.assertEqual(before['final_index'], after['index'])
        self.assertEqual(after['post_parse_index'], before['index'])
        self.assertEqual({r['name']: r['reason'] for r in after['candidates']},
                         {'mark': 'highest_priority', 'keep-together': 'builtin', 'chapter': 'only_match'})

    def test_same_id_and_same_index_do_not_imply_identity(self):
        @renderer.transform('#item')
        def copy(ctx):
            return deepcopy(ctx.node)

        @renderer.write('#item')
        def target(ctx):
            self.fail('not during inspection')

        self.rules.extend([copy, target])
        plan = inspect_pipeline(self.entry, final=True, explain='#item, .original')
        old, = plan['explain_post_parse']
        new, = plan['explain']
        self.assertEqual(old['index'], new['index'])
        self.assertIsNone(old['final_index'])
        self.assertIsNone(new['post_parse_index'])
        self.assertEqual([r['stage'] for r in old['candidates']], ['transform', 'write'])
        self.assertEqual([r['stage'] for r in new['candidates']], ['write'])
        self.assertEqual([item['node'] for item in new['ancestors']], ['Document'])
        for mode in ('plain', 'rich'):
            text, _ = self.cli('--format', mode, '--final', '--explain', '#item')
            for part in ('Final AST', 'Executed transforms', '(removed)', '(new)', 'selected', 'target'):
                self.assertIn(part, text)
            self.assertNotIn('through post-parse', text)

    def test_moved_original_in_a_new_parent_is_linked_even_if_the_query_matches_only_one_side(self):
        @renderer.transform('Div.original')
        def wrap(ctx):
            return {'t': 'Div', 'c': [['', ['outer'], []], [ctx.node]]}

        @renderer.write('.outer > .original')
        def child(ctx):
            pass

        self.rules.extend([wrap, child])
        result = inspect_pipeline(self.entry, final=True, explain='.outer > .original')
        self.assertEqual(result['explain_post_parse'], [])
        item, = result['explain']
        self.assertEqual(item['post_parse_index'], 1)
        self.assertNotEqual(item['index'], item['post_parse_index'])
        self.assertEqual(item['ancestors'][-1]['classes'], ['outer'])
        self.assertEqual([r['name'] for r in item['candidates']], ['child'])
        changed = inspect_pipeline(self.entry, final=True, explain=':root > .original')
        self.assertEqual(changed['explain'], [])
        self.assertEqual(changed['explain_post_parse'][0]['final_index'], item['index'])
        text, _ = self.cli('--final', '--explain', ':root > .original', '--format', 'plain')
        self.assertIn('No nodes match the selector.', text)
        self.assertIn(f"final node {item['index']}", text)

    def test_conflicting_preview_can_be_resolved_by_transform_without_blocking_final_inspection(self):
        @renderer.transform('#item')
        def rename(ctx):
            ctx.node['c'][0][1].clear()

        @renderer.write('.original', key='border')
        def by_class(ctx):
            pass

        @renderer.write('[role]', key='border')
        def by_role(ctx):
            pass

        self.entry.write_text('::: {.original #item role="example"}\n\nText\n\n:::', encoding='utf8')
        self.rules.extend([rename, by_class, by_role])
        self.assertEqual(parse(self.entry), self.entry)
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry)
        self.assertEqual(caught.exception.match['ast_stage'], 'post-parse')
        plan = inspect_pipeline(self.entry, final=True, explain='#item')
        before, = plan['explain_post_parse']
        tied = [r for r in before['candidates'] if r['stage'] == 'write']
        self.assertEqual([r['reason'] for r in tied], ['equal_priority', 'equal_priority'])
        self.assertFalse(any(r['selected'] for r in tied))
        winner, = plan['explain'][0]['candidates']
        self.assertEqual(winner['selector'], '[role]')
        self.assertTrue(winner['selected'])
        self.assertTrue(render_bytes(self.entry).startswith(b'PK'))

    def test_pre_render_conflict_reports_transform_candidates_and_respects_skipped_hooks(self):
        @hook.pre_render('prepare')
        def prepare(ctx):
            ctx.select('#item')[0]['c'][0][1].append('late')

        @renderer.transform('.original', key='tag')
        def first(ctx):
            pass

        @renderer.transform('.late', key='tag')
        def second(ctx):
            self.fail('conflicts must fail before traversal')

        self.rules.extend([prepare, first, second])
        self.entry.write_text('---\nbuild:\n  pre-render: [prepare]\n---\n'
                              '::: {#item .original}\n\nText\n\n:::\n', encoding='utf8')
        parse(self.entry)
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry, final=True)
        error = caught.exception
        self.assertEqual((error.stage, error.match['ast_stage']), ('transform', 'pre-render'))
        self.assertEqual({r['name'] for r in error.match['candidates']}, {'first', 'second'})
        result = json.loads(self.cli('--final', '--skip-hook', 'prepare', '--json')[0])
        self.assertEqual(result['queues']['pre-render'], [])
        self.assertEqual([r['name'] for r in result['transforms'] if r['key'] == 'tag'], ['first'])
        self.assertNotIn('explain', result)
        self.assertNotIn('explain_post_parse', result)

    def test_real_write_conflict_reports_the_same_final_node_and_candidates_as_render(self):
        @renderer.transform('Div.original')
        def decorate(ctx):
            ctx.defer(lambda: ctx.node['c'][0][1].append('special'))

        @renderer.write('.original', key='format')
        def base(ctx):
            pass

        @renderer.write('.special', key='format')
        def override(ctx):
            pass

        self.rules.extend([decorate, base, override])
        parse(self.entry)
        stdout, _ = self.cli('--final', '--explain', '#item', '--json', error=True)
        diagnostic, = json.loads(stdout)['diagnostics']
        with self.assertRaises(DiagnosticError) as actual:
            render_bytes(self.entry)
        self.assertEqual(diagnostic, actual.exception.as_dict())
        self.assertEqual((diagnostic['code'], diagnostic['stage']), ('rule_conflict', 'write'))
        match = diagnostic['match']
        self.assertEqual((match['ast_stage'], match['id'], match['classes']), ('final', 'item', ['original', 'special']))
        self.assertEqual({r['selector'] for r in match['candidates']}, {'.original', '.special'})
        self.assertTrue(all(r['reason'] == 'equal_priority' for r in match['candidates']))
        for mode in ('plain', 'rich'):
            _, text = self.cli('--final', '--format', mode, error=True)
            self.assertIn('final AST', text)
            self.assertIn('Div#item.original.special', text)
            self.assertIn('base (.original)', text)
            self.assertIn('override (.special)', text)

    def test_unsupported_write_target_shows_note_ancestry_before_callback(self):
        @renderer.write('.original Para')
        def rejected(ctx):
            self.fail('unsupported target must be diagnosed before writer callbacks')

        self.rules.append(rejected)
        self.entry.write_text('::: original\n\nText[^x]\n\n:::\n\n[^x]: private-note', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry, final=True)
        error = caught.exception
        self.assertEqual((error.code, error.stage), ('unsupported_write_target', 'write'))
        self.assertEqual(error.match['ancestors'][-1]['node'], 'Note')
        self.assertEqual(error.match['candidates'][0]['selector'], '.original Para')
        self.assertNotIn('private-note', json.dumps(error.as_dict()))
        for mode in ('plain', 'rich'):
            _, text = self.cli('--final', '--format', mode, error=True)
            self.assertIn("selector '.original Para'", text)
            self.assertIn('Use Transform for note content', text)

    def test_invalid_selector_and_default_inspection_do_not_run_transform_or_defer(self):
        calls = []

        @renderer.transform('#item')
        def failure(ctx):
            calls.append('run')

            def late():
                raise ValueError('late failure')
            ctx.defer(late)

        self.rules.append(failure)
        inspect_pipeline(self.entry)
        with self.assertRaises(DiagnosticError) as invalid:
            inspect_pipeline(self.entry, final=True, explain='Div[broken')
        self.assertEqual(invalid.exception.code, 'invalid_selector')
        self.assertFalse(calls)
        with self.assertRaises(DiagnosticError) as late:
            inspect_pipeline(self.entry, final=True)
        self.assertEqual((late.exception.stage, late.exception.extension), ('defer', 'transform::failure'))
        self.assertEqual(calls, ['run'])

    def test_defer_distinguishes_registration_from_explicit_data_path_in_all_outputs(self):
        roots = []

        @input_provider('draft')
        @contextmanager
        def draft(original, selector):
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                roots.append(root)
                (root / self.project.name).write_bytes(self.project.read_bytes())
                (root / 'main.md').write_text('[A](one.md){.compose #job}\n\n[B](two.md){.compose}', encoding='utf8')
                (root / 'one.md').write_text('---\nclasses: [start]\n---\nFirst', encoding='utf8')
                (root / 'two.md').write_text('::: {#here .ref secret="hidden"}\n\nPrivate text\n\n:::', encoding='utf8')
                yield original.relocate(root, provider='draft', identity=selector)

        @renderer.transform('.start')
        def resolve(ctx):
            state = ctx.state

            def finish():
                raise DiagnosticError('unknown_citation', 'Unknown reference', path=state['ref_path'],
                                      field='citationId', hint='Check the database.')
            ctx.defer(finish)

        @renderer.transform('Div.ref')
        def collect(ctx):
            ctx.state['ref_path'] = ctx.path

        self.rules.extend([draft, resolve, collect])
        args = ('--input', 'draft:v1', '--final')
        output, _ = self.cli(*args, '--json', error=True)
        detail, = json.loads(output)['diagnostics']
        self.assertEqual(detail['path'], 'two.md')
        self.assertEqual(detail['input'], {'provider': 'draft', 'identity': 'v1'})
        self.assertEqual((detail['stage'], detail['extension']), ('defer', 'transform::resolve'))
        origin = detail['origin']
        self.assertIsInstance(origin.pop('index'), int)
        self.assertEqual(origin, dict(identifier='transform::resolve',
                                      stage='transform', name='resolve', plugin='example::Plugin',
                                      selector='.start', node='Div', id='job'))
        self.assertNotIn('hidden', output)
        self.assertNotIn('Private text', output)
        self.assertNotIn(str(roots[-1]), json.dumps(detail, ensure_ascii=False).replace('\\\\', '\\'))
        for mode in ('plain', 'rich'):
            _, text = self.cli(*args, '--format', mode, error=True)
            for expected in ('two.md', 'defer', 'resolve', 'transform::resolve', 'Div#job', 'Check the database.'):
                self.assertIn(expected, text)
            self.assertNotIn(str(roots[-1]), text)

    def test_final_queries_handle_repeated_sources_and_restore_input_paths(self):
        roots = []

        @input_provider('draft')
        @contextmanager
        def draft(original, selector):
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                roots.append(root)
                (root / self.project.name).write_bytes(self.project.read_bytes())
                (root / self.entry.name).write_text('[A](part.md){.compose}\n\n[B](part.md){.compose}\n', encoding='utf8')
                (root / 'part.md').write_text('---\nclasses: [card]\n---\nHello', encoding='utf8')
                yield original.relocate(root, provider='draft', identity=selector)

        @renderer.transform('Div.card')
        def card(ctx):
            ctx.section.mark()
            ctx.node['c'][0][1].append('changed')

        @renderer.write('.changed > Para')
        def underline(ctx):
            pass

        self.rules.extend([draft, card, underline])
        result = inspect_pipeline(self.entry, input='draft:v1', final=True, explain='Div.card')
        self.assertEqual(result['input'], {'provider': 'draft', 'identity': 'v1'})
        self.assertFalse(roots[0].exists())
        self.assertNotIn(roots[0].name, json.dumps(result))
        self.assertEqual([s['path'] for s in result['sections']], [str(self.root / 'part.md')] * 2)
        self.assertEqual([s['index'] for s in result['sections']], [item['index'] for item in result['explain']])
        for key in ('explain', 'explain_post_parse'):
            first, second = result[key]
            self.assertNotEqual(first['index'], second['index'])
            self.assertEqual(first['path'], str(self.root / 'part.md'))
        self.assertEqual([p['classes'] for p in result['parts'][1:]], [['card', 'changed']] * 2)
        # Composition loads the source once and instantiates it twice.
        self.assertEqual([p['classes'] for p in result['templates'][1:]], [['card']])
        self.assertEqual(next(t['calls'] for t in result['transforms'] if t['name'] == 'card'), 2)
        self.assertEqual(next(t['matches'] for t in result['rules'] if t['name'] == 'underline'), 2)

        @renderer.layout('.changed Para')
        def invalid(ctx):
            pass

        self.rules.append(invalid)
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry, input='draft:v2', final=True)
        self.assertEqual(caught.exception.code, 'invalid_section_boundary')
        self.assertEqual(caught.exception.path, 'part.md')
        self.assertEqual(caught.exception.input, {'provider': 'draft', 'identity': 'v2'})
        self.assertEqual(caught.exception.match['ancestors'][-1]['classes'], ['card', 'changed'])
        self.assertFalse(roots[1].exists())
