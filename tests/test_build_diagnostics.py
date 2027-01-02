'''Diagnostics from one build, across the CLI, callbacks, inspection and reports.'''
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings

from typeast import CliOption, DiagnosticError, PostPublishResult, StyleSpec, hook, input_provider, parser, renderer
from typeast.workspace import inspect_pipeline, publish
from typeast.workspace.cli import main
from typeast.workspace.locking import publish_lock
from typeast.workspace.pipeline import atomic_write


class BuildDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / 'pyproject.toml'
        self.config.write_text('[tool.typeast]\nsource-root = "."\nplugins = [{factory = "sample::Plugin"}]\n',
                               encoding='utf-8')
        self.entry = self.root / '正文.md'
        self.entry.write_text('Text', encoding='utf-8')
        self.docx = self.root / '成品.docx'
        self.report = self.docx.with_suffix('.build.json')
        self.steps = []
        plugin = SimpleNamespace(install=lambda engine: engine.register(*self.steps))
        registry = patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin)
        registry.start()
        self.addCleanup(registry.stop)

    def cli(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            argv = [*map(str, args), '--json']
            if status:
                with self.assertRaises(SystemExit) as raised:
                    main(argv)
                self.assertEqual(raised.exception.code, status)
            else:
                main(argv)
        self.assertEqual(len(out.getvalue().splitlines()), 1, out.getvalue())
        self.assertNotIn('Traceback', err.getvalue())
        data = json.loads(out.getvalue(), parse_constant=lambda token: self.fail(f'Non-JSON token {token}'))
        self.assertEqual(data['schema_version'], 3)
        self.assertEqual(data['ok'], status == 0)
        self.assertEqual(bool(data['diagnostics']), bool(status))
        return data, err.getvalue()

    def test_unexecuted_plugin_factory_install_and_check_stop_publication(self):
        async def create(root, options):
            self.fail('An async factory must not be scheduled')

        async def install(engine):
            self.fail('An async install must not be scheduled')

        async def check(names, values, path):
            self.fail('An async check must not be scheduled')

        def validator(root, options):
            return SimpleNamespace(install=lambda engine: engine.register_parameter_check(check))

        self.docx.write_bytes(b'previous')
        self.report.write_bytes(b'{}')
        cases = ((create, 'plugin', 'sample::Plugin'),
                 (lambda root, options: SimpleNamespace(install=install), 'plugin', 'sample::Plugin'),
                 (validator, 'parameter-check', check.__qualname__))
        for factory, stage, name in cases:
            with (self.subTest(name=name, factory=factory), warnings.catch_warnings(record=True) as seen,
                  patch('typeast.workspace.pipeline.load_callable', return_value=factory)):
                warnings.simplefilter('always', RuntimeWarning)
                result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
                error, = result['diagnostics']
                self.assertEqual((error['stage'], error['extension']), (stage, name))
                self.assertIn('synchronously', error['message'])
                self.assertFalse([w for w in seen if issubclass(w.category, RuntimeWarning)])
                self.assertEqual(result['outputs'], [])
                self.assertEqual(self.docx.read_bytes(), b'previous')
                self.assertEqual(self.report.read_bytes(), b'{}')

    def test_nonfinite_declarations_are_rejected_before_inspection(self):
        for number in (float('nan'), float('inf'), -float('inf')):
            for kind, field in (('renderer', 'cli.ratio.choices[1]'), ('styles', 'styles.Example.options.grid[0].size')):
                def factory(root, options):
                    if kind == 'renderer':
                        CliOption('ratio', type=float, choices=[1.0, number])
                    else:
                        StyleSpec('Example', options={'grid': [{'size': number}]})
                with (self.subTest(kind=kind, value=number),
                      patch('typeast.workspace.pipeline.load_callable', return_value=factory)):
                    result, _ = self.cli('inspect', kind, '--config', self.config, status=1)
                    error, = result['diagnostics']
                    self.assertEqual((error['stage'], error['extension'], error['field']),
                                     ('plugin', 'sample::Plugin', field))
                    self.assertIn('finite', error['message'])

    def test_json_encoding_failure_keeps_a_single_response_and_valid_output(self):
        for data in (float('nan'), {1: 'first', '1': 'second'}, object(), 'bad\udcff'):
            with (self.subTest(data=data),
                  patch('typeast.workspace.cli._query', return_value={'detail': data, 'output': 'draft.json'})):
                result, _ = self.cli('parse', self.entry, status=1)
                error, = result['diagnostics']
                self.assertEqual((error['code'], error['field']), ('validation_error', 'response.detail'))
                self.assertEqual(result['output'], 'draft.json')
                self.assertNotIn('detail', result)

    def test_report_rejects_lossy_keys_and_locates_nested_deferred_values(self):
        @renderer.transform('Para', name='stats')
        def stats(ctx):
            ctx.defer(lambda: ctx.report.update(rows=[{'value': value}]))

        self.steps.append(stats)
        self.docx.write_bytes(b'previous')
        self.report.write_bytes(b'{}')
        cycle = []
        cycle.append(cycle)
        for value in ({1: 'first', '1': 'second'}, self.entry, float('inf'), cycle):
            with self.subTest(value=value):
                result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
                error, = result['diagnostics']
                self.assertEqual(error['code'], 'validation_error')
                self.assertEqual((error['stage'], error['extension']), ('transform', 'transform::stats'))
                self.assertEqual(error['origin']['node'], 'Para')
                self.assertEqual(error['path'], str(self.entry))
                self.assertEqual(error['field'], 'report.rows[0].value' + ('[0]' if value is cycle else ''))
                self.assertEqual(self.docx.read_bytes(), b'previous')
                self.assertEqual(self.report.read_bytes(), b'{}')

        # A report is a publish artifact. Its contents do not constrain AST inspection or rendering.
        self.cli('inspect', 'pipeline', self.entry, '--final')
        self.cli('render', self.entry, '-o', self.root / 'draft.docx', '--quiet')
        value = ('one', 'two')
        self.cli('publish', self.entry, '-o', self.docx, '--quiet')
        rows = json.loads(self.report.read_bytes())['renderer']['transform']
        item = next(r for r in rows if r['identifier'] == 'transform::stats')
        self.assertEqual(item['report']['rows'][0]['value'], ['one', 'two'])

    def test_invalid_layout_report_keeps_the_rule_and_section_source(self):
        @renderer.layout(':root', name='page-stats')
        def stats(ctx):
            ctx.report['section'] = ctx.path

        self.steps.append(stats)
        result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        error, = result['diagnostics']
        self.assertEqual((error['stage'], error['extension'], error['field'], error['path']),
                         ('layout', 'layout::page-stats', 'report.section', str(self.entry)))
        self.assertFalse(self.docx.exists())

    def test_post_publish_stats_are_detached_from_each_completed_action(self):
        saved = []

        @hook.post_publish('first')
        def first(ctx):
            ctx.report['items'] = [1]
            saved.append(ctx.report)

        @hook.post_publish('second')
        def second(ctx):
            saved[0]['items'].append(2)
            saved[0]['late'] = self.entry

        self.steps.extend([first, second])
        self.entry.write_text('---\nbuild: {post-publish: [first, second]}\n---\nText', encoding='utf8')
        self.cli('publish', self.entry, '-o', self.docx, '--quiet')
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['hooks']['post-publish'][0]['first']['report'], {'items': [1]})

    def test_input_cleanup_must_complete_before_success(self):
        @input_provider('draft')
        def draft(host, selector):
            class Manager:
                def __enter__(self):
                    return host

                async def __exit__(self, *args):
                    raise AssertionError('Unexpected asynchronous cleanup')

            return Manager()

        self.steps.append(draft)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always', RuntimeWarning)
            result, _ = self.cli('parse', self.entry, '--input', 'draft', status=1)
            error, = result['diagnostics']
            self.assertEqual((error['stage'], error['extension']), ('input', 'draft'))
            self.assertIn('synchronously', error['message'])
            self.assertFalse([w for w in seen if issubclass(w.category, RuntimeWarning)])

    def test_post_publish_report_rejects_key_collisions_after_committing_docx(self):
        @hook.post_publish('review')
        def review(ctx):
            ctx.report['counts'] = {1: 'first', '1': 'second'}

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        error, = result['diagnostics']
        self.assertEqual((error['stage'], error['extension'], error['field']),
                         ('post-publish', 'review', 'report.counts'))
        self.assertEqual([o['name'] for o in result['outputs']], ['DOCX', 'Report'])
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['hooks']['post-publish'][0]['review']['report'], {})
        self.assertEqual(report['hooks']['post-publish'][0]['review']['diagnostic']['field'], 'report.counts')

    def test_post_publish_keeps_returned_outputs_when_statistics_fail(self):
        files = (self.root / '摘要.txt', self.root / 'index.csv')

        @hook.post_publish('export')
        def export(ctx):
            for path in files:
                path.write_text('saved', encoding='utf8')
            ctx.warn('partial', 'Review the export')
            ctx.report['rows'] = [{'count': float('nan')}]
            return PostPublishResult('已保存', files)

        @hook.post_publish('later')
        def later(ctx):
            self.fail('Invalid statistics must stop the queue')

        self.steps.extend((export, later))
        self.entry.write_text('---\nbuild: {post-publish: [export, later]}\n---\nBody', encoding='utf8')
        result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual([Path(item['path']) for item in result['outputs']], [self.docx, self.report, *files])
        self.assertEqual([item['name'] for item in result['outputs']], ['DOCX', 'Report', 'TXT', 'CSV'])
        self.assertTrue(all(path.read_text(encoding='utf8') == 'saved' for path in files))
        report = json.loads(self.report.read_bytes())
        record, = report['hooks']['post-publish']
        call = record['export']
        self.assertEqual((report['status'], call['status'], call['report']), ('failed', 'failed', {}))
        self.assertEqual((call['message'], call['outputs']), ('已保存', list(map(str, files))))
        self.assertEqual(report['timings_seconds']['Post-publish: export'], call['elapsed_seconds'])
        self.assertEqual(report['warnings'], result['warnings'])
        self.assertEqual([item['code'] for item in report['warnings']], ['partial'])
        error, = result['diagnostics']
        self.assertEqual(error, call['diagnostic'])
        self.assertEqual((error['code'], error['field']), ('validation_error', 'report.rows[0].count'))

    def test_post_publish_rejects_invalid_results_without_registering_partial_outputs(self):
        path = self.root / 'first.txt'
        path.write_text('saved', encoding='utf8')

        @hook.post_publish('export')
        def export(ctx):
            ctx.report['rows'] = 1
            return value

        self.steps.append(export)
        self.entry.write_text('---\nbuild: {post-publish: [export]}\n---\nBody', encoding='utf8')
        for value, field in (
            ('saved', 'result'),
            (PostPublishResult({'ok': True}, (path,)), 'result.message'),
            (PostPublishResult('bad-\udcff', (path,)), 'result.message'),
            (PostPublishResult('saved', path.name), 'result.outputs'),
            (PostPublishResult('saved', path), 'result.outputs'),
            (PostPublishResult('saved', [path]), 'result.outputs'),
            (PostPublishResult('saved', (path, None)), 'result.outputs[1]'),
            (PostPublishResult('saved', (42,)), 'result.outputs[0]'),
            (PostPublishResult('saved', (str(path),)), 'result.outputs[0]'),
            (PostPublishResult('saved', (path, Path('bad-\udcff'))), 'result.outputs[1]'),
            (PostPublishResult('saved', (path, Path('bad\0name.txt'))), 'result.outputs[1]'),
        ):
            with self.subTest(value=value):
                result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
                self.assertEqual([o['name'] for o in result['outputs']], ['DOCX', 'Report'])
                error, = result['diagnostics']
                self.assertEqual((error['code'], error['field']), ('invalid_post_publish_result', field))
                self.assertEqual((error['stage'], error['extension'], error['path']),
                                 ('post-publish', 'export', str(self.docx)))
                self.assertIn('PostPublishResult', error['hint'])
                self.assertNotIn('ctx.report', error['hint'])
                report = json.loads(self.report.read_bytes())
                call = report['hooks']['post-publish'][0]['export']
                self.assertEqual((report['status'], call['status']), ('failed', 'failed'))
                self.assertEqual(call['report'], {'rows': 1})
                self.assertTrue({'message', 'outputs'}.isdisjoint(call))
                self.assertEqual(call['diagnostic'], error)
                self.assertEqual(call['error'], error['message'])

    def test_invalid_post_publish_result_precedes_invalid_statistics(self):
        @hook.post_publish('export')
        def export(ctx):
            ctx.report['counter'] = float('inf')
            return PostPublishResult('saved', (None,))

        self.steps.append(export)
        self.entry.write_text('---\nbuild: {post-publish: [export]}\n---\nBody', encoding='utf8')
        result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        primary, secondary = result['diagnostics']
        self.assertEqual((primary['code'], primary['field']), ('invalid_post_publish_result', 'result.outputs[0]'))
        self.assertEqual((secondary['code'], secondary['field']), ('validation_error', 'report.counter'))
        for error in (primary, secondary):
            self.assertEqual((error['stage'], error['extension'], error['path']),
                             ('post-publish', 'export', str(self.docx)))
        call = json.loads(self.report.read_bytes())['hooks']['post-publish'][0]['export']
        self.assertEqual((call['diagnostic'], call['report']), (primary, {}))
        self.assertTrue({'message', 'outputs'}.isdisjoint(call))

    def test_invocations_supply_location_and_keep_logs_separate(self):
        @hook.pre_parse('prepare')
        def prepare(ctx):
            ctx.warn('notice', 'preparing')
            return ctx.template

        @parser('native')
        def native(ctx):
            ctx.warn('notice', 'parsing', field='title', hint='Check title', line=2, column=3)
            return ctx.document([{'t': 'Para', 'c': [{'t': 'Str', 'c': 'Hello'}]}])

        @hook.post_parse('check')
        def check(ctx):
            ctx.warn('notice', 'parsed')

        @hook.pre_render('prepare-docx')
        def prepare_docx(ctx):
            print('plugin stdout')
            ctx.log.warning('ordinary log')
            ctx.warn('notice', 'rendering')

        @renderer.transform('Para', name='note')
        def transform(ctx):
            ctx.warn('notice', 'matched')
            ctx.defer(lambda: ctx.warn('notice', 'delayed', path=self.entry.with_suffix('.yml')))

        @renderer.write('Para', name='note')
        def write(ctx):
            ctx.warn('notice', 'writing')

        @renderer.layout(':root', name='note')
        def layout(ctx):
            ctx.warn('notice', 'formatting')

        @hook.post_render('finish')
        def finish(ctx):
            ctx.warn('notice', 'rendered')
            return ctx.data

        @hook.pre_publish('review')
        def review(ctx):
            ctx.warn('notice', 'reviewing')
            return ctx.data

        @hook.post_publish('notes')
        def notes(ctx):
            ctx.warn('notice', 'published')
            path = ctx.docx.with_suffix('.txt')
            path.write_text('ok', encoding='utf8')
            return PostPublishResult('saved', (path,))

        self.steps.extend([prepare, native, check, prepare_docx, transform, write, layout, finish, review, notes])
        self.entry.write_text('''---
parser: native
build:
  pre-parse: [prepare]
  post-parse: [check]
  pre-render: [prepare-docx]
  post-render: [finish]
  pre-publish: [review]
  post-publish: [notes]
---
Hello
''', encoding='utf-8')
        data, err = self.cli('publish', self.entry, '-o', self.docx, '--progress', 'plain', '--keep-intermediate')
        self.assertEqual((data['command'], data['stage']), ('publish', 'PUBLISH'))
        self.assertIn('plugin stdout', err)
        self.assertIn('ordinary log', err)
        self.assertEqual(err.count('Warning [notice]'), 11)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['status'], 'completed')
        self.assertEqual(data['outputs'], [
            dict(name='Intermediate', path=report['intermediate_output']),
            dict(name='DOCX', path=str(self.docx)), dict(name='Report', path=str(self.report)),
            dict(name='TXT', path=str(self.docx.with_suffix('.txt')))])
        self.assertTrue(all(Path(item['path']).is_file() for item in data['outputs']))
        warnings = data['warnings']
        self.assertEqual(warnings, report['warnings'])
        self.assertEqual([(w['stage'], w['extension']) for w in warnings], [
            ('pre-parse', 'prepare'), ('parser', 'native'), ('post-parse', 'check'),
            ('pre-render', 'prepare-docx'), ('transform', 'transform::note'), ('defer', 'transform::note'),
            ('write', 'write::note'), ('layout', 'layout::note'), ('post-render', 'finish'),
            ('pre-publish', 'review'), ('post-publish', 'notes')])
        for i, item in enumerate(warnings):
            self.assertEqual(item['code'], 'notice')
            self.assertEqual(item['input'], dict(provider='filesystem', identity=None))
            path = {5: self.entry.with_suffix('.yml'), 10: self.docx}.get(i, self.entry)
            self.assertEqual(item['path'], str(path))
            if 4 <= i <= 7:
                self.assertEqual(item['origin']['identifier'], item['extension'])
            else:
                self.assertNotIn('origin', item)
        self.assertEqual(warnings[4]['origin'], warnings[5]['origin'])
        self.assertEqual(warnings[5]['origin']['node'], 'Para')
        self.assertEqual([warnings[1][key] for key in ('field', 'hint', 'line', 'column')],
                         ['title', 'Check title', 2, 3])
        for args, count in [(('parse', self.entry), 3), (('inspect', 'pipeline', self.entry), 3),
                            (('inspect', 'pipeline', self.entry, '--final'), 6)]:
            with self.subTest(args=args):
                actual, _ = self.cli(*args)
                self.assertEqual(actual['warnings'], warnings[:count])
        render, err = self.cli('render', self.entry, '-o', self.root / 'another.docx', '--quiet')
        self.assertEqual(err.strip(), 'plugin stdout')
        self.assertEqual(render['stage'], 'RENDER')
        self.assertEqual(render['warnings'], warnings[:9])
        result, = render['outputs']
        self.assertEqual(result['name'], 'DOCX')
        self.assertTrue(Path(result['path']).is_file())

    def test_svg_in_inspection_events_report_and_cli(self):
        self.entry.write_text('---\nbuild: {pre-render: [svg-rasterize]}\n---\n![图](plot.svg)', encoding='utf8')
        image = self.root / 'plot.svg'
        image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40">'
                         '<metadata><raster xmlns="urn:wrong" width="360"/></metadata></svg>', encoding='utf8')
        self.assertEqual(inspect_pipeline(self.entry)['warnings'], [])
        data, err = self.cli('inspect', 'pipeline', self.entry, '--final')
        self.assertEqual(err, '')
        warning, = data['warnings']
        self.assertEqual((warning['code'], warning['path']), ('ignored_raster_settings', str(image)))
        self.assertIn('urn:typeast:svg', warning['hint'])
        self.assertIn('pre-render', data['coverage']['executed'])

        class Observer:
            def __call__(self, text):
                pass

            def on_progress_event(self, event):
                if event.kind == 'warning':
                    seen.append(event.diagnostic)
                    # Mutating the observer's copy must not corrupt the build report.
                    event.diagnostic['input']['provider'] = 'observer'

        seen = []
        publish(self.entry, output=self.docx, progress=Observer())
        observed, = seen
        self.assertEqual(observed['input'].pop('provider'), 'observer')
        observed['input']['provider'] = 'filesystem'
        self.assertEqual(observed, warning)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['warnings'], [warning])
        picture, = report['hooks']['pre-render'][0]['svg-rasterize']['report']['images']
        self.assertEqual((picture['width'], picture['warnings']), (120, [warning['message']]))
        for mode in ('plain', 'rich'):
            rendered, stderr = self.cli('render', self.entry, '-o', self.root / f'{mode}.docx', '--progress', mode)
            self.assertEqual(rendered['warnings'], [warning])
            self.assertEqual(stderr.count('ignored_raster_settings'), 1)

    def test_failed_invocation_never_claims_previous_outputs(self):
        args = ('publish', self.entry, '-o', self.docx, '--quiet')
        success, err = self.cli(*args)
        self.assertEqual((err, success['warnings']), ('', []))
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (self.docx, self.report)}

        @hook.pre_publish('stop')
        def stop(ctx):
            ctx.warn('missing_note', 'no note')
            error = DiagnosticError('bad_width', 'Too wide', field='width')
            error.related = (DiagnosticError('bad_height', 'Too tall', field='height'),)
            raise error

        self.steps.append(stop)
        self.entry.write_text('---\nbuild: {pre-publish: [stop]}\n---\nChanged', encoding='utf8')
        for options in ((), ('--keep-intermediate',)):
            failed, err = self.cli(*args, *options, status=1)
            self.assertEqual((failed['stage'], err), ('PUBLISH', ''))
            self.assertEqual([d['code'] for d in failed['diagnostics']], ['bad_width', 'bad_height'])
            self.assertEqual([w['code'] for w in failed['warnings']], ['missing_note'])
            if options:
                saved, = failed['outputs']
                self.assertEqual(saved['name'], 'Intermediate')
                self.assertTrue(Path(saved['path']).is_file())
            else:
                self.assertEqual(failed['outputs'], [])
            for p, original in before.items():
                self.assertEqual((p.read_bytes(), p.stat().st_mtime_ns), original)

        data, _ = self.cli('render', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual((data['stage'], data['outputs']), ('INIT', []))
        diagnostic, = data['diagnostics']
        self.assertEqual((diagnostic['code'], diagnostic['path']), ('output_exists', str(self.docx)))

    def test_render_conflicts_use_one_diagnostic_for_default_explicit_and_late_destinations(self):
        args = ('render', self.entry, '--quiet')
        result, _ = self.cli(*args)
        target = Path(result['outputs'][0]['path'])
        original = target.read_bytes()

        def race(path, data, **options):
            path.write_bytes(original)
            return atomic_write(path, data, **options)

        for case in ('default', 'explicit', 'concurrent'):
            with self.subTest(case=case):
                if case == 'concurrent':
                    other = target.with_name('other.docx')
                    with patch('typeast.workspace.pipeline.atomic_write', race):
                        failed, _ = self.cli(*args, '-o', other, status=1)
                    self.assertEqual(other.read_bytes(), original)
                else:
                    other = target
                    options = ('-o', target) if case == 'explicit' else ()
                    failed, _ = self.cli(*args, *options, status=1)
                item, = failed['diagnostics']
                self.assertEqual((item['code'], item['field'], item['path']), ('output_exists', 'output', str(other)))
                self.assertEqual(failed['outputs'], [])
                self.assertEqual(target.read_bytes(), original)

    def test_dangling_symlinks_reserve_their_names_for_new_outputs(self):
        for command, suffix in (('parse', '.json'), ('render', '.docx')):
            link = self.root / ('pointer' + suffix)
            target = self.root / ('missing' + suffix)
            try:
                link.symlink_to(target)
            except (NotImplementedError, OSError):
                self.skipTest('Symbolic links unavailable')
            with self.subTest(command=command):
                result, _ = self.cli(command, self.entry, '-o', link, status=1)
                item, = result['diagnostics']
                self.assertEqual((item['code'], item['path'], item['field']), ('output_exists', str(link), 'output'))
                self.assertTrue(link.is_symlink())
                self.assertFalse(target.exists())

    def test_blocked_parent_is_never_treated_as_a_numbered_destination(self):
        blocked = self.root / 'output' / 'intermediate'
        blocked.parent.mkdir()
        blocked.write_bytes(b'not a directory')
        for command in ('parse', 'render', 'publish', 'retain'):
            with self.subTest(command=command):
                name = 'entry.json' if command == 'parse' else 'entry.docx'
                target = blocked / name
                if command == 'retain':
                    target = blocked / self.entry.with_suffix('.docx').name
                    args = ('publish', self.entry, '--keep-intermediate')
                else:
                    args = (command, self.entry, '-o', target)

                def check_name(path, data, **options):
                    self.assertEqual(path, target, 'only an occupied filename permits a numbered retry')
                    return atomic_write(path, data, **options)

                with patch('typeast.workspace.pipeline.atomic_write', check_name):
                    result, _ = self.cli(*args, status=1)
                error, = result['diagnostics']
                self.assertEqual((error['code'], error['path'], error['field']), ('io_error', str(target), 'output'))
                self.assertNotIn('output already exists', error['message'])
                self.assertFalse(result.get('outputs'))
                self.assertEqual(blocked.read_bytes(), b'not a directory')

    def test_native_failure_and_input_cleanup_are_reported_in_order_for_local_and_relocated_inputs(self):
        @input_provider('draft')
        @contextmanager
        def draft(host, selector):
            with TemporaryDirectory() as folder:
                current = host
                if selector == 'copy':
                    for path in (self.entry, self.config):
                        (Path(folder) / path.name).write_bytes(path.read_bytes())
                    current = host.relocate(folder)
                try:
                    yield current.pin('pinned')
                finally:
                    raise OSError('Failed to release the draft')

        @hook.post_parse('data')
        def data(ctx):
            ctx.warn('before_output', 'Keep this warning')
            if invalid_report:
                ctx.report['value'] = {1, 2}

        self.steps.extend([draft, data])
        self.entry.write_text('---\nbuild: {post-parse: [data]}\n---\nText', encoding='utf8')
        for selector in ('local', 'copy'):
            for command, invalid_report in (('render', False), ('publish', False), ('publish', True)):
                with self.subTest(selector=selector, command=command, report=invalid_report):
                    target = self.root / 'new.docx'
                    args = (command, self.entry, '--input', 'draft::' + selector, '-o', target, '--quiet')
                    with patch('typeast.workspace.pipeline.atomic_write', side_effect=PermissionError('No access')):
                        result, _ = self.cli(*args, status=1)
                    primary, cleanup = result['diagnostics']
                    self.assertEqual(result['outputs'], [])
                    self.assertEqual(result['stage'], command.upper())
                    self.assertEqual([w['code'] for w in result['warnings']], ['before_output'])
                    self.assertEqual(primary['code'], 'validation_error' if invalid_report else 'io_error')
                    self.assertIn('Invalid build report' if invalid_report else 'No access', primary['message'])
                    self.assertEqual(primary['input'], {'provider': 'draft', 'identity': 'pinned'})
                    self.assertEqual(cleanup['input'], primary['input'])
                    self.assertEqual((cleanup['stage'], cleanup['extension'], cleanup['code']),
                                     ('input', 'draft', 'io_error'))
                    self.assertIn('Failed to release', cleanup['message'])
                    self.assertEqual(cleanup['path'], self.entry.name if selector == 'copy' else str(self.entry))
                    self.assertFalse(target.exists())

        invalid_report = True
        with self.assertWarnsRegex(UserWarning, 'before_output'), self.assertRaises(ValueError) as encoding:
            publish(self.entry, input='draft::local', output=target)
        self.assertIsInstance(encoding.exception.__cause__, TypeError)

        invalid_report = False
        with patch('typeast.workspace.pipeline.atomic_write', side_effect=PermissionError('No access')):
            with self.assertWarnsRegex(UserWarning, 'before_output'), self.assertRaises(PermissionError) as denied:
                publish(self.entry, input='draft::local', output=target)
            self.assertIsInstance(denied.exception.__cause__, DiagnosticError)
            self.assertEqual(denied.exception.__cause__.stage, 'input')
            err = StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit):
                main(['publish', str(self.entry), '--input', 'draft::local', '-o', str(target), '--quiet'])
        message = err.getvalue()
        self.assertLess(message.index('No access'), message.index('Failed to release'))
        self.assertEqual(message.count('Failed to release'), 1)

    def test_nested_native_failure_keeps_the_inner_role_and_both_provider_cleanups(self):
        @input_provider('edition')
        @contextmanager
        def edition(host, selector):
            try:
                yield host.pin('resolved-' + selector)
            finally:
                raise OSError('Cannot close ' + selector)

        @hook.pre_publish('compare')
        def compare(ctx):
            with patch('typeast.workspace.pipeline.configure_pandoc', side_effect=OSError('Cannot start Pandoc')):
                try:
                    ctx.render_bytes(input='edition::old', role='baseline')
                except OSError:
                    caught.append('native')
                    raise

        caught = []
        self.steps.extend([edition, compare])
        self.entry.write_text('---\nbuild: {pre-publish: [compare]}\n---\nText', encoding='utf8')
        result, _ = self.cli('publish', self.entry, '--input', 'edition::new', '--quiet', status=1)
        self.assertEqual(caught, ['native'])
        first, inner, outer = result['diagnostics']
        self.assertEqual([d['message'] for d in (first, inner, outer)],
                         ['Cannot start Pandoc', 'Cannot close old', 'Cannot close new'])
        self.assertEqual(first['input'], dict(provider='edition', identity='resolved-old', role='baseline'))
        self.assertEqual(inner['input'], first['input'])
        self.assertEqual(outer['input'], dict(provider='edition', identity='resolved-new'))
        self.assertEqual([inner['stage'], outer['stage']], ['input', 'input'])
        self.assertEqual(result['outputs'], [])

    def test_post_publish_failure_keeps_committed_outputs_and_late_warnings(self):
        @hook.post_publish('export')
        def export(ctx):
            copy = ctx.docx.with_name('copy.docx')
            copy.write_bytes(ctx.docx.read_bytes())
            return PostPublishResult('copied', (copy,))

        @hook.post_publish('stop')
        def stop(ctx):
            ctx.warn('review', 'Check manually', field='review')
            raise ValueError('No permission')

        self.steps.extend((export, stop))
        self.entry.write_text('---\nbuild: {post-publish: [export, stop]}\n---\nDocument', encoding='utf8')
        failed, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual(failed['stage'], 'PUBLISH')
        self.assertEqual([Path(item['path']) for item in failed['outputs']],
                         [self.docx, self.report, self.root / 'copy.docx'])
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['status'], 'failed')
        saved, stopped = report['hooks']['post-publish']
        self.assertEqual(saved['export']['outputs'], [str(self.root / 'copy.docx')])
        self.assertEqual(saved['export']['message'], 'copied')
        self.assertEqual(saved['export']['report'], {})
        self.assertEqual(failed['diagnostics'], [stopped['stop']['diagnostic']])
        self.assertEqual(failed['warnings'], report['warnings'])
        warning, = failed['warnings']
        self.assertEqual((warning['code'], warning['stage'], warning['extension']), ('review', 'post-publish', 'stop'))

    def test_numbered_publication_returns_the_committed_pair(self):
        self.docx.write_bytes(b'keep')
        with patch('typeast.workspace.pipeline._replace_published_docx', side_effect=PermissionError('locked')), \
                warnings.catch_warnings():
            warnings.simplefilter('error')
            data, err = self.cli('publish', self.entry, '-o', self.docx, '--quiet')
        self.assertEqual(err, '')
        actual = self.docx.with_stem(self.docx.stem + '-1')
        self.assertEqual(data['outputs'], [dict(name='DOCX', path=str(actual)),
                                           dict(name='Report', path=str(actual.with_suffix('.build.json')))])
        self.assertEqual(self.docx.read_bytes(), b'keep')
        self.assertFalse(self.report.exists())
        warning, = data['warnings']
        self.assertEqual((warning['code'], warning['field'], warning['stage']),
                         ('output_renamed', 'output', 'publish'))
        self.assertEqual((warning['path'], warning['actual_path']), (str(self.docx), str(actual)))
        self.assertEqual(warning['input']['provider'], 'filesystem')
        self.assertEqual(json.loads(actual.with_suffix('.build.json').read_bytes())['warnings'], [warning])

    def test_numbered_copy_skips_any_occupied_document_or_report_in_the_pair(self):
        def alternate(number):
            return self.docx.with_stem(f'{self.docx.stem}-{number}')

        self.docx.write_bytes(b'previous document')
        self.report.write_bytes(b'previous report')
        first = alternate(1).with_suffix('.build.json')
        first.write_bytes(b'report without DOCX')
        alternate(2).write_bytes(b'DOCX without report')
        alternate(3).with_suffix('.build.json').mkdir()
        alternate(4).mkdir()
        with publish_lock(self.docx, workspace=self.root):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet')

        target = alternate(5)
        report = target.with_suffix('.build.json')
        self.assertEqual([Path(item['path']) for item in result['outputs']], [target, report])
        notice, = result['warnings']
        self.assertEqual((notice['code'], notice['actual_path']), ('output_renamed', str(target)))
        self.assertEqual(json.loads(report.read_bytes())['warnings'], [notice])
        self.assertEqual(self.docx.read_bytes(), b'previous document')
        self.assertEqual(self.report.read_bytes(), b'previous report')
        self.assertEqual(first.read_bytes(), b'report without DOCX')
        self.assertEqual(alternate(2).read_bytes(), b'DOCX without report')
        self.assertFalse(alternate(1).exists())
        self.assertFalse(alternate(2).with_suffix('.build.json').exists())
        self.assertFalse(alternate(3).exists())

    def test_numbered_report_race_retries_only_the_pair_and_finishes_the_winning_report(self):
        first = self.docx.with_stem(self.docx.stem + '-1')
        other_report = first.with_suffix('.build.json')
        second = self.docx.with_stem(self.docx.stem + '-2')
        seen = []

        def competing_report(path, data, **options):
            if path == other_report:
                self.assertTrue(first.is_file())
                path.write_bytes(b'concurrent report')
            return atomic_write(path, data, **options)

        @hook.pre_publish('prepare')
        def prepare(ctx):
            seen.append('prepare')
            return ctx.data

        @hook.post_publish('inspect')
        def inspect(ctx):
            seen.append(ctx.docx)
            self.assertEqual(json.loads(ctx.build_report.read_bytes())['status'], 'running')

        self.steps.extend([prepare, inspect])
        self.entry.write_text('---\nbuild: {pre-publish: [prepare], post-publish: [inspect]}\n---\nText', encoding='utf8')
        with publish_lock(self.docx, workspace=self.root), \
                patch('typeast.workspace.pipeline.atomic_write', competing_report):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet')

        self.assertEqual(seen, ['prepare', second])
        self.assertFalse(first.exists())
        self.assertEqual(other_report.read_bytes(), b'concurrent report')
        self.assertEqual([Path(item['path']) for item in result['outputs']],
                         [second, second.with_suffix('.build.json')])
        notice, = result['warnings']
        self.assertEqual(notice['actual_path'], str(second))
        final = json.loads(second.with_suffix('.build.json').read_bytes())
        self.assertEqual((final['status'], final['warnings']), ('completed', [notice]))

    def test_numbered_report_dangling_link_reserves_its_name(self):
        first = self.docx.with_stem(self.docx.stem + '-1')
        link = first.with_suffix('.build.json')
        missing = self.root / 'missing.json'
        try:
            link.symlink_to(missing)
        except (OSError, NotImplementedError):
            self.skipTest('Symbolic links unavailable')
        with publish_lock(self.docx, workspace=self.root):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet')
        self.assertEqual(result['outputs'][0]['path'], str(self.docx.with_stem(self.docx.stem + '-2')))
        self.assertFalse(first.exists())
        self.assertTrue(link.is_symlink())
        self.assertFalse(missing.exists())

    def test_rename_survives_post_publish_and_is_visible_once_in_each_report(self):
        initial = []

        @hook.post_publish('review')
        def review(ctx):
            initial.append(json.loads(ctx.build_report.read_bytes()))
            ctx.warn('check', 'Check the published document')

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        with publish_lock(self.docx, workspace=self.root) as held, warnings.catch_warnings():
            self.assertTrue(held)
            warnings.simplefilter('error')
            result, err = self.cli('publish', self.entry, '-o', self.docx, '--progress', 'plain')
        self.assertEqual(err.count('output_renamed'), 1)
        self.assertEqual([w['code'] for w in result['warnings']], ['output_renamed', 'check'])
        first, = initial
        self.assertEqual(first['status'], 'running')
        self.assertEqual(first['warnings'], result['warnings'][:1])
        final = json.loads(Path(result['outputs'][1]['path']).read_bytes())
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(final['warnings'], result['warnings'])

    def test_quiet_text_only_surfaces_the_rename_and_keeps_other_warnings_in_the_report(self):
        @hook.post_parse('review')
        def review(ctx):
            ctx.warn('source_note', 'Review the section')

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-parse: [review]}\n---\nBody', encoding='utf8')
        out, err = StringIO(), StringIO()
        with publish_lock(self.docx, workspace=self.root), redirect_stdout(out), redirect_stderr(err):
            main(['publish', str(self.entry), '-o', str(self.docx), '--quiet'])
        actual = self.docx.with_stem(self.docx.stem + '-1')
        self.assertEqual(out.getvalue().strip(), f'DOCX: {actual}')
        self.assertEqual(err.getvalue().count('output_renamed'), 1)
        self.assertNotIn('source_note', err.getvalue())
        report = json.loads(actual.with_suffix('.build.json').read_bytes())
        self.assertEqual([w['code'] for w in report['warnings']], ['source_note', 'output_renamed'])

    def test_numbered_report_rollback_does_not_announce_a_renamed_file(self):
        alternate = self.docx.with_stem(self.docx.stem + '-1')

        def fail_report(path, data, **options):
            if path == alternate.with_suffix('.build.json'):
                raise PermissionError(13, 'locked')
            return atomic_write(path, data, **options)

        with publish_lock(self.docx, workspace=self.root), \
                patch('typeast.workspace.pipeline.atomic_write', fail_report):
            result, err = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual((result['outputs'], result['warnings'], err), ([], [], ''))
        self.assertFalse(alternate.exists())
        self.assertEqual(result['diagnostics'][0]['path'], str(alternate.with_suffix('.build.json')))

    def test_report_rewrite_error_follows_hook_diagnostics_and_names_the_report(self):
        @hook.post_publish('review')
        def review(ctx):
            ctx.warn('incomplete', 'Review is incomplete')
            if fail_hook:
                primary = DiagnosticError('bad_width', 'Too wide', field='width')
                primary.related = (DiagnosticError('bad_height', 'Too tall'),)
                raise primary

        def locked(path, data, **kwargs):
            if path == self.report and json.loads(data)['status'] != 'running':
                raise PermissionError('report locked')
            return atomic_write(path, data, **kwargs)

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        for fail_hook in (True, False):
            with self.subTest(fail_hook=fail_hook), patch('typeast.workspace.pipeline.atomic_write', locked):
                result, err = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
                self.assertEqual(err, '')
                self.assertEqual([item['path'] for item in result['outputs']], [str(self.docx), str(self.report)])
                self.assertEqual([item['code'] for item in result['warnings']], ['incomplete'])
                self.assertEqual(json.loads(self.report.read_bytes())['status'], 'running')
                *earlier, last = result['diagnostics']
                self.assertEqual([item['code'] for item in earlier], ['bad_width', 'bad_height'] if fail_hook else [])
                for item in earlier:
                    self.assertEqual((item['stage'], item['extension'], item['path']),
                                     ('post-publish', 'review', str(self.docx)))
                self.assertEqual((last['code'], last['path'], last['stage']),
                                 ('io_error', str(self.report), 'publish'))
                self.assertIn('report locked', last['message'])
                self.assertEqual(last['input']['provider'], 'filesystem')

        # The progress sink can fail before the hook's own diagnostic boundary.
        def disconnected(events, message):
            if message == 'Post-publish: review':
                raise BrokenPipeError('progress stream closed')

        with patch('typeast.workspace.pipeline.atomic_write', locked), \
                patch('typeast.workspace.cli._BuildEvents.__call__', disconnected):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        original, secondary = result['diagnostics']
        self.assertEqual((original['code'], original['message']), ('io_error', 'progress stream closed'))
        self.assertEqual((secondary['field'], secondary['path']), ('build_report', str(self.report)))
        self.assertEqual([item['name'] for item in result['outputs']], ['DOCX', 'Report'])

    def test_invalid_post_publish_utf8_preserves_the_original_exception(self):
        primary = DiagnosticError('review_failed', 'Review failed')

        @hook.post_publish('review')
        def review(ctx):
            # This statistic cannot be encoded as UTF-8. Keep the hook failure first.
            ctx.report['filename'] = 'file-\udcff'
            raise primary

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            publish(self.entry, output=self.docx)
        self.assertIs(caught.exception, primary)
        self.assertEqual((primary.code, primary.stage, primary.extension), ('review_failed', 'post-publish', 'review'))
        error, = primary.related
        self.assertEqual((error.code, error.stage, error.extension, error.field),
                         ('validation_error', 'post-publish', 'review', 'report.filename'))
        self.assertIn('UTF-8', error.hint)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['hooks']['post-publish'][0]['review']['report'], {})

    def test_final_report_encoding_failure_preserves_the_original_exception(self):
        primary = DiagnosticError('review_failed', 'Review failed')

        @hook.post_publish('review')
        def review(ctx):
            raise primary

        def encode(report):
            if report['status'] == 'failed':
                raise ValueError('cannot encode final report')
            return json.dumps(report).encode('utf-8')

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        with (patch('typeast.workspace.pipeline._report_bytes', encode),
              self.assertRaises(DiagnosticError) as caught):
            publish(self.entry, output=self.docx)
        self.assertIs(caught.exception, primary)
        error, = primary.related
        self.assertEqual((error.code, error.stage, error.path), ('validation_error', 'publish', str(self.report)))
        self.assertIn('UTF-8', error.hint)
        self.assertEqual(json.loads(self.report.read_bytes())['status'], 'running')

    @unittest.skipUnless(os.name == 'nt', 'Windows read-only replacement rules')
    def test_failed_read_only_restore_does_not_turn_into_a_numbered_success(self):
        publish(self.entry, output=self.docx)
        document, report = self.docx.read_bytes(), self.report.read_bytes()
        self.assertFalse(self.docx.stat().st_mode & stat.S_IWRITE)
        chmod = Path.chmod

        def fail_replace(path, data, **options):
            if path == self.docx:
                raise PermissionError('cannot replace document')
            return atomic_write(path, data, **options)

        def fail_restore(path, mode, **options):
            if path == self.docx and not mode & stat.S_IWRITE:
                raise PermissionError('cannot restore attributes')
            return chmod(path, mode, **options)

        with patch('typeast.workspace.pipeline.atomic_write', fail_replace), patch.object(Path, 'chmod', fail_restore):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)

        self.assertEqual((result['outputs'], result['warnings']), ([], []))
        primary, rollback = result['diagnostics']
        self.assertEqual((primary['code'], primary['field']), ('io_error', 'output'))
        self.assertIn('cannot replace document', primary['message'])
        self.assertEqual(rollback['code'], 'output_rollback_failed')
        self.assertIn('read-only', rollback['message'])
        self.assertIn('cannot restore attributes', rollback['message'])
        for item in (primary, rollback):
            self.assertEqual((item['stage'], item['path']), ('publish', str(self.docx)))
        self.assertEqual((self.docx.read_bytes(), self.report.read_bytes()), (document, report))
        self.assertFalse(self.docx.with_stem(self.docx.stem + '-1').exists())

    def test_failed_restore_keeps_the_report_error_then_rollback_then_input_cleanup(self):
        @input_provider('edition')
        @contextmanager
        def edition(host, selector):
            try:
                yield host.pin('v1')
            finally:
                raise OSError('cleanup failed')

        self.steps.append(edition)
        self.docx.write_bytes(b'previous')
        self.report.write_bytes(b'previous report')

        def fail_both(path, data, **options):
            if path == self.report:
                raise OSError('cannot write report')
            if path == self.docx and data == b'previous':
                raise PermissionError('cannot restore document')
            return atomic_write(path, data, **options)

        with patch('typeast.workspace.pipeline.atomic_write', fail_both):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--input', 'edition::v1', '--quiet', status=1)
        self.assertEqual((result['outputs'], result['warnings']), ([], []))
        primary, rollback, cleanup = result['diagnostics']
        self.assertEqual((primary['code'], primary['stage'], primary['field'], primary['path']),
                         ('io_error', 'publish', 'build_report', str(self.report)))
        self.assertIn('cannot write report', primary['message'])
        self.assertEqual((rollback['code'], rollback['stage'], rollback['field'], rollback['path']),
                         ('output_rollback_failed', 'publish', 'output', str(self.docx)))
        self.assertIn('cannot restore document', rollback['message'])
        self.assertIn('may not match', rollback['message'])
        self.assertEqual((cleanup['stage'], cleanup['extension']), ('input', 'edition'))
        for item in result['diagnostics']:
            self.assertEqual(item['input'], {'provider': 'edition', 'identity': 'v1'})
        self.assertTrue(self.docx.read_bytes().startswith(b'PK'))
        self.assertEqual(self.report.read_bytes(), b'previous report')

    def test_failed_numbered_rollback_stops_retry_and_does_not_claim_a_publication(self):
        first = self.docx.with_stem(self.docx.stem + '-1')
        second = self.docx.with_stem(self.docx.stem + '-2')
        report = first.with_suffix('.build.json')
        unlink = Path.unlink

        def fail_removal(path, *args, **options):
            if path == first:
                raise PermissionError('cannot remove unpaired file')
            return unlink(path, *args, **options)

        def race(path, data, **options):
            if path == report:
                path.write_bytes(b'other report')
                raise FileExistsError('competing report')
            return atomic_write(path, data, **options)

        with publish_lock(self.docx, workspace=self.root), patch.object(Path, 'unlink', fail_removal), \
                patch('typeast.workspace.pipeline.atomic_write', race):
            result, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual((result['outputs'], result['warnings']), ([], []))
        primary, rollback = result['diagnostics']
        self.assertEqual((primary['field'], primary['path']), ('build_report', str(report)))
        self.assertIn('competing report', primary['message'])
        self.assertEqual((rollback['code'], rollback['path']), ('output_rollback_failed', str(first)))
        self.assertIn('cannot remove unpaired file', rollback['message'])
        self.assertTrue(first.is_file())
        self.assertEqual(report.read_bytes(), b'other report')
        self.assertFalse(second.exists())

    def test_rollback_failure_preserves_native_error_and_its_cause(self):
        self.docx.write_bytes(b'old')
        original = PermissionError('report locked')
        cause = OSError('native lock')

        def fail_both(path, data, **options):
            if path == self.report:
                raise original from cause
            if data == b'old':
                raise PermissionError('restore locked')
            return atomic_write(path, data, **options)

        with patch('typeast.workspace.pipeline.atomic_write', fail_both), \
                self.assertRaises(PermissionError) as caught:
            publish(self.entry, output=self.docx)
        self.assertIs(caught.exception, original)
        self.assertIs(caught.exception.__cause__, cause)

    def test_report_rollback_exposes_no_output(self):
        def fail_report(path, *args, **kwargs):
            if path == self.report:
                raise PermissionError(13, 'report locked', str(path))
            return atomic_write(path, *args, **kwargs)

        self.docx.write_bytes(b'previous')
        self.report.write_bytes(b'{}')
        with patch('typeast.workspace.pipeline.atomic_write', side_effect=fail_report):
            data, _ = self.cli('publish', self.entry, '-o', self.docx, '--quiet', status=1)
        self.assertEqual((data['stage'], data['outputs']), ('PUBLISH', []))
        self.assertEqual(self.docx.read_bytes(), b'previous')
        self.assertEqual(self.report.read_bytes(), b'{}')
        error, = data['diagnostics']
        self.assertEqual((error['code'], error['path']), ('io_error', str(self.report)))

    def test_unused_override_waits_for_rule_selection(self):
        @renderer.transform('Div.absent', name='missing')
        def absent(ctx):
            self.fail('this rule cannot match')

        self.steps.append(absent)
        options = (self.entry, '--set', 'params.transform.missing.tone=soft')
        plan, _ = self.cli('inspect', 'pipeline', *options)
        self.assertEqual(plan['warnings'], [])
        final, _ = self.cli('inspect', 'pipeline', *options, '--final')
        result, _ = self.cli('publish', *options, '-o', self.docx, '--quiet')
        self.assertEqual(result['warnings'], final['warnings'])
        self.assertEqual(result['warnings'], json.loads(self.report.read_bytes())['warnings'])
        warning, = final['warnings']
        self.assertEqual((warning['code'], warning['field']), ('unused_override', 'params.transform.missing'))

    def test_warning_survives_later_parse_error_on_every_surface(self):
        @hook.post_parse('checks')
        def checks(ctx):
            ctx.warn('unused', 'Unused value', hint='Remove it')
            error = DiagnosticError('bad_field', 'Missing value')
            error.related = (DiagnosticError('extra', 'Unexpected value'),)
            raise error

        self.steps.append(checks)
        self.entry.write_text('---\nbuild: {post-parse: [checks]}\n---\nHello', encoding='utf8')
        for command in [('parse',), ('inspect', 'pipeline'), ('render',), ('publish',)]:
            with self.subTest(command=command):
                result, _ = self.cli(*command, self.entry, status=1)
                self.assertEqual([w['code'] for w in result['warnings']], ['unused'])
                self.assertEqual([d['code'] for d in result['diagnostics']], ['bad_field', 'extra'])
                for item in result['diagnostics']:
                    self.assertEqual((item['path'], item['stage'], item['extension']),
                                     (str(self.entry), 'post-parse', 'checks'))
                if command[0] in ('render', 'publish'):
                    self.assertEqual((result['stage'], result['outputs']), ('PARSE', []))

    def test_relocated_defer_warning_keeps_child_and_nested_input_role(self):
        roots = []

        @input_provider('draft')
        @contextmanager
        def draft(original, selector):
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                roots.append(root)
                (root / self.config.name).write_bytes(self.config.read_bytes())
                (root / self.entry.name).write_text('[Child](part.md){.compose}', encoding='utf8')
                (root / 'part.md').write_text('::: {#child .scope}\n\nChild\n\n:::', encoding='utf8')
                yield original.relocate(root).pin('revision')

        @renderer.transform('Div.scope', name='child')
        def child(ctx):
            ctx.defer(lambda: ctx.warn('note', 'Check child', hint=f'See {roots[-1] / "part.md"}'))

        @hook.pre_publish('compare')
        def compare(ctx):
            ctx.render_bytes(input='draft::v1', role='baseline')
            return ctx.data

        self.steps.extend([draft, child, compare])
        self.entry.write_text('---\nbuild: {pre-publish: [compare]}\n---\nLive', encoding='utf8')
        plan, _ = self.cli('inspect', 'pipeline', self.entry, '--final', '--input', 'draft::v1')
        expected, = plan['warnings']
        self.assertEqual(expected['path'], 'part.md')
        self.assertEqual(expected['hint'], 'See part.md')
        self.assertEqual(expected['origin']['id'], 'child')
        self.assertEqual(expected['stage'], 'defer')
        self.assertEqual(expected['input'], dict(provider='draft', identity='revision'))
        expected['input']['role'] = 'baseline'
        data, err = self.cli('publish', self.entry, '-o', self.docx)
        self.assertEqual(data['warnings'], [expected])
        self.assertEqual(json.loads(self.report.read_bytes())['warnings'], [expected])
        self.assertEqual(len(data['outputs']), 2)
        for root in roots:
            self.assertFalse(root.exists())
            self.assertNotIn(root.name, err)
            self.assertNotIn(root.name, str(data))

    def test_bad_warning_arguments_fail_at_the_extension_boundary(self):
        @hook.post_parse('broken')
        def broken(ctx):
            ctx.warn('note', 'A message', hint=object())

        self.steps.append(broken)
        self.entry.write_text('---\nbuild: {post-parse: [broken]}\n---\nHello', encoding='utf8')
        data, _ = self.cli('publish', self.entry, '--quiet', status=1)
        error, = data['diagnostics']
        self.assertEqual((error['stage'], error['code'], error['extension']), ('post-parse', 'extension_failed', 'broken'))
        self.assertIn('hint', error['message'])
        self.assertEqual(data['warnings'], [])
        self.assertEqual(data['outputs'], [])
