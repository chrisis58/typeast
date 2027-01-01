"""Occupied outputs must not discard a completed build or overwrite older files."""
import json
import os
import stat
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings

from typeast import DiagnosticError
from typeast.workspace import publish
from typeast.workspace.locking import _range_lock, publish_lock, writing_outputs
from typeast.workspace.pipeline import publish_document


class OutputLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / 'pyproject.toml').write_text(
            '[tool.typeast]\n'
            'source-root = "."\n'
            'output-dir = "result"\n', encoding='utf-8')
        self.source = self.root / 'chapter.md'
        self.source.write_text('---\nprofiles: {view: {build: {post-publish: [open-output]}}}\n'
                               '---\n# New output\n', encoding='utf-8')
        self.target = self.root / 'result/chapter.docx'
        self.target.parent.mkdir()
        self.target.write_bytes(b'previous document')
        self.replace = os.replace

    def locked_replace(self, source, destination):
        if Path(destination) == self.target:
            raise PermissionError('Output open in Word')
        return self.replace(source, destination)

    def test_first_writers_share_one_range_even_when_missing_parents_change_path_spelling(self):
        lock = self.root / '.typeast' / 'locks' / 'outputs.lock'
        resolve = Path.resolve

        def resolve_during_creation(path, *args, **kwargs):
            if path == lock and not path.parent.exists():
                # Model Windows' transient extended path prefix using a portable alias.
                return path.parent / '..' / 'locks' / path.name
            return resolve(path, *args, **kwargs)

        with patch.object(Path, 'resolve', resolve_during_creation), \
                patch('typeast.workspace.locking._range_lock', wraps=_range_lock) as acquire:
            with writing_outputs(self.root), writing_outputs(self.root):
                self.assertEqual(acquire.call_count, 1)

    def test_one_empty_lock_file_for_many_outputs_and_failed_publications(self):
        for i in range(100):
            with publish_lock(self.target.with_stem(f'chapter-{i}')) as acquired:
                self.assertTrue(acquired)
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            with publish_lock(self.target) as acquired:
                self.assertTrue(acquired)
                raise RuntimeError('interrupted')
        with publish_lock(self.target) as acquired:
            self.assertTrue(acquired)
        folder = self.root / '.typeast' / 'locks'
        self.assertEqual(list(folder.iterdir()), [folder / 'outputs.lock'])
        self.assertEqual((folder / 'outputs.lock').stat().st_size, 0)

    def test_ranges_survive_other_releases_and_failed_attempts(self):
        # A different process must still see the first range as busy after
        # another range is released, including on POSIX with process-wide locks.
        script = """from pathlib import Path
import sys
from typeast.workspace.locking import publish_lock
for name in sys.argv[1:]:
    with publish_lock(Path(name)) as acquired:
        print(int(acquired))
"""
        other = self.target.with_stem('chapter-1')
        with publish_lock(self.target) as held:
            self.assertTrue(held)
            with publish_lock(self.target) as duplicate:
                self.assertFalse(duplicate)
            with publish_lock(other) as second:
                self.assertTrue(second)
            result = subprocess.run([sys.executable, '-c', script, str(self.target), str(other)],
                                    check=True, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.stdout.splitlines(), ['0', '1'])
        with publish_lock(self.target) as free:
            self.assertTrue(free)

    def test_abrupt_exit_releases_range(self):
        script = """import os, sys
from pathlib import Path
from typeast.workspace.locking import publish_lock
with publish_lock(Path(sys.argv[1])) as acquired:
    os._exit(0 if acquired else 1)
"""
        subprocess.run([sys.executable, '-c', script, str(self.target)], check=True, timeout=30)
        with publish_lock(self.target) as free:
            self.assertTrue(free)

    def test_normal_replacement_retains_the_requested_name(self):
        with warnings.catch_warnings(record=True) as messages:
            with publish_document(self.target, b'new document') as actual:
                self.assertEqual(actual.read_bytes(), b'new document')
        self.assertEqual(actual, self.target)
        self.assertEqual(actual.read_bytes(), b'new document')
        self.assertFalse(messages)
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])
        self.assertEqual(len(list((self.root / '.typeast' / 'locks').glob('*.lock'))), 1)

    def test_occupied_document_skips_existing_suffix_and_keeps_old_reports(self):
        alternate = self.target.with_stem('chapter-1')
        alternate.write_bytes(b'older fallback')
        old_report = self.target.with_suffix('.build.json')
        old_report.write_bytes(b'old report')
        events = []

        def open_published(path):
            report = json.loads(path.with_suffix('.build.json').read_text(encoding='utf-8'))
            self.assertEqual(report['output'], str(path))
            self.assertTrue(path.read_bytes().startswith(b'PK'))

        with patch('typeast.workspace.pipeline.os.replace', side_effect=self.locked_replace), \
                patch('typeast.workspace.open_output.open_path', side_effect=open_published) as opener:
            with warnings.catch_warnings():
                warnings.simplefilter('error')
                actual = publish(self.source, profile='view', progress=events.append)
        self.assertEqual(sum('Warning [output_renamed]' in line for line in events), 1)
        opener.assert_called_once_with(actual)
        self.assertEqual(actual, self.target.with_stem('chapter-2'))
        self.assertTrue(actual.read_bytes().startswith(b'PK'))
        self.assertEqual(self.target.read_bytes(), b'previous document')
        self.assertEqual(alternate.read_bytes(), b'older fallback')
        self.assertEqual(old_report.read_bytes(), b'old report')
        report = json.loads(actual.with_suffix('.build.json').read_text())
        self.assertEqual(report['output'], str(actual))
        self.assertIn(str(actual), events[-1])
        self.assertEqual({p.name for p in self.target.parent.iterdir()},
                         {'chapter.docx', 'chapter.build.json', 'chapter-1.docx',
                          'chapter-2.docx', 'chapter-2.build.json'})

    def test_alternate_write_failure_is_explicit_and_cleans_placeholders(self):
        def fail(source, destination):
            if Path(destination) == self.target:
                raise PermissionError('Locked')
            raise OSError('Disk write failed')
        events = []
        with patch('typeast.workspace.pipeline.os.replace', side_effect=fail), \
                patch('typeast.workspace.pipeline.os.rename' if os.name == 'nt'
                      else 'typeast.workspace.pipeline.os.link', side_effect=fail), \
                patch('typeast.workspace.open_output.open_path') as opener:
            with self.assertRaisesRegex(OSError, 'Disk write failed'):
                publish(self.source, profile='view', progress=events.append)
        opener.assert_not_called()
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])
        self.assertEqual(self.target.read_bytes(), b'previous document')
        self.assertFalse(any(event.startswith('Complete') for event in events))

    def test_open_failure_reports_the_path_and_keeps_the_build(self):
        with patch('typeast.workspace.open_output.open_path', side_effect=OSError('No viewer')):
            with self.assertRaisesRegex(DiagnosticError, 'Could not open the built document.*chapter\\.docx: No viewer') as caught:
                publish(self.source, profile='view')
            self.assertEqual(caught.exception.code, 'io_error')
            self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertTrue(self.target.read_bytes().startswith(b'PK'))
        report = json.loads(self.target.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(report['output'], str(self.target))

    @unittest.skipUnless(os.name == 'nt', 'Windows read-only replacement rules')
    def test_changed_read_only_file_with_old_report_is_preserved(self):
        self.assertEqual(publish(self.source, skip_hooks={'git-review'}), self.target)
        self.target.chmod(stat.S_IREAD | stat.S_IWRITE)
        self.target.write_bytes(b'external contents')
        self.target.chmod(stat.S_IREAD)

        with self.assertWarnsRegex(UserWarning, 'output_renamed'):
            other = publish(self.source, skip_hooks={'git-review'})

        self.assertEqual(other, self.target.with_stem('chapter-1'))
        self.assertEqual(self.target.read_bytes(), b'external contents')
        self.assertFalse(self.target.stat().st_mode & stat.S_IWRITE)
        self.assertFalse(other.stat().st_mode & stat.S_IWRITE)

    def test_warning_filter_cannot_interrupt_committed_publication(self):
        with publish_lock(self.target), warnings.catch_warnings(), \
                patch('typeast.workspace.open_output.open_path') as opener:
            warnings.simplefilter('error')
            actual = publish(self.source, profile='view')
        opener.assert_called_once_with(actual)
        report = json.loads(actual.with_suffix('.build.json').read_bytes())
        self.assertEqual(report['status'], 'completed')
        warning, = report['warnings']
        self.assertEqual((warning['code'], warning['actual_path']), ('output_renamed', str(actual)))

    def test_other_errors_do_not_trigger_fallback(self):
        with patch('typeast.workspace.pipeline.os.replace', side_effect=OSError('Storage unavailable')):
            with self.assertRaisesRegex(OSError, 'Storage unavailable'):
                with publish_document(self.target, b'new'):
                    self.fail('A failed write must not expose a destination')
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_permission_failure_without_an_old_file_does_not_trigger_fallback(self):
        missing = self.target.with_stem('missing')
        with patch('typeast.workspace.pipeline.os.replace', side_effect=PermissionError('Denied')):
            with self.assertRaises(PermissionError):
                with publish_document(missing, b'new'):
                    self.fail('A failed write must not expose a destination')
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing-lock integration')
    def test_real_windows_lock_cli_creates_alternate_even_with_quiet(self):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                      wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.CreateFileW(str(self.target), 0x80000000, 1, None, 3, 0x80, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                     '--quiet', '-o', str(self.target)], cwd=self.root,
                                    capture_output=True, text=True, encoding='utf-8',
                                    env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        finally:
            kernel.CloseHandle(handle)
        self.assertEqual(result.returncode, 0, result.stderr)
        alternate = self.target.with_stem('chapter-1')
        self.assertIn(str(alternate), result.stdout)
        self.assertEqual(result.stderr.count('output_renamed'), 1)
        self.assertIn('original was kept', result.stderr)
        self.assertNotIn('RuntimeWarning', result.stderr)
        self.assertEqual(self.target.read_bytes(), b'previous document')
        self.assertTrue(alternate.read_bytes().startswith(b'PK'))
        self.assertTrue(alternate.with_suffix('.build.json').is_file())
