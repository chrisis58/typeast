'''Diagnostics from one build, across the CLI, callbacks, inspection and reports.'''
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings

from typeast import DiagnosticError, PostPublishResult, hook, input_provider, parser, renderer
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
        data = json.loads(out.getvalue())
        self.assertEqual(data['schema_version'], 3)
        self.assertEqual(data['ok'], status == 0)
        self.assertEqual(bool(data['diagnostics']), bool(status))
        return data, err.getvalue()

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
        self.assertEqual(failed['diagnostics'], [report['post_publish'][-1]['diagnostic']])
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
        with publish_lock(self.docx, workspace=self.root), \
                patch('typeast.workspace.pipeline.os.replace', side_effect=PermissionError(13, 'locked')):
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

    def test_report_encoding_failure_preserves_the_original_exception(self):
        primary = DiagnosticError('review_failed', 'Review failed')

        @hook.post_publish('review')
        def review(ctx):
            # A surrogate-escaped filename passes the JSON check but cannot be written as UTF-8.
            ctx.report['filename'] = 'file-\udcff'
            raise primary

        self.steps.append(review)
        self.entry.write_text('---\nbuild: {post-publish: [review]}\n---\nBody', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            publish(self.entry, output=self.docx)
        self.assertIs(caught.exception, primary)
        self.assertEqual((primary.code, primary.stage, primary.extension), ('review_failed', 'post-publish', 'review'))
        error, = primary.related
        self.assertEqual((error.code, error.stage, error.path), ('validation_error', 'publish', str(self.report)))
        self.assertIn('UTF-8', error.hint)
        self.assertEqual(json.loads(self.report.read_bytes())['status'], 'running')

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
