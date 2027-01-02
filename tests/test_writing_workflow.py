from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch


from typeast.workspace.cli import main
from typeast.workspace import publish, configure_pandoc
from typeast.workspace.progress import ConsoleProgress


class WritingWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'output-dir = "result"\n'
                                     'defaults = "defaults.yml"\n')
        self.write('defaults.yml', 'profiles: {draft: {build: {pre-publish: [], output-subdir: preview}}}\n')
        configure_pandoc()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_draft_skips_word_for_any_name_and_keeps_formal_output(self):
        for name in ('layout', 'layout-review', 'arbitrary'):
            entry = self.write(name + '.md', '---\nbuild:\n  pre-publish: [word-update]\n---\n# Text\n')
            published = self.write('result/' + name + '.docx', 'previous')
            with patch('typeast.workspace.word.update_with_word') as word:
                output = publish(entry, profile='draft')
                word.assert_not_called()
            self.assertEqual(output, self.root / 'result/preview' / (name + '.docx'))
            self.assertEqual(published.read_text(), 'previous')
            report = json.loads(output.with_suffix('.build.json').read_text())
            self.assertEqual(report['build_profile'], 'draft')
            self.assertFalse(any('word-update' in step for step in report['hooks'].get('pre-publish', [])))
            self.assertIn('Render document', report['timings_seconds'])

    def test_library_is_silent_but_callback_reports_actual_work(self):
        entry = self.write('chapter.md', '# Text\n')
        stdout, stderr, events = StringIO(), StringIO(), []
        with redirect_stdout(stdout), redirect_stderr(stderr), \
                patch('typeast.workspace.open_output.open_path') as opener:
            publish(entry, profile='draft', progress=events.append)
        opener.assert_not_called()
        self.assertEqual(stdout.getvalue() + stderr.getvalue(), '')
        self.assertTrue(any('Read template:' in message for message in events))
        self.assertTrue(any(message.startswith('Render ') for message in events))
        self.assertTrue(any('Pandoc:' in message for message in events))
        self.assertTrue(events[-1].startswith('Complete'))

    def test_failure_has_no_completion_event_and_keeps_old_output(self):
        entry = self.write('bad.md', '---\nclasses: missing\n---\n# Text\n')
        output = self.write('result/bad.docx', 'previous')
        events = []
        with self.assertRaisesRegex(ValueError, 'classes must be a list'):
            publish(entry, progress=events.append)
        self.assertFalse(any(message.startswith('Complete') for message in events))
        self.assertEqual(output.read_text(), 'previous')

    def test_cli_progress_stays_on_stderr_and_quiet_suppresses_it(self):
        entry = self.write('cli.md', '# CLI\n')
        for extra in ([], ['--quiet']):
            result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(entry), '--profile', 'draft', *extra],
                                    cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.startswith('DOCX:'))
            if extra:
                self.assertEqual(result.stderr, '')
            else:
                self.assertIn('Complete in', result.stderr)

    def test_cli_opens_the_custom_draft_output(self):
        entry = self.write('cli.md', '# CLI\n')
        self.write('defaults.yml', 'profiles: {draft: {build: {post-publish: [open-output]}}}\n')
        destination = (self.root / 'custom.docx').resolve()
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr), \
                patch('typeast.workspace.open_output.open_path') as opener:
            main(['publish', str(entry), '--profile', 'draft', '--quiet', '-o', str(destination)])
        opener.assert_called_once_with(destination)
        self.assertEqual(stdout.getvalue().strip(), f'DOCX: {destination}')
        self.assertEqual(stderr.getvalue(), '')
        report = json.loads(destination.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(report['build_profile'], 'draft')

    def test_heartbeat_reports_waiting_and_thread_stops(self):
        seen = Event()
        class Stream(StringIO):
            def write(self, text):
                result = super().write(text)
                if 'Waiting' in text:
                    seen.set()
                return result
        stream = Stream()
        with ConsoleProgress(stream=stream, interval=0.01) as progress:
            progress('Blocking external operation')
            self.assertTrue(seen.wait(2))
        self.assertFalse(progress._thread.is_alive())
        self.assertIn('Blocking external operation', stream.getvalue())
        stream = StringIO()
        with ConsoleProgress(quiet=True, stream=stream) as progress:
            progress('Hidden')
        self.assertEqual(stream.getvalue(), '')
