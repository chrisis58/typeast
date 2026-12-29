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
        self.checks = []

        def install(engine):
            engine.register(*self.rules)
            for check in self.checks:
                engine.register_parameter_check(check)

        plugin = SimpleNamespace(install=install)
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
        parsed = ['init', 'load', 'pre-parse', 'parse', 'post-parse']
        render_ast = ['pre-render', 'transform', 'defer']
        native = ['docx', 'write', 'layout', 'post-render', 'pre-publish', 'publish', 'post-publish']
        self.assertEqual(preview['coverage'], dict(executed=parsed, planned=render_ast + native))
        self.assertEqual(preview['warnings'], [])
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
        self.assertEqual(result['coverage'], dict(executed=parsed + render_ast, planned=native))
        self.assertEqual(result['warnings'], [])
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
        self.assertEqual(parse(self.entry)['blocks'][0]['c'][0][0], 'item')
        preview = inspect_pipeline(self.entry, explain='#item')
        warning, = preview['warnings']
        self.assertEqual((warning['code'], warning['match']['ast_stage']), ('rule_conflict', 'post-parse'))
        self.assertIn('--final', warning['hint'])
        self.assertEqual(warning['match']['candidates'], preview['explain'][0]['candidates'])
        self.assertFalse(any(r['stage'] == 'write' for r in preview['rules']))
        stdout, stderr = self.cli('--explain', '#item', '--json')
        self.assertFalse(stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['diagnostics'], [])
        self.assertEqual(payload['warnings'], [warning])
        for mode in ('plain', 'rich'):
            out, err = self.cli('--format', mode, '--explain', '#item')
            self.assertIn('tie  write', out)
            self.assertNotIn('Preview warning', out)
            for phrase in ('Preview warning', 'rule_conflict', 'Div#item.original', '--final'):
                self.assertIn(phrase, err)
        plan = inspect_pipeline(self.entry, final=True, explain='#item')
        self.assertEqual(plan['warnings'], [])
        before, = plan['explain_post_parse']
        tied = [r for r in before['candidates'] if r['stage'] == 'write']
        self.assertEqual([r['reason'] for r in tied], ['equal_priority', 'equal_priority'])
        self.assertFalse(any(r['selected'] for r in tied))
        winner, = plan['explain'][0]['candidates']
        self.assertEqual(winner['selector'], '[role]')
        self.assertTrue(winner['selected'])
        self.assertTrue(render_bytes(self.entry).startswith(b'PK'))

    def test_independent_ties_on_one_node_and_its_sibling_leave_unrelated_winners(self):
        @renderer.write('.original', key='border')
        def light(ctx):
            self.fail('no writer')

        @renderer.write('[role]', key='border')
        def dark(ctx):
            self.fail('no writer')

        @renderer.write('.original', key='indent')
        def left(ctx):
            self.fail('no writer')

        @renderer.write('[role]', key='indent')
        def right(ctx):
            self.fail('no writer')

        @renderer.write('Div.original', key='size')
        def size(ctx):
            self.fail('no writer')

        self.rules.extend([light, dark, left, right, size])
        self.entry.write_text('\n\n'.join('::: {#' + name + ' .original role="private"}\n\nBody\n\n:::'
                                          for name in ('one', 'two')), encoding='utf8')
        preview = inspect_pipeline(self.entry, explain='#one')
        warnings = preview['warnings']
        self.assertEqual([w['match']['id'] for w in warnings], ['one', 'one', 'two', 'two'])
        self.assertTrue(all(w['code'] == 'rule_conflict' for w in warnings))
        self.assertEqual([w['match']['key'] for w in warnings], ['border', 'indent'] * 2)
        self.assertEqual([(r['name'], r['matches']) for r in preview['rules'] if r['stage'] == 'write'],
                         [('size', 2)])
        self.assertNotIn('private', json.dumps(preview))
        self.assertEqual([r['name'] for r in preview['explain'][0]['candidates'] if r['selected']], ['size'])
        stdout, stderr = self.cli('--final', '--explain', '#one', '--json', error=True)
        result = json.loads(stdout)
        self.assertFalse(result['ok'])
        self.assertFalse(stderr)
        self.assertEqual(result['warnings'], [])
        self.assertEqual([d['match']['id'] for d in result['diagnostics']], ['one', 'one', 'two', 'two'])
        self.assertTrue(all(d['match']['ast_stage'] == 'final' for d in result['diagnostics']))
        with self.assertRaises(DiagnosticError) as failure:
            inspect_pipeline(self.entry, final=True)
        error = failure.exception
        self.assertEqual([e.as_dict() for e in (error, *error.related)], result['diagnostics'])
        with self.assertRaises(DiagnosticError) as actual:
            render_bytes(self.entry)
        self.assertEqual(actual.exception.as_dict(), result['diagnostics'][0])
        self.assertFalse(actual.exception.related)
        self.assertIsNone(actual.exception.coverage)
        self.assertFalse((self.root / 'output').exists())

    def test_layout_conflicts_are_provisional_but_validation_failures_are_real(self):
        calls = []

        @renderer.layout('Div.original', writes=('demo',))
        def all_fields(ctx):
            self.fail('unexpected native callback')

        @renderer.layout('Div.original', writes=('demo.title', 'demo.body'))
        def title(ctx):
            self.fail('unexpected native callback')

        @renderer.layout('Div.original', writes=('demo.footer',))
        def footer(ctx):
            self.fail('unexpected native callback')

        def reject(p):
            calls.append('validation')
            # A plugin may reuse the same diagnostic code. It is still an error.
            raise DiagnosticError('layout_conflict', 'invalid options', field='params')

        @renderer.layout('Div.original', validate=reject)
        def invalid(ctx):
            self.fail('unexpected native callback')

        self.rules.extend([all_fields, title, footer])
        result = inspect_pipeline(self.entry)
        self.assertEqual([w['extension'] for w in result['warnings']], ['layout::title', 'layout::footer'])
        self.assertEqual([s['layout'] for s in result['layouts'] if s['layout'].startswith('layout::')
                          and s['selector'] == 'Div.original'], ['layout::all_fields', 'layout::title', 'layout::footer'])
        self.rules.insert(1, invalid)
        for final in (False, True):
            with self.subTest(final=final):
                calls.clear()
                stdout, stderr = self.cli(*(['--final'] if final else []), '--json', error=True)
                result = json.loads(stdout)
                self.assertFalse(stderr)
                self.assertEqual(calls, ['validation'])
                self.assertFalse(result['ok'])
                self.assertEqual(len(result['diagnostics']), 3 if final else 1)
                self.assertEqual(len(result['warnings']), 0 if final else 2)
                self.assertEqual(result['diagnostics'][0]['extension'], 'layout::invalid')
                self.assertEqual(result['diagnostics'][0]['message'], 'invalid options')
                self.assertEqual(result['diagnostics'][0]['field'], 'params')
        for mode in ('rich', 'plain'):
            out, err = self.cli('--format', mode, error=True)
            self.assertFalse(out)
            for phrase in ('invalid options', 'layout::title', 'layout::footer', 'Preview warning', '--final'):
                self.assertIn(phrase, err)

    def test_bad_queues_report_independent_names_and_stop_before_source_callbacks(self):
        @hook.pre_parse('must-not-run')
        def forbidden(ctx):
            self.fail('a partial queue cannot execute')

        self.rules.append(forbidden)
        self.entry.write_text('---\nbuild:\n  pre-parse: [must-not-run, absent-a, absent-b]\n'
                              '  pre-render: [word-update]\n  post-render: [absent-c]\n'
                              '  pre-publish: [absent-d]\n  post-publish: typo\n---\nText', encoding='utf8')
        stdout, err = self.cli('--json', error=True)
        result = json.loads(stdout)
        self.assertFalse(err)
        self.assertEqual(result['coverage'], {'executed': ['init'], 'planned': []})
        self.assertEqual(result['warnings'], [])
        errors = result['diagnostics']
        self.assertCountEqual([e['field'] for e in errors],
                              ['build.pre-parse'] * 2 + ['build.pre-render', 'build.post-render',
                                                       'build.pre-publish', 'build.post-publish'])
        self.assertTrue(all(e['path'] == str(self.entry) for e in errors))
        self.assertEqual({e['code'] for e in errors}, {'invalid_queue', 'unknown_hook', 'wrong_hook_stage'})
        with self.assertRaises(DiagnosticError) as caught:
            parse(self.entry)
        self.assertEqual(caught.exception.as_dict(), errors[0])
        self.assertEqual(caught.exception.related, ())

    def test_invalid_entry_collects_unrelated_options_and_mixed_queue_items(self):
        self.entry.write_text('---\nparser: missing\nbuild:\n  output-filename: folder/bad.docx\n'
                              '  output-subdir: ../bad\n  read-only: sometimes\n  pre-parse: [false, nope]\n'
                              '  post-publish: [false, bad-name, {}]\n---\nBody', encoding='utf8')
        args = ('--output', str(self.root / 'bad.txt'), '--skip-hook', 'not-registered',
                '--set', 'params.write.ghost.value=42', '--set', 'params.hook.word-update.flag=true')
        result = json.loads(self.cli(*args, '--json', error=True)[0])
        self.assertEqual(result['coverage'], {'executed': ['init'], 'planned': []})
        self.assertCountEqual([(d['code'], d['field']) for d in result['diagnostics']], [
            ('invalid_output', 'output'), ('unknown_parser', 'parser'), ('unknown_hook', 'skip_hooks'),
            ('unknown_write', 'params.write.ghost'), ('inactive_hook', 'params.hook.word-update'),
            ('invalid_build_option', 'build.output-filename'), ('invalid_build_option', 'build.output-subdir'),
            ('invalid_build_option', 'build.read-only'),
            ('invalid_queue', 'build.pre-parse'), ('unknown_hook', 'build.pre-parse'),
            ('invalid_queue', 'build.post-publish'), ('unknown_hook', 'build.post-publish'),
            ('invalid_queue', 'build.post-publish')])
        self.assertFalse((self.root / 'bad.txt').exists())

    def test_parameter_checks_are_independent_and_isolated_even_on_the_same_source(self):
        calls = []

        def first(names, params, path):
            calls.append('first')
            params['value'] = 0
            raise DiagnosticError('invalid_value', 'first error', field='value')

        def second(names, params, path):
            calls.append(params['value'])
            raise DiagnosticError('invalid_other', 'second error', field='other')

        self.checks.extend((first, second))
        self.entry.write_text('---\nvalue: 27\ndocx: {unknown: true, page-size: wrong, margin-cm: -1}\n'
                              '---\nBody', encoding='utf8')
        results = json.loads(self.cli('--final', '--json', error=True)[0])
        self.assertEqual(calls, ['first', 27])
        self.assertEqual([e['field'] for e in results['diagnostics']],
                         ['docx.unknown', 'docx.page-size', 'docx.margin-cm', 'value', 'other'])
        self.assertTrue(all(e['stage'] == 'parameter-check' for e in results['diagnostics']))
        calls.clear()
        with self.assertRaises(DiagnosticError) as actual:
            parse(self.entry)
        self.assertFalse(calls)
        self.assertEqual(actual.exception.as_dict(), results['diagnostics'][0])

    def test_source_parameter_errors_report_all_sources_and_stop_before_pre_render(self):
        @hook.pre_render('must-not-run')
        def forbidden(ctx):
            self.fail('invalid source parameters must block render preparation')

        self.rules.append(forbidden)
        self.entry.write_text('---\nbuild: {pre-render: [must-not-run]}\n---\n'
                              '[A](a.md){.compose}\n\n[B](b.md){.compose}', encoding='utf8')
        for name in ('a', 'b'):
            (self.root / f'{name}.md').write_text(f'---\ndocx: {{unknown-{name}: true}}\n---\nBody', encoding='utf8')
        for args in ((), ('--final',)):
            with self.subTest(args=args):
                payload = json.loads(self.cli(*args, '--json', error=True)[0])
                self.assertEqual(payload['coverage']['executed'][-1], 'post-parse')
                self.assertEqual(payload['coverage']['planned'], [])
                self.assertEqual([(Path(e['path']).name, e['field']) for e in payload['diagnostics']],
                                 [('a.md', 'docx.unknown-a'), ('b.md', 'docx.unknown-b')])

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
        self.assertEqual((error.match['key'], error.match['when']), ('tag', 'enter'))
        self.assertEqual(error.coverage['executed'][-1], 'pre-render')
        self.assertFalse(error.coverage['planned'])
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
        data = json.loads(stdout)
        self.assertEqual(data['coverage']['executed'][-1], 'defer')
        self.assertEqual(data['warnings'], [])
        diagnostic, = data['diagnostics']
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

    def test_independent_range_errors_are_reported_once_per_invalid_region(self):
        @renderer.layout('.stripe', writes=('header',))
        def stripe(ctx):
            self.fail('a plan must never write native content')

        self.rules.append(stripe)
        self.entry.write_text('Lead\n\n::: {#one .stripe}\n\nFirst\n\n:::\n\nBody\n\n'
                              '::: {#two .stripe}\n\nSecond\n\n:::\n\nEnd', encoding='utf8')
        result = json.loads(self.cli('--final', '--json', error=True)[0])
        self.assertEqual([(row['code'], row['match']['id']) for row in result['diagnostics']],
                         [('partial_section', 'one'), ('partial_section', 'two')])

    def test_final_write_tie_does_not_hide_an_independent_partial_section(self):
        @renderer.write('.a', key='border')
        def first(ctx):
            self.fail('unexpected write')

        @renderer.write('.b', key='border')
        def second(ctx):
            self.fail('unexpected write')

        @renderer.layout('.stripe', writes=('footer',))
        def stripe(ctx):
            self.fail('unexpected layout')

        self.rules.extend([first, second, stripe])
        self.entry.write_text('::: {#one .a .b}\n\nFirst\n\n:::\n\nLead\n\n'
                              '::: {#two .stripe}\n\nSecond\n\n:::\n\nEnd', encoding='utf8')
        preview = inspect_pipeline(self.entry)
        self.assertEqual([w['code'] for w in preview['warnings']], ['rule_conflict'])
        result = json.loads(self.cli('--final', '--json', error=True)[0])
        self.assertEqual([(e['code'], e['match']['id']) for e in result['diagnostics']],
                         [('rule_conflict', 'one'), ('partial_section', 'two')])
        self.assertFalse(result['warnings'])
        with self.assertRaises(DiagnosticError) as actual:
            render_bytes(self.entry)
        self.assertEqual(actual.exception.as_dict(), result['diagnostics'][0])
        self.assertFalse(actual.exception.related)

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
        self.assertEqual(late.exception.coverage['executed'][-1], 'transform')
        self.assertFalse(late.exception.coverage['planned'])
        self.assertEqual(calls, ['run'])

    def test_report_only_completed_steps_on_a_failed_queue_or_final_rescan(self):
        calls = []

        @hook.post_parse('first')
        def first(ctx):
            calls.append('first')

        @hook.post_parse('stop')
        def stop(ctx):
            raise ValueError('stop')

        @renderer.transform('#item')
        def change(ctx):
            def duplicate():
                calls.append('deferred')
                blocks = ctx.node['c'][1]
                blocks.append(blocks[0])  # Valid JSON, ambiguous identity in the final tree.
            ctx.defer(duplicate)

        self.rules.extend([first, stop, change])
        original = self.entry.read_text(encoding='utf8')
        self.entry.write_text('---\nbuild: {post-parse: [first, stop, first]}\n---\n' + original, encoding='utf8')
        result = json.loads(self.cli('--json', '--final', error=True)[0])
        self.assertEqual(calls, ['first'])
        self.assertEqual(result['coverage'], {'executed': ['init', 'load', 'pre-parse', 'parse'], 'planned': []})
        self.assertEqual(result['diagnostics'][0]['stage'], 'post-parse')

        self.entry.write_text(original, encoding='utf8')
        result = json.loads(self.cli('--json', '--final', error=True)[0])
        self.assertEqual(calls, ['first', 'deferred'])
        self.assertEqual(result['diagnostics'][0]['code'], 'ambiguous_node')
        self.assertEqual(result['coverage']['executed'][-2:], ['transform', 'defer'])
        self.assertFalse(result['coverage']['planned'])

    def test_input_provider_maps_every_warning_and_error_before_the_snapshot_is_removed(self):
        roots = []

        @input_provider('draft')
        @contextmanager
        def draft(original, selector):
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                roots.append(root)
                (root / self.project.name).write_bytes(self.project.read_bytes())
                (root / 'main.md').write_text('[A](a.md){.compose}\n\n[B](b.md){.compose}', encoding='utf8')
                for name in ('a', 'b'):
                    (root / f'{name}.md').write_text('::: {.a .b}\n\nBody\n\n:::', encoding='utf8')
                yield original.relocate(root, provider='draft', identity='stored')

        @renderer.write('.a', key='style')
        def first(ctx):
            pass

        @renderer.write('.b', key='style')
        def second(ctx):
            pass

        self.rules.extend([draft, first, second])
        for final in (False, True):
            stdout, stderr = self.cli(*(['--final'] if final else []), '--input', 'draft:v1', '--json', error=final)
            self.assertEqual(stderr, '')
            items = json.loads(stdout)['diagnostics' if final else 'warnings']
            self.assertEqual([item['path'] for item in items], ['a.md', 'b.md'])
            self.assertTrue(all(item['input'] == {'provider': 'draft', 'identity': 'stored'} for item in items))
            self.assertNotIn(roots[-1].name, stdout)
            self.assertFalse(roots[-1].exists())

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
        other, = caught.exception.related
        self.assertEqual(other.path, 'part.md')
        self.assertEqual(other.input, caught.exception.input)
        self.assertNotEqual(other.match['index'], caught.exception.match['index'])
        self.assertNotIn(roots[-1].name, json.dumps(other.as_dict()))
        self.assertFalse(roots[1].exists())
