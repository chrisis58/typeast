"""Opening and closing Word output through lifecycle hooks."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import hook
from typeast.workspace import open_output
from typeast.workspace.cli import main
from typeast.workspace.inputs import WorkspaceInputs
from typeast.workspace.pipeline import initialize_workspace


class OutputActionTests(unittest.TestCase):
    def test_open_output_is_not_a_standalone_command(self):
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main(['open-output', 'entry.md'])
        self.assertEqual(error.exception.code, 2)
        self.assertIn('invalid choice', stderr.getvalue())

    def test_publish_rejects_removed_output_flags(self):
        for flag in ('--open', '--close-output'):
            with self.subTest(flag=flag), redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as error:
                main(['publish', 'entry.md', flag])
            self.assertEqual(error.exception.code, 2)
            self.assertIn('unrecognized arguments', stderr.getvalue())

    def test_load_resolves_classes_and_profile_before_hooks_close_and_open_output(self):
        events = []

        @hook.pre_parse('prepare')
        def prepare(ctx):
            events.append(('prepare', ctx.template.path))
            return ctx.template

        plugin = SimpleNamespace(install=lambda engine: engine.register(prepare))

        def close(path):
            self.assertFalse(path.exists())
            events.append(('close', path))

        def open_published(path):
            self.assertTrue(path.is_file())
            self.assertTrue(path.with_suffix('.build.json').is_file())
            events.append(('open', path))

        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / 'entry.md'
            source.write_text(
                '---\nclasses: [example]\nbuild: {pre-parse: [prepare]}\nprofiles:\n  edition:\n    build:\n      output-subdir: editions\n'
                '      output-filename: custom\n      pre-publish: [close-output]\n'
                '      post-publish: [open-output]\n---\n# Chapter\n',
                encoding='utf-8')
            (root / 'pyproject.toml').write_text(
                '[tool.typeast]\nsource-root = "."\nplugins = [{ factory = "example::plugin" }]\n', encoding='utf-8')
            with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin), \
                    patch.object(open_output, 'close_open', side_effect=close), \
                    patch.object(open_output, 'open_path', side_effect=open_published):
                inputs = WorkspaceInputs(source, None)
                with inputs.open() as (selected, project):
                    engine, _, _ = initialize_workspace(inputs, selected, project, profile='edition')
                    template = engine._load(source)
                self.assertEqual(template.params['classes'], ['example'])
                self.assertEqual(events, [])
                with redirect_stdout(StringIO()):
                    main(['publish', str(source), '--profile', 'edition', '--skip-hook', 'git-review', '--quiet'])
            output = root / 'output/editions/custom.docx'
            self.assertEqual(events, [('prepare', source), ('close', output), ('open', output)])


@unittest.skipUnless(sys.platform == 'win32', 'Windows document launcher')
class WindowsOpenPathTests(unittest.TestCase):
    def test_uses_an_independent_process_and_passes_the_path_as_one_argument(self):
        path = Path('示例 文档.docx')
        success = subprocess.CompletedProcess([], 0, stderr='')
        with patch.object(subprocess, 'run', return_value=success) as launch, \
                patch.object(os, 'startfile') as open_directly:
            open_output.open_path(path)
        args, options = launch.call_args
        self.assertEqual(args[0][0], sys.executable)
        self.assertEqual(args[0][-1], str(path))
        self.assertEqual(options['creationflags'],
                         subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NO_WINDOW)
        open_directly.assert_not_called()

    def test_reports_the_windows_shell_error(self):
        result = subprocess.CompletedProcess([], 1, stderr='No application is associated with the file\n')
        with patch.object(subprocess, 'run', return_value=result):
            with self.assertRaisesRegex(OSError, 'No application is associated with the file'):
                open_output.open_path(Path('sample.docx'))

    def test_preserves_direct_shell_opening_when_the_job_disallows_breakaway(self):
        path = Path('sample.docx')
        with patch.object(subprocess, 'run', side_effect=PermissionError), \
                patch.object(os, 'startfile') as open_directly:
            open_output.open_path(path)
        open_directly.assert_called_once_with(path)


if __name__ == '__main__':
    unittest.main()
