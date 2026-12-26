import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast.workspace.clean import clean
from typeast.workspace.locking import publish_lock
from typeast.workspace.pipeline import publish_document


class CleanTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = self.root / 'pyproject.toml'
        self.config.write_text(
            '[tool.typeast]\n'
            'source-root = "manuscript"\n'
            'output-dir = "build output"\n', encoding='utf-8')
        self.output = self.root / 'build output'

    def make_file(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return path

    def run_cli(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, '-m', 'typeast', 'clean', *args],
            cwd=cwd or self.root, capture_output=True, text=True, encoding='utf-8',
            env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
        )

    def test_clean_finds_workspace_from_subdirectory_and_uses_configured_output(self):
        removed = [self.make_file(f'build output/{name}') for name in (
            'chapter.docx', 'chapter.build.json', 'preview/chapter.docx',
            'preview/chapter.build.json', 'chapter-word.docx', 'chapter-word.pdf',
            'chapter-word-check.json',
        )]
        kept = [self.make_file(name) for name in (
            'output/old.docx', 'manuscript/source.docx', 'build output/.gitkeep',
            'build output/notes.txt', 'build output/~$chapter.docx',
        )]

        result = self.run_cli(cwd=self.root / 'manuscript')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Removed {len(removed)} build file(s)', result.stdout)
        self.assertTrue(all(not path.exists() for path in removed))
        self.assertTrue(all(path.exists() for path in kept))

        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Removed 0 build file(s)', result.stdout)

    def test_prunes_empty_descendants_but_keeps_root_and_staging(self):
        (self.output / 'old' / 'empty').mkdir(parents=True)
        self.make_file('build output/preview/section/chapter.docx')
        self.assertEqual(clean(self.config)[1], 1)
        self.assertEqual(list(self.output.iterdir()), [])
        staging = self.output / 'section' / '.typeast-verify-staging'
        staging.mkdir(parents=True)
        keep = self.make_file('build output/notes/.gitkeep')
        self.assertEqual(clean(self.config)[1], 0)
        self.assertTrue(staging.is_dir())
        self.assertTrue(keep.is_file())

    def test_same_name_in_different_directories_uses_independent_persistent_locks(self):
        active = self.make_file('build output/review/chapter.docx')
        other = self.make_file('build output/preview/chapter.docx')
        with publish_lock(active, workspace=self.root) as held:
            self.assertTrue(held)
            with self.assertWarnsRegex(RuntimeWarning, 'Skipped active publications'):
                self.assertEqual(clean(self.config)[1], 1)
            self.assertTrue(active.is_file())
            self.assertFalse(other.parent.exists())
        locks = self.root / '.typeast' / 'locks'
        names = set(locks.glob('*.lock'))
        self.assertEqual(names, {locks / 'outputs.lock'})
        self.assertEqual((locks / 'outputs.lock').stat().st_size, 0)
        self.assertEqual(clean(self.config)[1], 1)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(set(locks.glob('*.lock')), names)

    def test_publication_recreates_directory_pruned_just_before_staging(self):
        path = self.output / 'preview' / 'chapter.docx'

        def stage(**kwargs):
            if create.call_count == 1:
                clean(self.config)
                self.assertFalse(path.parent.exists())
            return NamedTemporaryFile(**kwargs)

        with patch('typeast.workspace.pipeline.NamedTemporaryFile', side_effect=stage) as create:
            with publish_document(path, b'new document') as actual:
                self.assertEqual(actual.read_bytes(), b'new document')
        self.assertEqual(create.call_count, 2)

    def test_explicit_config_resolves_output_relative_to_config_file(self):
        config = self.make_file('settings/alternate settings.toml')
        config.write_text('[tool.typeast]\noutput-dir = "../alternate"\n', encoding='utf-8')
        artifact = self.make_file('alternate/nested/chapter.docx')
        untouched = self.make_file('build output/chapter.docx')

        result = self.run_cli('--config', str(config), cwd=self.root / 'alternate')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(artifact.exists())
        self.assertTrue(untouched.exists())
        self.assertEqual(len(list((config.parent / '.typeast' / 'locks').glob('*.lock'))), 1)
        self.assertFalse((self.root / '.typeast').exists())

    def test_clean_rejects_output_containing_sources(self):
        self.config.write_text(
            '[tool.typeast]\n'
            'source-root = "manuscript/chapters"\n'
            'output-dir = "manuscript"\n', encoding='utf-8')
        artifact = self.make_file('manuscript/chapters/source.docx')

        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('output-dir must not contain', result.stderr)
        self.assertTrue(artifact.exists())

    def test_clean_preserves_locked_document_report_and_removes_other_outputs(self):
        locked = self.make_file('build output/locked.docx')
        report = self.make_file('build output/locked.build.json')
        released = self.make_file('build output/released.docx')
        unlink = Path.unlink

        def unlink_except_locked(path):
            if path.name == locked.name:
                raise PermissionError('Document is open in Word')
            return unlink(path)

        with patch.object(Path, 'unlink', unlink_except_locked):
            with self.assertRaisesRegex(OSError, 'Document is open in Word'):
                clean(config=self.config)
        self.assertTrue(locked.exists())
        self.assertTrue(report.exists())
        self.assertFalse(released.exists())


if __name__ == '__main__':
    unittest.main()
