"""The published path and report are shared by all post-publish actions."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from importlib.metadata import version
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Barrier, Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from docx import Document

from typeast import (
    DiagnosticError, PostParseContext, PostPublishContext, PostPublishResult, PostRenderContext,
    PreParseContext, PrePublishContext, PreRenderContext, hook, renderer,
)
from typeast.workspace.cli import main
from typeast.workspace import WorkspaceEngine, parse, publish, render, render_bytes
from typeast.workspace.pipeline import _make_read_only, atomic_write


class PublishLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / 'pyproject.toml').write_text(
            '[tool.typeast]\n'
            'source-root = "."\n'
            'output-dir = "output"\n'
            'plugins = [{ factory = "sample::plugin" }]\n', encoding='utf-8')
        self.source = self.root / 'entry.md'
        self.output = self.root / 'output' / 'entry.docx'

    def write_template(self, text):
        self.source.write_text(f'---\n{text}\n---\n# Chapter\n', encoding='utf-8')

    def install(self, *handlers):
        return patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options:
                     SimpleNamespace(install=lambda engine: engine.register(*handlers)))

    def assert_report_order(self, report):
        keys = list(report)
        self.assertEqual(report['schema_version'], 3)
        self.assertTrue({'post_publish', 'word_export', 'word_toc_update', 'word_navigation'}.isdisjoint(keys))
        self.assertEqual(report['input'], {'provider': 'filesystem', 'identity': None})
        self.assertEqual(report['typeast_version'], version('typeast'))
        summary = ['status', 'schema_version', 'typeast_version', 'source', 'output', 'build_profile',
                   'elapsed_seconds', 'generated_utc',
                   'bytes', 'output_read_only', 'stage_timings_seconds']
        self.assertEqual(keys[:len(summary)], summary)
        for queue in report['hooks'].values():
            for step in queue:
                call, = step.values()
                self.assertEqual(list(call)[:2], ['status', 'elapsed_seconds'])
        self.assertEqual(keys[-5:], ['timings_seconds', 'style_sets', 'parsers', 'hooks', 'renderer'])

    def test_clean_skips_publication_in_another_process(self):
        self.write_template('build: {post-publish: [pause]}')

        @hook.post_publish('pause')
        def pause(ctx):
            other = self.output.with_name('unrelated.docx')
            other.write_bytes(b'other')
            preview = self.output.parent / 'previews' / 'entry.pdf'
            preview.parent.mkdir()
            preview.write_bytes(b'pdf')
            result = subprocess.run([sys.executable, '-I', '-m', 'typeast', 'clean',
                                     '--config', str(self.root / 'pyproject.toml')],
                                    capture_output=True, timeout=30, check=True)
            self.assertIn(b'Skipped cleanup', result.stderr)
            self.assertTrue(other.exists())
            self.assertTrue(preview.exists())
            self.assertTrue(ctx.docx.exists())
            self.assertTrue(ctx.build_report.exists())

        with self.install(pause):
            publish(self.source, skip_hooks={'git-review'})

    def test_invalid_plugin_report_preserves_previous_publication(self):
        self.write_template('build: {post-render: [bad-report]}')

        @hook.post_render('bad-report')
        def bad_report(ctx):
            ctx.report['bad'] = {'nested': self.source}
            return ctx.data

        self.output.parent.mkdir()
        self.output.write_bytes(b'previous')
        report = self.output.with_suffix('.build.json')
        report.write_bytes(b'{}')
        with self.install(bad_report), self.assertRaisesRegex(ValueError, 'Invalid build report'):
            publish(self.source, skip_hooks={'git-review'})
        self.assertEqual(self.output.read_bytes(), b'previous')
        self.assertEqual(report.read_bytes(), b'{}')

    def test_initial_report_failure_undoes_document_replacement(self):
        self.write_template('build: {read-only: true}')
        report = self.output.with_suffix('.build.json')

        def fail_report(path, data, **options):
            if path == report:
                raise PermissionError('report locked')
            return atomic_write(path, data, **options)

        progress = Mock()
        with self.install(), patch('typeast.workspace.pipeline.atomic_write', side_effect=fail_report):
            with self.assertRaisesRegex(PermissionError, 'report locked'):
                publish(self.source, skip_hooks={'git-review'}, progress=progress)
            events = [call.args[0] for call in progress.on_progress_event.call_args_list]
            self.assertFalse(any(e.kind == 'build' for e in events))
            self.assertEqual((events[-1].kind, events[-1].name, events[-1].status), ('stage-end', 'PUBLISH', 'failed'))
            self.assertFalse(self.output.exists())
            self.output.write_bytes(b'previous')
            mode = self.output.stat().st_mode
            report.write_bytes(b'{}')
            with self.assertRaisesRegex(PermissionError, 'report locked'):
                publish(self.source, skip_hooks={'git-review'})
            self.assertEqual(self.output.read_bytes(), b'previous')
            self.assertEqual(self.output.stat().st_mode, mode)
            self.assertEqual(report.read_bytes(), b'{}')
            self.assertFalse(self.output.with_stem('entry-1').exists())

    def test_profile_queue_uses_actual_paths_after_locked_output_fallback(self):
        self.write_template('build: {post-publish: [unused]}\n'
                            'profiles: {review: {build: {pre-publish: [close-output], '
                            'post-publish: [inspect, open-output]}}}')
        self.output.parent.mkdir()
        self.output.write_bytes(b'old')
        seen = []

        @hook.post_publish('unused')
        def unused(ctx):
            self.fail('Profile must replace the default queue')

        @hook.post_publish('inspect')
        def inspect(ctx):
            seen.append(ctx)
            self.assertTrue(ctx.docx.is_file())
            recorded = json.loads(ctx.build_report.read_text(encoding='utf-8'))
            self.assertEqual(Path(recorded['output']), ctx.docx)
            return PostPublishResult('Inspection passed')

        def locked(path, data, **options):
            if path == self.output:
                raise PermissionError('simulated file lock')
            return atomic_write(path, data, **options)

        with self.install(unused, inspect), patch('typeast.workspace.pipeline.atomic_write', side_effect=locked), \
                patch('typeast.workspace.open_output.close_open') as closer, \
                patch('typeast.workspace.open_output.open_path') as opener, \
                self.assertWarnsRegex(UserWarning, 'output_renamed'):
            result = publish(self.source, profile='review', skip_hooks={'git-review'})
        closer.assert_called_once_with(self.output)
        self.assertEqual(result, self.output.with_name('entry-1.docx'))
        self.assertEqual(self.output.read_bytes(), b'old')
        context, = seen
        self.assertEqual(context.docx, result)
        self.assertEqual(context.build_report, result.with_suffix('.build.json'))
        self.assertEqual(context.profile, 'review')
        self.assertEqual(context.workspace, self.root)
        opener.assert_called_once_with(result)
        report = json.loads(context.build_report.read_text(encoding='utf-8'))
        first, second = report['hooks']['post-publish']
        self.assertEqual(list(first), ['inspect'])
        self.assertEqual(first['inspect']['outputs'], [])
        self.assertEqual(first['inspect']['message'], 'Inspection passed')
        self.assertEqual(second['open-output']['outputs'], [])
        self.assertEqual(second['open-output']['message'], 'Requested to open the published DOCX')

    def test_publish_keeps_post_render_docx_only_when_requested(self):
        self.write_template('build: {post-render: [layout], pre-publish: [seal]}\n'
                            'profiles: {draft: {build: {output-subdir: preview, output-filename: Named}}}')

        def append_paragraph(data, text):
            doc = Document(BytesIO(data))
            doc.add_paragraph(text)
            output = BytesIO()
            doc.save(output)
            return output.getvalue()

        @hook.post_render('layout')
        def layout(ctx):
            return append_paragraph(ctx.data, 'Render stage')

        @hook.pre_publish('seal')
        def seal(ctx):
            return append_paragraph(ctx.data, 'Publish stage')

        with self.install(layout, seal):
            default = publish(self.source, profile='draft', skip_hooks={'git-review'})
            self.assertFalse((self.output.parent / 'intermediate').exists())
            default_report = json.loads(default.with_suffix('.build.json').read_text(encoding='utf-8'))
            self.assert_report_order(default_report)
            self.assertNotIn('intermediate_output', default_report)

            existing = self.output.parent / 'intermediate' / 'Named.docx'
            existing.parent.mkdir()
            existing.write_bytes(b'previous intermediate')
            final = self.root / 'manual.docx'
            with redirect_stdout(StringIO()) as stdout:
                main(['publish', str(self.source), '--profile', 'draft', '-o', str(final),
                      '--keep-intermediate', '--skip-hook', 'git-review', '--quiet'])
            self.assertIn(f'DOCX: {final}', stdout.getvalue())

        report = json.loads(final.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assert_report_order(report)
        retained = Path(report['intermediate_output'])
        self.assertEqual(retained, existing.with_stem('Named-1'))
        self.assertEqual(existing.read_bytes(), b'previous intermediate')
        self.assertEqual([p.text for p in Document(retained).paragraphs], ['Chapter', 'Render stage'])
        self.assertEqual([p.text for p in Document(final).paragraphs], ['Chapter', 'Render stage', 'Publish stage'])
        self.assertFalse(retained.with_suffix('.build.json').exists())

    def test_interactive_profile_appends_close_after_entry_steps(self):
        profiles = {'interactive': {'build': {
            'pre-publish-append': ['close-output'], 'post-publish': ['open-output']}}}
        (self.root / 'defaults.yml').write_text(json.dumps({'profiles': profiles}), encoding='utf-8')
        workspace = self.root / 'pyproject.toml'
        with workspace.open('a', encoding='utf-8') as stream:
            stream.write('defaults = "defaults.yml"\n')
        self.write_template('build: {post-render: [], pre-publish: [entry-check]}')
        events = []

        @hook.pre_publish('entry-check')
        def entry_check(ctx):
            events.append('entry-check')
            return ctx.data

        with self.install(entry_check), patch('typeast.workspace.open_output.close_open',
                side_effect=lambda *args: events.append('close-output')), patch(
                'typeast.workspace.open_output.open_path', side_effect=lambda path: events.append('open-output')):
            publish(self.source, profile='interactive', skip_hooks={'git-review'})
        self.assertEqual(events, ['entry-check', 'close-output', 'open-output'])

    def test_kept_intermediate_survives_failed_pre_publish_and_avoids_final_path(self):
        self.write_template('build: {pre-publish: [reject]}')
        final = self.output.parent / 'intermediate' / 'entry.docx'

        @hook.pre_publish('reject')
        def reject(ctx):
            raise RuntimeError('pre-publish failed')

        with self.install(reject), self.assertRaisesRegex(DiagnosticError, 'pre-publish failed'):
            publish(self.source, output=final, skip_hooks={'git-review'}, keep_intermediate=True)

        self.assertFalse(final.exists())
        self.assertEqual(Document(final.with_stem('entry-1')).paragraphs[0].text, 'Chapter')

    def test_stage_clock_partitions_parse_render_and_publication(self):
        self.write_template('classes: [timed]\nbuild: {post-parse: [parse-step], pre-render: [prepare], '
                            'post-render: [finish], pre-publish: [write-step]}')
        clock = 100.0

        @hook.post_parse('parse-step')
        def parse_step(ctx):
            nonlocal clock
            clock += 2

        @hook.pre_render('prepare')
        def prepare(ctx):
            nonlocal clock
            clock += 3

        @renderer.transform('.timed', name='timed', when='leave')
        def timed(ctx):
            nonlocal clock
            clock += 4
            return None

        @hook.post_render('finish')
        def finish(ctx):
            nonlocal clock
            clock += 5
            return ctx.data

        @hook.pre_publish('write-step')
        def write_step(ctx):
            nonlocal clock
            clock += 6
            return ctx.data

        progress = Mock()
        with (self.install(parse_step, prepare, timed, finish, write_step),
              patch('typeast.workspace.pipeline.perf_counter', lambda: clock),
              patch('typeast.engine.execution.perf_counter', lambda: clock)):
            path = publish(self.source, progress=progress)
        report = json.loads(path.with_suffix('.build.json').read_bytes())
        durations = dict(INIT=0, LOAD=0, PARSE=2, RENDER=12, PUBLISH=6)
        self.assertEqual(report['stage_timings_seconds'], durations)
        self.assertEqual(report['elapsed_seconds'], sum(durations.values()))
        self.assertEqual(report['timings_seconds']['Parse document'], 2)
        self.assertEqual(report['timings_seconds']['Render document'], 7)
        self.assertEqual(report['timings_seconds']['Post-render: finish'], 5)
        self.assertEqual(report['hooks']['pre-render'][0]['prepare']['elapsed_seconds'], 3)
        events = [call.args[0] for call in progress.on_progress_event.call_args_list]
        self.assertEqual([(e.name, e.elapsed) for e in events if e.kind == 'stage-end'], list(durations.items()))
        self.assertLess(next(i for i, e in enumerate(events) if e.name == 'RENDER'),
                        next(i for i, e in enumerate(events) if e.name == 'prepare'))

    def test_report_and_progress_include_the_entire_post_publish_queue(self):
        self.write_template('build: {post-publish: [check-links, check-links]}')
        calls = []
        clock = 100.0

        @hook.post_publish('check-links')
        def check_links(ctx):
            nonlocal clock
            calls.append(json.loads(ctx.build_report.read_bytes()))
            clock += len(calls) * 2
            ctx.report.update(word_navigation='passed', links=3)

        progress = Mock()
        with (self.install(check_links), patch('typeast.workspace.pipeline.perf_counter', lambda: clock),
              patch('typeast.engine.execution.perf_counter', lambda: clock)):
            path = publish(self.source, progress=progress)
        self.assertEqual([snapshot['status'] for snapshot in calls], ['running', 'running'])
        self.assertTrue(all('post-publish' not in snapshot['hooks'] for snapshot in calls))
        report = json.loads(path.with_suffix('.build.json').read_bytes())
        self.assert_report_order(calls[0])
        self.assert_report_order(report)
        self.assertEqual(list(report), list(calls[0]))
        self.assertEqual((report['status'], report['elapsed_seconds']), ('completed', 6))
        self.assertEqual(calls[0]['stage_timings_seconds']['PUBLISH'], 0)
        self.assertEqual(report['stage_timings_seconds']['PUBLISH'], 6)
        self.assertEqual(report['timings_seconds']['Post-publish: check-links'], 6)
        records = report['hooks']['post-publish']
        self.assertEqual([step['check-links']['elapsed_seconds'] for step in records], [2, 4])
        self.assertEqual(list(records[0]['check-links']['report']), ['word_navigation', 'links'])
        self.assertTrue(all({'message', 'outputs'}.isdisjoint(step['check-links']) for step in records))
        self.assertIn('Complete in 6.0s', progress.call_args.args[0])
        event = progress.on_progress_event.call_args.args[0]
        self.assertEqual((event.kind, event.status, event.elapsed), ('build', 'completed', 6))

    def test_word_update_reports_each_refresh_and_never_infers_other_checks(self):
        self.write_template('build: {pre-publish: [word-update, word-update]}')
        results = [{'status': 'passed', 'pagination': 'passed', 'indices': 1, 'pages': 10},
                   {'status': 'passed', 'pagination': 'passed', 'indices': 0, 'pages': 11}]
        updates = iter(results)

        def update(data, **kwargs):
            return data, next(updates)

        with (self.install(), patch('typeast.workspace.word.update_with_word', update),
              patch('typeast.workspace.word.index_results', side_effect=AssertionError('extra DOCX scan'))):
            output = publish(self.source)
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        self.assert_report_order(report)
        records = [row['word-update'] for row in report['hooks']['pre-publish']]
        self.assertEqual([r['report'] for r in records], results)
        self.assertTrue(all(r['status'] == 'completed' for r in records))

    def test_result_and_plugin_data_do_not_overwrite_each_other(self):
        self.write_template('build: {post-publish: [deliver, deliver]}')
        results = iter(['first', 'second'])

        @hook.post_publish('deliver')
        def deliver(ctx):
            name = next(results)
            ctx.report.update(message='custom', outputs=[name], status='untouched')
            return PostPublishResult(name, (ctx.docx.with_suffix('.' + name),))

        with self.install(deliver):
            path = publish(self.source)
        report = json.loads(path.with_suffix('.build.json').read_bytes())
        self.assert_report_order(report)
        calls = [item['deliver'] for item in report['hooks']['post-publish']]
        self.assertEqual([call['message'] for call in calls], ['first', 'second'])
        for call in calls:
            name = call['message']
            self.assertEqual(call['status'], 'completed')
            self.assertEqual(call['outputs'], [str(path.with_suffix('.' + name))])
            self.assertEqual(call['report'], {'message': 'custom', 'outputs': [name], 'status': 'untouched'})

    def test_navigation_is_only_plugin_data_even_when_a_check_is_interrupted(self):
        self.write_template('build: {post-publish: [check-links]}')

        @hook.post_publish('check-links')
        def no_targets(ctx):
            ctx.report['word_navigation'] = 'not-applicable'

        @hook.post_publish('check-links')
        def interrupted(ctx):
            ctx.report['word_navigation'] = 'passed'
            raise RuntimeError('check interrupted')

        with self.install(no_targets):
            output = publish(self.source)
        report = output.with_suffix('.build.json')
        data = json.loads(report.read_bytes())
        self.assertNotIn('word_navigation', data)
        check = data['hooks']['post-publish'][0]['check-links']
        self.assertEqual(check['report']['word_navigation'], 'not-applicable')
        with self.install(interrupted), self.assertRaisesRegex(DiagnosticError, 'check interrupted'):
            publish(self.source)
        data = json.loads(report.read_bytes())
        self.assertNotIn('word_navigation', data)
        check = data['hooks']['post-publish'][0]['check-links']
        self.assertEqual((check['status'], check['report']['word_navigation']), ('failed', 'passed'))

    def test_failed_post_publish_includes_partial_time_and_explicit_navigation_failure(self):
        self.write_template('build: {post-publish: [links, bookmarks, open-output]}')
        clock = 10

        @hook.post_publish('links')
        def links(ctx):
            nonlocal clock
            clock += 1
            ctx.report['word_navigation'] = 'passed'

        @hook.post_publish('bookmarks')
        def bookmarks(ctx):
            nonlocal clock
            clock += 3
            ctx.report['word_navigation'] = 'failed'
            raise ValueError('missing bookmark')

        progress = Mock()
        with (self.install(links, bookmarks), patch('typeast.workspace.pipeline.perf_counter', lambda: clock),
              patch('typeast.engine.execution.perf_counter', lambda: clock),
              self.assertRaisesRegex(DiagnosticError, 'missing bookmark')):
            publish(self.source, progress=progress)
        report = json.loads(self.output.with_suffix('.build.json').read_bytes())
        self.assert_report_order(report)
        self.assertEqual((report['status'], report['elapsed_seconds']), ('failed', 4))
        first, second = report['hooks']['post-publish']
        self.assertEqual(first['links']['report']['word_navigation'], 'passed')
        self.assertEqual(second['bookmarks']['report']['word_navigation'], 'failed')
        self.assertEqual(second['bookmarks']['diagnostic']['message'], 'missing bookmark')
        self.assertEqual(report['stage_timings_seconds']['PUBLISH'], 4)
        self.assertEqual(report['timings_seconds']['Post-publish: links'], 1)
        self.assertEqual(report['timings_seconds']['Post-publish: bookmarks'], 3)
        self.assertNotIn('Post-publish: open-output', report['timings_seconds'])
        event = progress.on_progress_event.call_args.args[0]
        self.assertEqual((event.kind, event.status, event.elapsed), ('build', 'failed', 4))

    def test_post_publish_check_chooses_its_own_outputs(self):
        self.write_template('build: {post-publish: [check-headings]}')

        @hook.post_publish('check-headings')
        def check_headings(ctx):
            document = Document(ctx.docx)
            headings = [p.text for p in document.paragraphs if p.style.name.startswith('Heading')]
            if not headings:
                raise ValueError('Missing headings')
            index = ctx.docx.with_suffix('.headings.txt')
            index.write_text('\n'.join(headings), encoding='utf-8')
            ctx.report['headings'] = len(headings)
            return PostPublishResult('Headings checked', (index,))

        with self.install(check_headings):
            output = publish(self.source)
        index = output.with_suffix('.headings.txt')
        self.assertEqual(index.read_text(encoding='utf-8'), 'Chapter')
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        action = report['hooks']['post-publish'][0]['check-headings']
        self.assertEqual(action['outputs'], [str(index)])
        self.assertEqual(action['message'], 'Headings checked')
        self.assertEqual(action['report'], {'headings': 1})
        self.assertEqual(set(output.parent.iterdir()), {output, index, output.with_suffix('.build.json')})

    def test_concurrent_publications_keep_each_document_with_its_report(self):
        self.write_template('build: {post-publish: [pause]}')
        second = self.root / 'second.md'
        second.write_text('# Second\n', encoding='utf-8')
        entered, release = Event(), Event()

        @hook.post_publish('pause')
        def pause(ctx):
            entered.set()
            self.assertTrue(release.wait(20))
            self.assertEqual(Document(ctx.docx).paragraphs[0].text, 'Chapter')
            return PostPublishResult('Read the first document')

        with self.install(pause), ThreadPoolExecutor(2) as pool:
            first = pool.submit(publish, self.source, output=self.output, skip_hooks={'git-review'})
            try:
                self.assertTrue(entered.wait(15))
                with self.assertWarnsRegex(UserWarning, 'output_renamed.*publishing'):
                    other = pool.submit(publish, second, output=self.output, skip_hooks={'git-review'}).result(15)
            finally:
                release.set()
            original = first.result(15)
        self.assertEqual(original, self.output)
        self.assertEqual(other, self.output.with_stem('entry-1'))
        for path, source, heading in ((original, 'entry.md', 'Chapter'), (other, 'second.md', 'Second')):
            report = json.loads(path.with_suffix('.build.json').read_text(encoding='utf-8'))
            self.assertEqual(report['source'], source)
            self.assertEqual(report['output'], str(path))
            self.assertEqual(Document(path).paragraphs[0].text, heading)

    def test_failed_intermediate_write_can_be_retried_at_same_path(self):
        self.write_template('build: {}')
        output = self.root / 'unfinished.docx'

        def failing_file(**kwargs):
            stream = NamedTemporaryFile(**kwargs)
            write = stream.write
            def write_partial(data):
                write(data[:32])
                raise OSError('simulated partial write')
            stream.write = write_partial
            return stream

        with self.install(), patch('typeast.workspace.pipeline.NamedTemporaryFile', side_effect=failing_file):
            with self.assertRaisesRegex(OSError, 'simulated partial write'):
                render(self.source, output=output)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.glob('*.tmp')), [])
        with self.install():
            self.assertEqual(render(self.source, output=output), output)
        self.assertEqual(Document(output).paragraphs[0].text, 'Chapter')

    def test_publish_read_only_failure_preserves_previous_document_and_report(self):
        self.write_template('build: {}')
        with self.install():
            original = publish(self.source, skip_hooks={'git-review'})
        report = original.with_suffix('.build.json')
        previous = (original.read_bytes(), report.read_bytes(), original.stat().st_mode)
        self.source.write_text('# Revised chapter\n', encoding='utf-8')

        def fail_read_only(path):
            _make_read_only(path)
            raise PermissionError('simulated file mode failure')

        with self.install(), patch('typeast.workspace.pipeline._make_read_only', side_effect=fail_read_only):
            with self.assertRaisesRegex(PermissionError, 'simulated file mode failure'):
                publish(self.source, skip_hooks={'git-review'})
        self.assertEqual((original.read_bytes(), report.read_bytes(), original.stat().st_mode), previous)
        self.assertEqual(list(original.parent.glob('*.docx')), [original])
        self.assertEqual(list(original.parent.glob('*.tmp')), [])

    def test_render_can_retry_same_path_after_read_only_failure(self):
        self.write_template('build: {}')
        output = self.root / 'unfinished.docx'
        with self.install(), patch('typeast.workspace.pipeline._make_read_only',
                                   side_effect=PermissionError('simulated file mode failure')):
            with self.assertRaisesRegex(PermissionError, 'simulated file mode failure'):
                render(self.source, output=output)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.glob('*.tmp')), [])
        with self.install():
            self.assertEqual(render(self.source, output=output), output)
        self.assertEqual(Document(output).paragraphs[0].text, 'Chapter')
        self.assertFalse(output.stat().st_mode & stat.S_IWRITE)

    def test_concurrent_render_never_overwrites_the_winning_document(self):
        self.write_template('build: {}')
        second = self.root / 'second.md'
        second.write_text('# Second\n', encoding='utf-8')
        output = self.root / 'intermediate.docx'
        ready = Barrier(2)
        operation = 'rename' if os.name == 'nt' else 'link'
        install_file = getattr(os, operation)

        def race(temporary, destination):
            if destination == output:
                ready.wait(15)
            return install_file(temporary, destination)

        with self.install(), patch(f'typeast.workspace.pipeline.os.{operation}', side_effect=race), ThreadPoolExecutor(2) as pool:
            attempts = [(pool.submit(render, entry, output=output), heading)
                        for entry, heading in ((self.source, 'Chapter'), (second, 'Second'))]
            winners = [heading for job, heading in attempts if job.exception(20) is None]
        self.assertEqual(len(winners), 1, {heading: job.exception() for job, heading in attempts})
        self.assertEqual(Document(output).paragraphs[0].text, winners[0])
        self.assertEqual(list(self.root.glob('*.tmp')), [])
        loser, = (job.exception() for job, _ in attempts if job.exception() is not None)
        self.assertIsInstance(loser, FileExistsError)

    def test_post_publish_failure_stops_queue_and_keeps_published_files(self):
        self.write_template('build: {post-publish: [reject, open-output]}')

        @hook.post_publish('reject')
        def reject(ctx):
            self.assertTrue(ctx.docx.exists())
            self.assertTrue(ctx.build_report.exists())
            ctx.report['checked'] = 2
            raise ValueError('invalid document')

        with self.install(reject), patch('typeast.workspace.open_output.open_path') as opener:
            with self.assertRaisesRegex(DiagnosticError, 'invalid document'):
                publish(self.source, skip_hooks={'git-review'})
        opener.assert_not_called()
        self.assertTrue(self.output.is_file())
        report = json.loads(self.output.with_suffix('.build.json').read_text(encoding='utf-8'))
        failed, = report['hooks']['post-publish']
        self.assertNotIn('post_publish', report)
        detail = failed['reject']['diagnostic']
        self.assertEqual((detail['stage'], detail['extension'], detail['path']),
                         ('post-publish', 'reject', str(self.output)))

        self.assertGreaterEqual(failed['reject']['elapsed_seconds'], 0)
        self.assertEqual(failed['reject']['status'], 'failed')
        self.assertEqual(failed['reject']['error'], 'invalid document')
        self.assertEqual(failed['reject']['report'], {'checked': 2})

    def test_invalid_post_publish_stats_do_not_corrupt_report(self):
        self.write_template('build: {post-publish: [invalid-stats]}')

        @hook.post_publish('invalid-stats')
        def invalid(ctx):
            ctx.report['value'] = float('nan')

        with self.install(invalid), self.assertRaisesRegex(DiagnosticError, 'invalid-stats'):
            publish(self.source, skip_hooks={'git-review'})
        report = json.loads(self.output.with_suffix('.build.json').read_text(encoding='utf-8'))
        failed, = report['hooks']['post-publish']
        self.assertEqual(failed['invalid-stats']['status'], 'failed')
        self.assertEqual(failed['invalid-stats']['report'], {})
        self.assertEqual(failed['invalid-stats']['diagnostic']['field'], 'report.value')

    def test_output_observer_error_does_not_mask_invalid_post_publish_stats(self):
        self.write_template('build: {post-publish: [export]}')
        index = self.output.with_suffix('.txt')
        events = []

        @hook.post_publish('export')
        def export(ctx):
            index.write_text('done', encoding='utf8')
            ctx.report['counter'] = float('nan')
            return PostPublishResult('Saved', (index,))

        def observe(event):
            if event.kind == 'hook' and event.name == 'export':
                events.append(event.status)
            if event.kind == 'output' and event.path == index:
                events.append('output')
                raise BrokenPipeError('observer disconnected')

        progress = Mock()
        progress.on_progress_event.side_effect = observe
        with self.install(export), self.assertRaises(DiagnosticError) as caught:
            publish(self.source, progress=progress)
        self.assertEqual(events, ['running', 'failed', 'output'])
        primary = caught.exception
        self.assertEqual((primary.code, primary.field), ('validation_error', 'report.counter'))
        secondary, = primary.related
        self.assertEqual((secondary.code, secondary.path), ('io_error', str(index)))
        self.assertEqual(secondary.input, primary.input)
        report = json.loads(self.output.with_suffix('.build.json').read_bytes())
        call = report['hooks']['post-publish'][0]['export']
        self.assertEqual((call['outputs'], call['diagnostic']), ([str(index)], primary.as_dict()))

    def test_parse_rejects_custom_hooks_in_the_wrong_queues(self):
        @hook.post_render('edit-docx')
        def edit_docx(ctx):
            self.fail('Parse only validates DOCX hooks')

        @hook.pre_publish('seal-docx')
        def seal_docx(ctx):
            self.fail('Parse only validates DOCX hooks')

        @hook.post_publish('inspect-docx')
        def inspect_docx(ctx):
            self.fail('Parse only validates publication hooks')

        for queue, name, expected in (
            ('post-render', 'seal-docx', 'pre-publish'),
            ('pre-publish', 'edit-docx', 'post-render'),
            ('pre-render', 'inspect-docx', 'post-publish'),
            ('post-publish', 'inspect-docx', None),
        ):
            with self.subTest(queue=queue, name=name), self.install(edit_docx, seal_docx, inspect_docx):
                self.write_template(f'build: {{{queue}: [{name}]}}')
                if expected is None:
                    self.assertIn('blocks', parse(self.source))
                else:
                    with self.assertRaisesRegex(ValueError, rf"{name!r} belongs in build[.]{expected}"):
                        parse(self.source)

    def test_invalid_mixed_batch_does_not_register_any_handlers(self):
        @renderer.transform('.new-transform', name='new-transform', when='leave')
        def new_transform(ctx):
            return None

        @hook.post_publish('test-report')
        def report(ctx):
            return None

        @hook.pre_render('blank-compact')
        def duplicate(ctx):
            self.fail('Must not replace the built-in hook')

        engine = WorkspaceEngine(self.root, self.source, {})
        with self.assertRaisesRegex(ValueError, "duplicate lifecycle hook 'blank-compact'"):
            engine.register(new_transform, report, duplicate)
        # Both declarations can still be registered after the failed batch.
        engine.register(new_transform, report)

    def test_all_build_commands_resolve_queue_declarations_before_source_hooks(self):
        @hook.pre_parse('start')
        def start(ctx):
            self.fail('source hooks must wait for a valid configuration')

        for field, names, code in (('pre-render', 'start', 'invalid_queue'),
                                   ('pre-publish', '[absent]', 'unknown_hook'),
                                   ('post-publish', '[absent]', 'unknown_hook')):
            self.write_template(f'build: {{pre-parse: [start], {field}: {names}}}')
            for run in (parse, render, publish):
                progress = Mock()
                with (self.subTest(command=run.__name__, field=field), self.install(start),
                      self.assertRaises(DiagnosticError) as caught):
                    run(self.source, progress=progress)
                self.assertEqual((caught.exception.code, caught.exception.field), (code, f'build.{field}'))
                events = [call.args[0] for call in progress.on_progress_event.call_args_list]
                self.assertEqual([(e.name, e.status) for e in events if e.kind == 'stage-end'],
                                 [('INIT', 'completed'), ('LOAD', 'failed')])
        self.assertFalse(self.output.parent.exists())

    def test_all_build_commands_reject_invalid_post_parse_parameters_before_pre_render(self):
        self.write_template('build: {post-parse: [invalid], pre-render: [repair]}')

        @hook.post_parse('invalid')
        def invalid(ctx):
            ctx.ast['meta']['docx'] = {'undeclared': True}

        @hook.pre_render('repair')
        def repair(ctx):
            self.fail('a later stage must not be needed to fix an invalid PARSE result')

        with self.install(invalid, repair):
            for run in (parse, render, render_bytes, publish):
                progress = Mock()
                with self.subTest(command=run.__name__), self.assertRaises(DiagnosticError) as caught:
                    run(self.source, progress=progress)
                self.assertEqual(caught.exception.field, 'docx.undeclared')
                events = [call.args[0] for call in progress.on_progress_event.call_args_list]
                self.assertEqual([(e.name, e.status) for e in events if e.kind == 'stage-end'],
                                 [('INIT', 'completed'), ('LOAD', 'completed'), ('PARSE', 'failed')])
        self.assertFalse(self.output.parent.exists())

    def test_commands_stop_at_their_pipeline_boundaries(self):
        self.write_template('classes: [trace-render]\n'
                            'build:\n'
                            '  pre-parse: [trace-source]\n'
                            '  post-parse: [trace-ast]\n'
                            '  pre-render: [trace-prepare]\n'
                            '  post-render: [trace-docx]\n'
                            '  pre-publish: [trace-publish, git-review, word-update]\n'
                            '  post-publish: [trace-report]')
        calls = []

        @hook.pre_parse('trace-source')
        def source_step(ctx):
            self.assertIsInstance(ctx, PreParseContext)
            self.assertFalse(hasattr(ctx, "engine"))
            calls.append('pre-parse')
            return ctx.template

        @hook.post_parse('trace-ast')
        def parse_step(ctx):
            self.assertIsInstance(ctx, PostParseContext)
            self.assertFalse(hasattr(ctx, "engine"))
            self.assertTrue(ctx.ast['blocks'])
            calls.append('post-parse')

        @hook.pre_render('trace-prepare')
        def prepare_step(ctx):
            self.assertIsInstance(ctx, PreRenderContext)
            self.assertFalse(hasattr(ctx, "engine"))
            self.assertTrue(ctx.ast['blocks'])
            calls.append('pre-render')

        @renderer.transform('.trace-render', name='trace-render', when='leave')
        def render_part(ctx):
            calls.append('render')
            return None

        @hook.post_render('trace-docx')
        def docx_step(ctx):
            self.assertIsInstance(ctx, PostRenderContext)
            self.assertFalse(hasattr(ctx, "engine"))
            calls.append('post-render')
            return ctx.data

        @hook.pre_publish('trace-publish')
        def publish_step(ctx):
            self.assertIsInstance(ctx, PrePublishContext)
            self.assertFalse(hasattr(ctx, "engine"))
            self.assertFalse(self.output.exists())
            calls.append('pre-publish')
            return ctx.data

        @hook.post_publish('trace-report')
        def report_step(ctx):
            self.assertIsInstance(ctx, PostPublishContext)
            self.assertFalse(hasattr(ctx, "engine"))
            self.assertTrue(ctx.docx.is_file())
            self.assertTrue(ctx.build_report.is_file())
            calls.append('post-publish')

        def find_base(*args):
            calls.append('git-review')
            return None

        def update_word(data, **kwargs):
            calls.append('word-update')
            return data, {'status': 'passed'}

        def through(progress, last):
            phases = ['INIT', 'LOAD', 'PARSE', 'RENDER', 'PUBLISH']
            expected = phases[:phases.index(last) + 1]
            events = [call.args[0] for call in progress.on_progress_event.call_args_list]
            self.assertEqual([e.name for e in events if e.kind == 'stage'], expected)
            self.assertEqual([(e.name, e.status) for e in events if e.kind == 'stage-end'],
                             [(phase, 'completed') for phase in expected])
            progress.reset_mock()

        progress = Mock()
        parsed = ['pre-parse', 'post-parse']
        rendered = parsed + ['pre-render', 'render', 'post-render']
        raw = self.root / 'intermediate.docx'
        with self.install(source_step, parse_step, prepare_step, render_part,
                          docx_step, publish_step, report_step), \
                patch('typeast.builtins.hooks.git_review.default_base', side_effect=find_base) as git, \
                patch('typeast.workspace.word.update_with_word', side_effect=update_word) as word:
            with patch('typeast.workspace.pipeline.writing_outputs', side_effect=AssertionError('output lock')):
                tree = parse(self.source, progress=progress)
                self.assertTrue(tree['blocks'])
            through(progress, 'PARSE')
            self.assertEqual(calls, parsed)
            self.assertFalse(raw.exists())
            self.assertFalse(self.output.parent.exists())
            calls.clear()
            self.assertEqual(render(self.source, output=raw, progress=progress), raw)
            through(progress, 'RENDER')
            self.assertEqual(calls, rendered)
            self.assertTrue(raw.is_file())
            self.assertFalse(raw.with_suffix('.build.json').exists())
            self.assertFalse(self.output.parent.exists())
            git.assert_not_called()
            word.assert_not_called()
            calls.clear()
            self.assertEqual(publish(self.source, progress=progress), self.output)
            through(progress, 'PUBLISH')
            self.assertEqual(calls, rendered + ['pre-publish', 'git-review', 'word-update', 'post-publish'])
        git.assert_called_once()
        word.assert_called_once()

    def test_invalid_post_render_never_reaches_memory_file_or_publication(self):
        self.write_template('build: {post-render: [corrupt]}')

        @hook.post_render('corrupt')
        def corrupt(ctx):
            return b'not a zip'

        with self.install(corrupt):
            for action in (render_bytes, render, publish):
                with self.subTest(action=action):
                    with self.assertRaises(DiagnosticError) as caught:
                        action(self.source)
                    error = caught.exception
                    self.assertEqual((error.code, error.stage, error.extension, error.path),
                                     ('invalid_docx', 'post-render', 'corrupt', str(self.source)))
        self.assertFalse(self.output.parent.exists())

    def test_incomplete_zip_cannot_replace_a_valid_publication_or_report(self):
        self.write_template('title: Original')
        with self.install():
            publish(self.source)
        files = [self.output, self.output.with_suffix('.build.json')]
        original = [p.read_bytes() for p in files]
        self.assertTrue(Document(self.output).paragraphs)
        for stage, decorator in [('post-render', hook.post_render), ('pre-publish', hook.pre_publish)]:
            @decorator('truncate')
            def truncate(ctx):
                data = BytesIO()
                with ZipFile(BytesIO(ctx.data)) as source, ZipFile(data, 'w') as archive:
                    archive.writestr('word/document.xml', source.read('word/document.xml'))
                return data.getvalue()

            @decorator('unreachable')
            def unreachable(ctx):
                self.fail('invalid output reached the next consumer')

            self.write_template(f'build: {{{stage}: [truncate, unreachable]}}')
            with self.subTest(stage=stage), self.install(truncate, unreachable):
                with self.assertRaises(DiagnosticError) as caught:
                    publish(self.source)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension, error.field),
                                 ('invalid_docx', stage, 'truncate', '[Content_Types].xml'))
                self.assertEqual([p.read_bytes() for p in files], original)

    def test_post_render_pre_and_post_publish_preserve_innermost_diagnostics(self):
        for stage, decorator in [('post-render', hook.post_render), ('pre-publish', hook.pre_publish),
                                 ('post-publish', hook.post_publish)]:
            @decorator('explode')
            def explode(ctx):
                raise KeyError('missing')

            self.write_template(f'build: {{{stage}: [explode]}}')
            with self.subTest(stage=stage), self.install(explode):
                with self.assertRaises(DiagnosticError) as caught:
                    publish(self.source)
                error = caught.exception
                path = self.output if stage == 'post-publish' else self.source
                self.assertEqual((error.code, error.stage, error.extension, error.path),
                                 ('extension_failed', stage, 'explode', str(path)))
                self.assertIsInstance(error.__cause__, KeyError)
                self.assertEqual(self.output.exists(), stage == 'post-publish')

    def test_word_session_preserves_the_failing_callback_and_closes_on_error(self):
        @hook.pre_publish('bad-action', requires_word=True)
        def action(ctx):
            return b'cannot reopen'

        @hook.pre_publish('later', requires_word=True)
        def later(ctx):
            self.fail('Word must not consume a broken replacement')

        @hook.pre_publish('paginate', requires_word=True, layout=True)
        def paginate(ctx):
            def fail(data, document):
                raise OSError('resource unavailable')
            return fail

        for queue, code in [(['bad-action', 'later'], 'invalid_docx'), (['paginate'], 'io_error')]:
            self.write_template(f'build: {{pre-publish: {queue}}}')
            word = Mock()
            document = word.Documents.Open.return_value
            document.TablesOfContents.Count = document.TablesOfFigures.Count = 0

            def close(save):
                self.assertTrue(Path(word.Documents.Open.call_args.args[0]).is_file())

            document.Close.side_effect = close
            pythoncom = Mock()
            client = SimpleNamespace(DispatchEx=Mock(return_value=word))
            modules = {'pythoncom': pythoncom, 'win32com': SimpleNamespace(client=client), 'win32com.client': client}
            with (self.subTest(queue=queue), self.install(action, later, paginate), patch.dict(sys.modules, modules),
                  patch('typeast.workspace.word.os', SimpleNamespace(name='nt')),
                  patch('typeast.workspace.word.update_story_fields')):
                with self.assertRaises(DiagnosticError) as caught:
                    publish(self.source)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension), (code, 'pre-publish', queue[0]))
                if code == 'io_error':
                    self.assertIsInstance(error.__cause__, OSError)
                self.assertFalse(self.output.exists())
                word.Documents.Open.assert_called_once()
                document.Close.assert_called_once_with(False)
                word.Quit.assert_called_once_with()
                pythoncom.CoUninitialize.assert_called_once_with()
                self.assertFalse(Path(word.Documents.Open.call_args.args[0]).parent.exists())

    @unittest.skipUnless(os.environ.get('TYPEAST_TEST_WORD') == '1', 'Requires Windows desktop Word')
    def test_desktop_word_releases_the_file_before_reporting_invalid_docx(self):
        @hook.pre_publish('invalid', requires_word=True)
        def invalid(ctx):
            return b'not a document'

        @hook.pre_publish('later', requires_word=True)
        def later(ctx):
            self.fail('invalid replacement reached another action')

        with self.install(invalid, later):
            self.write_template('title: First')
            publish(self.source)
            files = [self.output, self.output.with_suffix('.build.json')]
            previous = [p.read_bytes() for p in files]
            self.write_template('build: {pre-publish: [invalid, later]}')
            with self.assertRaises(DiagnosticError) as caught:
                publish(self.source)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('invalid_docx', 'pre-publish', 'invalid'))
        self.assertEqual([p.read_bytes() for p in files], previous)

    def test_pagination_checks_changed_bytes_and_keeps_options(self):
        @hook.pre_publish('paginate', requires_word=True, layout=True)
        def paginate(ctx):
            def fix(data, document):
                return b'broken document'
            fix.accepts_loaded_docx = True
            fix.page_number_verification = True
            fix.max_layout_changes = 2
            return fix

        def update(data, *, pagination, **kwargs):
            self.assertTrue(pagination.accepts_loaded_docx)
            self.assertTrue(pagination.page_number_verification)
            self.assertEqual(pagination.max_layout_changes, 2)
            return pagination(data, object()), {}

        self.write_template('build: {pre-publish: [paginate]}')
        with self.install(paginate), patch('typeast.workspace.word.update_with_word', update):
            with self.assertRaises(DiagnosticError) as caught:
                publish(self.source)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('invalid_docx', 'pre-publish', 'paginate'))
        self.assertFalse(self.output.exists())
