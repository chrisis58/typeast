"""Build progress is independent of document output and script-friendly stdout."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast import ProgressEvent
from typeast.engine import DiagnosticError
from typeast.workspace import publish, render
from typeast.workspace.cli import main
from typeast.workspace.progress import ConsoleProgress


class Terminal(StringIO):
    def isatty(self):
        return True


class Observer:
    def __init__(self):
        self.messages = []
        self.events = []

    def __call__(self, message):
        self.messages.append(message)

    def on_progress_event(self, event):
        self.events.append(event)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / 'entry.md'
        self.source.write_text('Hello', encoding='utf-8')
        (self.root / 'pyproject.toml').write_text('[tool.typeast]\nsource-root = "."\n', encoding='utf-8')
        # Rich may retain a reference to os.environ. Restore only these keys,
        # since clearing the entire mapping can lose empty Git variables on Windows.
        for key, value in {'TERM': 'xterm-256color', 'NO_COLOR': '1', 'COLUMNS': '100'}.items():
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ[key])
            else:
                self.addCleanup(os.environ.pop, key, None)
            os.environ[key] = value

    def test_rich_header_shows_the_explicit_template(self):
        _, err = self.cli('publish', str(self.source), '-o', str(self.root / 'result.docx'), '--progress', 'rich')
        self.assertIn('entry.md', err)

    def cli(self, *args, failure=False, stdout_tty=False, stderr_tty=False):
        out = Terminal() if stdout_tty else StringIO()
        err = Terminal() if stderr_tty else StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if failure:
                with self.assertRaises(SystemExit) as raised:
                    main(list(args))
                self.assertEqual(raised.exception.code, 1)
            else:
                main(list(args))
        return out.getvalue(), err.getvalue()

    def composed(self):
        self.source.write_text('---\nbuild:\n  post-parse: [blank-compact, blank-compact]\n'
                               '  pre-render: [svg-rasterize]\n---\n'
                               '[First](a.md){.compose}\n\n[Second](b.md){.compose}\n', encoding='utf-8')
        for name in ('a.md', 'b.md'):
            (self.root / name).write_text('![Image](pic.svg)\n', encoding='utf-8')
        (self.root / 'pic.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12">'
                                           '<rect width="10" height="10"/></svg>', encoding='utf-8')

    def test_structured_progress_is_opt_in_and_counts_unique_images(self):
        self.composed()
        obs = Observer()
        result = publish(self.source, progress=obs)
        self.assertTrue(obs.messages)
        self.assertTrue(all(isinstance(msg, str) for msg in obs.messages))
        self.assertTrue(all(isinstance(event, ProgressEvent) for event in obs.events))
        self.assertEqual([e.name for e in obs.events if e.kind == 'stage'],
                         ['INIT', 'LOAD', 'PARSE', 'RENDER', 'PUBLISH'])
        self.assertEqual([e.path for e in obs.events if e.kind == 'output'],
                         [result, result.with_suffix('.build.json')])
        self.assertEqual([(e.current, e.total) for e in obs.events if e.name == 'SVG'], [(0, 1), (1, 1)])
        self.assertEqual([(e.current, e.total) for e in obs.events if e.name == 'Renderers'],
                         [(0, 3), (1, 3), (2, 3), (3, 3)])
        completed = [e for e in obs.events if e.kind == 'hook' and e.status == 'completed']
        self.assertEqual([e.name for e in completed], ['blank-compact', 'blank-compact', 'svg-rasterize'])
        self.assertTrue(all(e.elapsed >= 0 for e in completed))

    def test_render_without_hooks_ends_each_stage_once(self):
        obs = Observer()
        render(self.source, progress=obs)
        self.assertEqual([(e.kind, e.name) for e in obs.events if e.kind.startswith('stage')],
                         [(kind, name) for name in ('INIT', 'LOAD', 'PARSE', 'RENDER')
                          for kind in ('stage', 'stage-end')])

    def test_rich_uses_the_reported_elapsed_time_even_on_failure(self):
        for status in ('completed', 'failed'):
            stream = StringIO()
            progress = ConsoleProgress(stream=stream, mode='rich')
            progress.on_progress_event(ProgressEvent('stage-end', 'INIT', status='completed', elapsed=2.18))
            progress.on_progress_event(ProgressEvent('stage', 'PUBLISH'))
            progress.on_progress_event(ProgressEvent('stage-end', 'PUBLISH', status=status, elapsed=90))
            progress.on_progress_event(ProgressEvent('build', 'publish', status=status, elapsed=92.18))
            progress.display.finish(failed=status == 'failed')
            result = 'failed' if status == 'failed' else 'succeeded'
            self.assertIn(f'Build {result} in 92.2s', stream.getvalue())
            self.assertIn('2.2s', stream.getvalue())
            self.assertIn('90.0s', stream.getvalue())

    def test_live_rich_shows_the_result_only_in_the_summary(self):
        for command in ('publish', 'render'):
            for mode in ('auto', 'rich'):
                with self.subTest(command=command, mode=mode):
                    target = self.root / f'{command}-{mode}.docx'
                    out, err = self.cli(command, str(self.source), '-o', str(target),
                                        '--progress', mode, stdout_tty=True, stderr_tty=True)
                    self.assertEqual(out, '')
                    self.assertIn('Build succeeded', err)
                    self.assertIn(target.name, err)
                    self.assertEqual(target.with_suffix('.build.json').name in err, command == 'publish')

    def test_rich_keeps_the_stdout_path_when_either_stream_is_redirected(self):
        for command in ('publish', 'render'):
            for redirected in ('stdout', 'stderr'):
                with self.subTest(command=command, redirected=redirected):
                    target = self.root / f'{command}-{redirected}.docx'
                    # Redirecting stderr requires explicit Rich mode to get a static summary.
                    mode = 'rich' if redirected == 'stderr' else 'auto'
                    out, err = self.cli(command, str(self.source), '-o', str(target), '--progress', mode,
                                        stdout_tty=redirected != 'stdout', stderr_tty=redirected != 'stderr')
                    self.assertEqual(out, f'DOCX: {target}\n')
                    self.assertIn('Build succeeded', err)

    def test_plain_and_quiet_keep_the_stdout_path_on_terminals(self):
        for command in ('publish', 'render'):
            for flags in (('--progress', 'plain'), ('--progress', 'rich', '--quiet')):
                with self.subTest(command=command, flags=flags):
                    target = self.root / f'{command}-{flags[-1]}.docx'
                    out, err = self.cli(command, str(self.source), '-o', str(target), *flags,
                                        stdout_tty=True, stderr_tty=True)
                    self.assertEqual(out, f'DOCX: {target}\n')
                    if '--quiet' in flags:
                        self.assertEqual(err, '')
                    else:
                        self.assertIn('Load entry template', err)

    def test_static_rich_publish_keeps_stdout_clean(self):
        self.composed()
        target = self.root / 'published.docx'
        out, err = self.cli('publish', str(self.source), '-o', str(target), '--progress', 'rich')
        self.assertEqual(out, f'DOCX: {target}\n')
        self.assertNotIn('\x1b', err)
        for label in ('INIT', 'LOAD', 'PARSE', 'RENDER', 'PUBLISH', '3 templates', '3/3 Renderers',
                      '1/1 SVG', 'Build succeeded', 'published.docx', 'published.build.json'):
            self.assertIn(label, err)
        self.assertEqual(err.count('post-parse / blank-compact'), 2)
        self.assertNotIn('VERIFY', err)

    def test_render_modes_and_string_callback(self):
        messages = []
        render(self.source, output=self.root / 'callback.docx', progress=messages.append)
        self.assertTrue(messages)
        self.assertTrue(all(isinstance(message, str) for message in messages))
        for name, options in [('auto', []), ('rich', ['--progress', 'rich']),
                              ('quiet', ['--progress', 'rich', '--quiet'])]:
            target = self.root / f'{name}.docx'
            out, err = self.cli('render', str(self.source), '-o', str(target), *options)
            self.assertEqual(out, f'DOCX: {target}\n')
            self.assertNotIn('PUBLISH', err)
            if name == 'auto':
                self.assertIn('Load entry template', err)
                self.assertNotIn('Build succeeded', err)
            elif name == 'rich':
                self.assertIn('Build succeeded', err)
                self.assertNotIn('.build.json', err)
            else:
                self.assertEqual(err, '')

    def test_failed_hook_and_cycle_hint(self):
        self.composed()
        (self.root / 'pic.svg').write_text('<broken/>', encoding='utf-8')
        obs = Observer()
        with self.assertRaisesRegex(ValueError, 'expected an SVG'):
            publish(self.source, progress=obs)
        self.assertEqual([(e.kind, e.name) for e in obs.events if e.status == 'failed'],
                         [('hook', 'svg-rasterize'), ('stage-end', 'RENDER')])
        self.assertFalse(any(e.kind == 'output' for e in obs.events))
        (self.root / 'a.md').write_text('[Entry](entry.md){.compose}', encoding='utf-8')
        out, err = self.cli('publish', str(self.source), '--progress', 'rich', failure=True)
        self.assertEqual(out, '')
        for label in ('Build failed', 'template_cycle', 'a.md', 'entry.md', 'Hint', 'Circular template reference'):
            self.assertIn(label, err)
        _, err = self.cli('publish', str(self.source), '--quiet', failure=True)
        self.assertIn('Error: ', err)
        self.assertNotIn('Build failed', err)

    def test_word_wait_hint_in_plain_and_live_progress_does_not_interrupt_the_build(self):
        for mode, message in [('plain', 'Word: open the document'),
                              ('rich', '[post-publish export-pdf] INFO: Word: export the PDF')]:
            with self.subTest(mode=mode):
                stream = StringIO()
                progress = ConsoleProgress(mode=mode, stream=stream)
                progress(message)
                self.assertNotIn('TEMP/TMP', stream.getvalue())
                if mode == 'plain':
                    progress.updated -= 16
                    with patch.object(progress._stop, 'wait', side_effect=[False, True]):
                        progress._heartbeat()
                else:
                    progress.display.updated -= 16
                    progress.display.console.print(progress.display.frame())
                for part in ('Waiting', 'dialog', 'TEMP/TMP', message):
                    self.assertIn(part, stream.getvalue())

    def test_plain_word_error_includes_recovery_hint_even_when_quiet(self):
        stream = StringIO()
        progress = ConsoleProgress(quiet=True, stream=stream)
        progress.error(DiagnosticError('word_automation_failed', 'Cannot open file', field='word.open',
                                       hint='Check TEMP and TMP.'))
        self.assertIn('Error: Cannot open file', stream.getvalue())
        self.assertIn('Hint: Check TEMP and TMP.', stream.getvalue())

    def test_terminal_refresh_and_cleanup_on_failure(self):
        stream = Terminal()
        os.environ['COLUMNS'] = '46'
        with self.assertRaises(ValueError), ConsoleProgress(stream=stream) as progress:
            progress.on_progress_event(ProgressEvent('stage', 'RENDER'))
            progress.on_progress_event(ProgressEvent('work', 'Renderers', current=1, total=3))
            progress('Word [red]field[/red]')
            progress.display.live.refresh()
            progress.on_progress_event(ProgressEvent('warning', 'Warning [link]'))
            raise ValueError('failed')
        self.assertFalse(progress.display.live.is_started)
        text = stream.getvalue()
        self.assertIn('1/3 Renderers', text)
        self.assertIn('Word [red]field[/red]', text)
        self.assertIn('Warning [link]', text)
        self.assertIn('Build failed', text)
        self.assertNotRegex(text, r'\x1b\[[0-9;]*m')

    def test_color_bar_leaves_the_active_file_visible(self):
        stream = Terminal()
        os.environ.pop('NO_COLOR')
        with ConsoleProgress(stream=stream) as progress:
            progress.on_progress_event(ProgressEvent('stage', 'RENDER'))
            progress.on_progress_event(ProgressEvent('hook', 'svg-rasterize', queue='pre-render'))
            progress.on_progress_event(ProgressEvent('work', 'SVG', current=3, total=8,
                                                     path=Path('plots/figure-04.svg')))
            progress.display.live.refresh()
            progress.on_progress_event(ProgressEvent('work', 'SVG', current=8, total=8))
            progress.on_progress_event(ProgressEvent('hook', 'svg-rasterize', queue='pre-render',
                                                     status='completed', elapsed=0.1))
        text = stream.getvalue()
        self.assertIn('3/8 SVG', text)
        self.assertIn('figure-04.svg', text)
        self.assertIn('8/8 SVG', text)

    def test_plain_overrides_terminal_detection(self):
        stream = Terminal()
        with ConsoleProgress(stream=stream, mode='plain') as progress:
            progress('plain message')
        self.assertRegex(stream.getvalue(), r'^\[\s*\d+\.\ds\] plain message\n$')
