"""The configured output directory is disposable, including unrecognized files."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast.workspace import publish, render
from typeast.workspace.clean import clean
from typeast.workspace.cli import main
from typeast.workspace.locking import cleanup_lock, publish_lock, writing_outputs


class CleanTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / 'project'
        self.root.mkdir()
        self.config = self.root / 'pyproject.toml'
        self.config.write_text(
            '[tool.typeast]\n'
            'source-root = "manuscript"\n'
            'output-dir = "build output"\n', encoding='utf-8')
        self.output = self.root / 'build output'

    def make_file(self, name, content=b'contents'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def run_cli(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, '-m', 'typeast', 'clean', *args],
            cwd=cwd or self.root, capture_output=True, text=True, encoding='utf-8', timeout=30,
            env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
        )

    def test_cleans_the_entire_output_tree_without_reading_reports_or_loading_plugins(self):
        with self.config.open('a', encoding='utf-8') as stream:
            stream.write('plugins = [{factory = "missing::factory"}]\n')
        for name in ('manual.docx', 'chapter.build.json', 'preview/book.tar.gz', '.gitkeep',
                     'custom.html', '~$chapter.docx', 'no-extension', 'notes/[draft] 修改.txt',
                     '.typeast-verify-anything/.hidden'):
            self.make_file('build output/' + name)
        (self.output / 'empty' / 'nested').mkdir(parents=True)
        kept = [self.make_file(name) for name in ('output/old.docx', 'manuscript/source.docx', 'notes.md')]
        count = len(list(self.output.rglob('*')))
        result = self.run_cli(cwd=self.root / 'manuscript')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Removed {count} items', result.stdout)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertTrue(all(path.is_file() for path in kept))
        self.assertEqual(clean(self.config), (self.output, 0))

    def test_preview_matches_cleanup_without_changing_permissions_or_creating_locks(self):
        doc = self.make_file('build output/preview/doc.docx')
        doc.chmod(stat.S_IREAD)
        self.make_file('build output/manual.pdf')
        (self.output / 'empty').mkdir()
        before = {p: (p.stat().st_mode, p.stat().st_mtime_ns) for p in self.output.rglob('*')}
        result = self.run_cli('--dry-run', '--format', 'plain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Would remove {len(before)} items', result.stdout)
        self.assertEqual(set(result.stdout.splitlines()[:-1]), set(map(str, before)))
        self.assertFalse((self.root / '.typeast').exists())
        self.assertEqual(before, {p: (p.stat().st_mode, p.stat().st_mtime_ns) for p in self.output.rglob('*')})
        preview, actual = [], []
        expected = clean(self.config, dry_run=True, on_remove=preview.append)
        self.assertEqual(clean(self.config, on_remove=actual.append), expected)
        self.assertEqual(actual, preview)
        self.assertLess(actual.index(doc), actual.index(doc.parent))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_missing_output_is_not_created(self):
        for dry_run in (True, False):
            self.assertEqual(clean(self.config, dry_run=dry_run), (self.output, 0))
            self.assertFalse(self.output.exists())
            self.assertFalse((self.root / '.typeast').exists())

    def test_reports_are_never_followed_and_outside_outputs_survive(self):
        source = self.make_file('manuscript/entry.md', b'# Example\n')
        outside = publish(source, output=self.root / 'external' / 'book.docx')
        self.make_file('build output/redirect.build.json', json.dumps({
            'artifacts': [{'path': str(outside)}], 'output': str(outside),
        }).encode())
        self.assertEqual(clean(self.config)[1], 1)
        self.assertTrue(outside.is_file())
        self.assertTrue(outside.with_suffix('.build.json').is_file())

    def test_explicit_config_resolves_output_relative_to_config_file(self):
        config = self.make_file('settings/alternate settings.toml')
        config.write_text('[tool.typeast]\noutput-dir = "../alternate"\n', encoding='utf-8')
        artifact = self.make_file('alternate/nested/chapter.docx')
        untouched = self.make_file('build output/chapter.docx')
        result = self.run_cli('--config', str(config), cwd=self.root / 'alternate')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(artifact.exists())
        self.assertTrue(untouched.exists())
        self.assertTrue((config.parent / '.typeast' / 'locks' / 'outputs.lock').is_file())
        self.assertFalse((self.root / '.typeast').exists())

    def test_rejects_workspace_source_ancestors_and_internal_directories(self):
        draft = self.make_file('manuscript/chapters/source.docx')
        for name in ('.', '..', 'manuscript', 'manuscript/chapters', '.typeast', '.git/objects'):
            self.config.write_text('[tool.typeast]\nsource-root = "manuscript/chapters"\n'
                                   f'output-dir = "{name}"\n', encoding='utf-8')
            for dry_run in (False, True):
                with self.subTest(output=name, dry_run=dry_run), self.assertRaisesRegex(ValueError, 'output-dir'):
                    clean(self.config, dry_run=dry_run)
        self.assertTrue(draft.exists())

    def test_rejects_file_as_output_root(self):
        path = self.make_file('build output')
        with self.assertRaisesRegex(ValueError, 'not a directory'):
            clean(self.config)
        self.assertTrue(path.is_file())

    def test_unlinks_file_and_directory_links_without_following_them(self):
        other = self.make_file('elsewhere/file.txt')
        self.output.mkdir()
        try:
            (self.output / 'directory').symlink_to(other.parent, target_is_directory=True)
            (self.output / 'file').symlink_to(other)
            (self.output / 'broken').symlink_to(other.with_name('missing'))
        except OSError as error:
            self.skipTest(f'Symlinks unavailable: {error}')
        self.assertEqual(clean(self.config, dry_run=True)[1], 3)
        self.assertEqual(clean(self.config)[1], 3)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(other.read_bytes(), b'contents')
        self.output.rmdir()
        self.output.symlink_to(other.parent, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'output-dir'):
            clean(self.config)
        self.assertEqual(other.read_bytes(), b'contents')

    @unittest.skipUnless(os.name == 'nt', 'Windows directory junctions')
    def test_junction_is_an_entry_and_cannot_be_the_cleanup_root(self):
        from _winapi import CreateJunction

        target = self.make_file('elsewhere/keep.txt')
        self.output.mkdir()
        link = self.output / 'junction'
        try:
            CreateJunction(str(target.parent), str(link))
        except PermissionError:
            self.skipTest('Creating junctions is disabled in this environment')
        preview = []
        self.assertEqual(clean(self.config, dry_run=True, on_remove=preview.append)[1], 1)
        self.assertEqual(preview, [link])
        self.assertEqual(clean(self.config)[1], 1)
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(target.read_bytes(), b'contents')
        self.output.rmdir()
        CreateJunction(str(target.parent), str(self.output))
        with self.assertRaisesRegex(ValueError, 'output-dir'):
            clean(self.config)
        self.assertEqual(target.read_bytes(), b'contents')

    def test_verify_uses_the_configured_workspace_lock(self):
        with self.config.open('a', encoding='utf-8') as stream:
            stream.write('validator = "example::verify"\n')
        manuscript = self.make_file('build output/file.docx')
        blocked = []

        def verify(source, *products):
            self.assertEqual(source, manuscript)
            for path in products:
                path.write_bytes(b'verifying')
            self.assertEqual(clean(self.config, on_busy=blocked.extend)[1], 0)
            self.assertTrue(all(p.is_file() for p in (source, *products)))

        with patch('typeast.workspace.config.load_callable', return_value=verify), redirect_stdout(StringIO()):
            main(['verify', str(manuscript), '--config', str(self.config), '--quiet'])
        self.assertEqual(blocked, [str(self.output)])
        self.assertEqual(clean(self.config)[1], 4)

    def test_activity_blocks_the_entire_cleanup_including_preview(self):
        active = self.make_file('build output/active.docx')
        other = self.make_file('build output/other/custom.dat')
        with publish_lock(active, workspace=self.root) as acquired:
            self.assertTrue(acquired)
            for dry_run in (True, False):
                with self.assertWarnsRegex(RuntimeWarning, 'Skipped cleanup'):
                    self.assertEqual(clean(self.config, dry_run=dry_run)[1], 0)
        self.assertTrue(active.exists() and other.exists())
        self.assertEqual(clean(self.config)[1], 3)
        self.assertEqual(list(self.output.iterdir()), [])
        locks = self.root / '.typeast' / 'locks'
        self.assertEqual(list(locks.iterdir()), [locks / 'outputs.lock'])
        self.assertEqual((locks / 'outputs.lock').stat().st_size, 0)

    def test_nested_writers_block_cleanup_in_another_process_until_both_finish(self):
        extra = self.make_file('build output/scratch.log')
        with writing_outputs(self.root):
            with writing_outputs(self.root):
                self.assertEqual(clean(self.config, on_busy=lambda _: None)[1], 0)
            result = self.run_cli()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Skipped cleanup', result.stderr)
            self.assertNotIn('RuntimeWarning', result.stderr)
            self.assertTrue(extra.exists())
        self.assertEqual(clean(self.config)[1], 1)

    def test_cleanup_excludes_new_writers(self):
        source = self.make_file('manuscript/entry.md')
        with cleanup_lock(self.root) as acquired:
            self.assertTrue(acquired)
            for command in (render, publish):
                with self.assertRaisesRegex(OSError, 'cleanup in progress'):
                    command(source)
            result = subprocess.run([sys.executable, '-m', 'typeast', 'render', str(source), '--quiet'],
                                    cwd=self.root, capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'cleanup in progress', result.stderr)
        self.assertFalse(self.output.exists())

    def test_read_only_hard_link_never_changes_the_original_file_mode(self):
        original = self.make_file('manuscript/retained.docx')
        self.output.mkdir()
        link = self.output / 'copy.docx'
        link.hardlink_to(original)
        original.chmod(stat.S_IREAD)
        before = original.stat().st_mode
        try:
            clean(self.config)
        except OSError as error:
            # Some Windows filesystems forbid unlinking a read-only hard link.
            self.assertEqual(os.name, 'nt')
            self.assertIn('cleanup was incomplete', str(error))
            self.assertTrue(link.exists())
        else:
            self.assertFalse(link.exists())
        self.assertEqual(original.read_bytes(), b'contents')
        self.assertEqual(original.stat().st_mode, before)

    def test_locked_file_does_not_prevent_unrelated_removals_and_can_be_retried(self):
        locked = self.make_file('build output/sub/locked.docx')
        locked.chmod(stat.S_IREAD)
        mode = locked.stat().st_mode
        other = self.make_file('build output/sub/unrelated.txt')
        unlink = Path.unlink

        def unlink_except_locked(path, **kwargs):
            if path == locked:
                raise PermissionError('Document is open in Word')
            return unlink(path, **kwargs)

        with patch.object(Path, 'unlink', unlink_except_locked):
            with self.assertRaisesRegex(OSError, 'Document is open in Word'):
                clean(config=self.config)
        self.assertEqual(locked.stat().st_mode, mode)
        self.assertFalse(other.exists())
        self.assertEqual(clean(self.config)[1], 2)
        self.assertEqual(list(self.output.iterdir()), [])
