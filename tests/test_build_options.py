"""Build metadata controls entry-only Word processing and rejects stale options."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as ET
import yaml

from typeast import expanded_markdown
from typeast.workspace.cli import main
from typeast.workspace.clean import clean
from typeast.workspace import WorkspaceEngine, publish, configure_pandoc, render


class BuildOptionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def markdown(self, name, params=None, body='Text'):
        return self.write(name, '---\n' + yaml.safe_dump(params or {}) + '---\n\n' + body + '\n')

    def assert_word_called(self, source, expected, *, profile=None):
        def update(data, **kwargs):
            return data, {'status': 'passed'}
        with patch('typeast.workspace.word.update_with_word', side_effect=update) as word:
            output = publish(source, profile=profile)
            self.assertEqual(word.call_count, int(expected))
        return output

    def test_relative_attachment_links_follow_each_output_directory(self):
        from urllib.parse import unquote, urlsplit

        (self.root / 'parts').mkdir()
        attachment = self.write('parts/my file.txt', 'Sample')
        self.markdown('parts/note.md', body='[File](my%20file.txt?view=1#p2) [Web](https://example.org/a)')
        entry = self.markdown('entry.md', {}, '[Note](parts/note.md){.compose}')
        intermediate = render(entry)
        output = publish(entry, output=self.root / 'other' / 'custom.docx', keep_intermediate=True)
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        for path in (output, Path(report['intermediate_output']), intermediate, publish(entry)):
            with self.subTest(path=path), ZipFile(path) as package:
                rels = ET.fromstring(package.read('word/_rels/document.xml.rels'))
                links = [r.get('Target') for r in rels if r.get('Type').endswith('/hyperlink')]
                self.assertIn('https://example.org/a', links)
                local, = [urlsplit(link) for link in links if not urlsplit(link).scheme]
                self.assertFalse(Path(unquote(local.path)).is_absolute())
                self.assertEqual((path.parent / unquote(local.path)).resolve(), attachment.resolve())
                self.assertEqual((local.query, local.fragment), ('view=1', 'p2'))

    def test_omitted_and_empty_build_default_to_false(self):
        for params in ({}, {'build': {}}):
            with self.subTest(params=params):
                self.assert_word_called(self.markdown('entry.md', params), False)

    def test_entry_alone_controls_word_even_with_conflicting_children(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                child = self.markdown('child.md', {'build': {'pre-publish': [] if enabled else ['word-update']}})
                entry = self.markdown('assembly.md', {
                    'build': {'pre-publish': ['word-update'] if enabled else []}}, '[Child](child.md){.compose}')
                self.assert_word_called(entry, enabled)
                self.assert_word_called(child, not enabled)

    def test_child_cannot_enable_word_when_entry_has_no_build_setting(self):
        self.markdown('child.md', {'build': {'pre-publish': ['word-update']}})
        entry = self.markdown('assembly.md', {}, '[Child](child.md){.compose}')
        self.assert_word_called(entry, False)

    def test_shared_defaults_and_included_entry_override(self):
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'output-dir = "output"\n'
                                     'defaults = "defaults.yml"\n')
        self.write('base.yml', 'build: {pre-publish: [word-update]}\n')
        self.write('defaults.yml', 'include: base.yml\nprofiles: {draft: {build: {pre-publish: []}}}\n')
        self.write('local.yml', 'build: {pre-publish: []}\n')
        self.assert_word_called(self.markdown('inherited.md'), True)
        self.assert_word_called(self.markdown('overridden.md', {'include': 'local.yml'}), False)
        self.assert_word_called(self.markdown('draft.md'), False, profile='draft')

    def test_render_and_publish_share_default_and_configured_cli_destinations(self):
        nested = self.root / 'nested'
        nested.mkdir()
        config = self.write('custom.toml', '[tool.typeast]\n'
                                           'source-root = "."\n'
                                           'output-dir = "exported"\n'
                                           'defaults = "defaults.yml"\n')
        self.write('defaults.yml', 'build: {output-subdir: shared, read-only: false}\n')
        plain = self.markdown('nested/plain.md')
        source = self.markdown('nested/entry.md', {
            'build': {'output-subdir': '_base_', 'output-filename': 'Entry edition'},
            'profiles': {'intermediate': {'build': {'output-subdir': 'profile', 'output-filename': 'Stage'}}},
        })
        manual = self.root / 'elsewhere' / 'manual.docx'
        cases = (
            (plain, (), self.root / 'exported/shared/nested/plain.docx'),
            (source, (), self.root / 'exported/_base_/nested/Entry edition.docx'),
            (source, ('--profile', 'intermediate'), self.root / 'exported/profile/nested/Stage.docx'),
            (source, ('--profile', 'intermediate', '-o', str(manual)), manual),
        )
        for entry, options, destination in cases:
            for command in ('render', 'publish'):
                with self.subTest(command=command, source=entry.name, options=options):
                    result = StringIO()
                    flags = ('--skip-hook', 'git-review', '--quiet') if command == 'publish' else ()
                    with redirect_stdout(result), redirect_stderr(StringIO()):
                        main([command, str(entry), '--config', str(config), *options, *flags])
                    stdout = result.getvalue().strip()
                    self.assertTrue(stdout.startswith('DOCX: '), stdout)
                    self.assertEqual(Path(stdout.removeprefix('DOCX: ')).resolve(), destination.resolve())
                    self.assertTrue(destination.read_bytes().startswith(b'PK'))
                    self.assertEqual(destination.with_suffix('.build.json').exists(), command == 'publish')

    def test_render_default_subdirectory_keeps_publication_separate(self):
        (self.root / 'nested').mkdir()
        plain = self.markdown('nested/entry.md')
        named = self.markdown('nested/named.md', {
            'build': {'output-filename': 'Report'},
            'profiles': {'review': {'build': {'output-filename': 'Review'}}},
        })

        cases = ((plain, None, 'entry.docx'), (named, None, 'Report.docx'), (named, 'review', 'Review.docx'))
        for source, profile, filename in cases:
            with self.subTest(source=source.name, profile=profile):
                intermediate = render(source, profile=profile)
                published = publish(source, profile=profile, skip_hooks={'git-review'})
                self.assertEqual(intermediate, self.root / 'output/intermediate/nested' / filename)
                self.assertEqual(published, self.root / 'output/nested' / filename)
                self.assertTrue(intermediate.is_file())
                self.assertTrue(published.is_file())
                self.assertFalse(intermediate.with_suffix('.build.json').exists())

    def test_output_permissions_default_to_read_only_and_can_be_overridden_by_profile(self):
        source = self.markdown('entry.md', {
            'profiles': {'edit': {'build': {'read-only': False, 'output-subdir': 'edit'}}},
        })
        rendered = render(source)
        published = publish(source, skip_hooks={'git-review'}, keep_intermediate=True)
        report = json.loads(published.with_suffix('.build.json').read_text(encoding='utf-8'))
        retained = Path(report['intermediate_output'])
        self.assertTrue(report['output_read_only'])
        for path in (rendered, published, retained):
            self.assertFalse(path.stat().st_mode & stat.S_IWRITE)

        editable = render(source, profile='edit')
        self.assertTrue(editable.stat().st_mode & stat.S_IWRITE)
        self.assertEqual(publish(source, profile='edit', skip_hooks={'git-review'}, output=published), published)
        self.assertTrue(published.stat().st_mode & stat.S_IWRITE)
        self.assertFalse(json.loads(published.with_suffix('.build.json').read_text(encoding='utf-8'))
                         ['output_read_only'])

        self.assertTrue(clean(self.root / 'pyproject.toml')[1])
        self.assertFalse(any(path.exists() for path in (rendered, published, retained, editable)))

    def test_rejects_non_boolean_read_only(self):
        source = self.markdown('entry.md', {'build': {'read-only': 'false'}})
        with self.assertRaisesRegex(ValueError, 'build[.]read-only.*boolean'):
            render(source)

    def test_configured_target_keeps_each_commands_write_policy(self):
        source = self.markdown('entry.md', {'build': {'output-subdir': 'preview', 'output-filename': 'Report'}})
        destination = self.root / 'output/preview/Report.docx'
        self.assertEqual(render(source), destination)
        previous = destination.read_bytes()
        with self.assertRaisesRegex(FileExistsError, 'render output already exists'):
            render(source)
        self.assertEqual(destination.read_bytes(), previous)
        self.assertFalse(destination.with_stem('Report-1').exists())

        replace = os.replace

        def occupied(temporary, target):
            if target == destination:
                raise PermissionError('simulated document lock')
            replace(temporary, target)

        with patch('typeast.workspace.pipeline.os.replace', side_effect=occupied), self.assertWarns(RuntimeWarning):
            published = publish(source, skip_hooks={'git-review'})
        self.assertEqual(published, destination.with_stem('Report-1'))
        self.assertEqual(destination.read_bytes(), previous)
        report = json.loads(published.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(report['output'], str(published))

    def test_configured_filename_applies_to_build_draft_and_markdown_export(self):
        directory = self.root / 'nested'
        directory.mkdir()
        name = "项目报告... _Rev_ -- Author's copy.docx"
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'output-dir = "output"\n'
                                     'defaults = "defaults.yml"\n')
        self.write('defaults.yml', 'profiles: {draft: {build: {output-subdir: preview}}}\n')
        source = self.markdown('nested/entry.md', {'build': {'output-filename': name}})
        for profile, folder in ((None, 'output'), ('draft', 'output/preview')):
            with self.subTest(profile=profile):
                output = publish(source, profile=profile)
                self.assertEqual(output, self.root / folder / 'nested' / name)
                report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
                self.assertEqual(Path(report['output']), output)

        override = self.root / 'manual.docx'
        self.assertEqual(publish(source, output=override, profile='draft'), override)
        copy_path = directory / 'exported.md'
        engine = WorkspaceEngine(self.root, source)
        engine.build_profile = 'draft'
        copy_path.write_bytes(expanded_markdown(source, directory, engine=engine))
        self.assertEqual(publish(copy_path, profile='draft'), self.root / 'output/preview/nested' / name)

    def test_output_subdir_is_literal_in_profiles_and_markdown_export(self):
        source = self.markdown('entry.md', {
            'build': {'output-subdir': '_draft_'},
            'profiles': {'plain': {'build': {'output-subdir': 'draft'}}},
        })
        literal = publish(source)
        normal = publish(source, profile='plain')
        self.assertEqual(literal, self.root / 'output/_draft_/entry.docx')
        self.assertEqual(normal, self.root / 'output/draft/entry.docx')
        copy_path = self.root / 'exported.md'
        copy_path.write_bytes(expanded_markdown(source, self.root))
        self.assertEqual(publish(copy_path), self.root / 'output/_draft_/exported.docx')

    def test_child_filename_only_applies_when_built_independently(self):
        self.write('child.yml', 'build: {output-filename: Child edition}\n')
        child = self.markdown('child.md', {'include': 'child.yml'})
        entry = self.markdown('assembly.md', {}, '[Child](child.md){.compose}')
        self.assertEqual(publish(entry).name, 'assembly.docx')
        self.assertEqual(publish(child).name, 'Child edition.docx')

    def test_invalid_build_shape_unknown_fields_and_non_boolean_fail(self):
        cases = [
            ({'build': True}, 'build must be a mapping'),
            ({'build': []}, 'build must be a mapping'),
            ({'build': None}, 'build must be a mapping'),
            ({'build': {'word': {'enabled': True}}}, 'unknown option word'),
            ({'build': {'finalize-with-wrod': True}}, 'unknown option finalize-with-wrod'),
        ]
        cases.extend(({'build': {'finalize-with-word': value}}, 'unknown option finalize-with-word')
                     for value in ('true', 'false', 1, None, [], {}))
        cases.extend(({'build': {'output-subdir': value}}, 'build.output-subdir must be')
                     for value in ('../preview', '/preview', 'C:/preview', 'dir/..', 'NUL', ['preview']))
        cases.extend(({'build': {'output-filename': value}}, 'build.output-filename must be')
                     for value in (None, False, 123, [], '', '.docx', 'result.', 'result.pdf',
                                   '../result', r'folder\result.docx', 'D:result.docx', 'NUL'))
        for params, message in cases:
            for assembled in (False, True):
                with self.subTest(params=params, assembled=assembled):
                    entry = self.markdown('child.md', params)
                    if assembled:
                        entry = self.markdown('assembly.md', {}, '[Child](child.md){.compose}')
                    with patch('typeast.workspace.word.update_with_word') as word:
                        if assembled:
                            self.assertTrue(publish(entry).is_file())
                        else:
                            with self.assertRaisesRegex(ValueError, message):
                                publish(entry)
                        word.assert_not_called()

    def test_old_fields_are_rejected_in_entries_children_and_defaults(self):
        for old in ('word-update-on-export', 'index-refresh-on-open'):
            for location in ('entry', 'child', 'defaults'):
                with self.subTest(old=old, location=location):
                    # Even an old false value must not silently coexist with the new key.
                    params = {old: False, 'build': {'pre-publish': ['word-update']}}
                    self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')
                    entry = self.markdown('entry.md', params)
                    if location == 'child':
                        entry = self.markdown('assembly.md', {}, '[Child](entry.md){.compose}')
                    elif location == 'defaults':
                        self.write('defaults.yml', yaml.safe_dump(params))
                        self.write('pyproject.toml', '[tool.typeast]\n'
                                                     'source-root = "."\n'
                                                     'output-dir = "output"\n'
                                                     'defaults = "defaults.yml"\n')
                        entry = self.markdown('entry.md')
                    with self.assertRaisesRegex(ValueError, old + '.*removed; use build.pre-publish'):
                        publish(entry)

    def test_markdown_export_uses_entry_settings_and_validates_child_metadata(self):
        child = self.markdown('child.md', {'build': {'pre-publish': ['word-update']}})
        entry = self.markdown('assembly.md', {
            'build': {'pre-publish': []}}, '[Child](child.md){.compose}')
        copy_path = self.root / 'expanded.md'
        copy_path.write_bytes(expanded_markdown(entry, self.root))
        self.assert_word_called(copy_path, False)
        copy_path.write_text(copy_path.read_text(encoding='utf-8')
                          .replace('pre-publish:', 'finalize-with-word:', 1), encoding='utf-8')
        child.unlink()
        with self.assertRaisesRegex(ValueError, 'unknown option finalize-with-word'):
            publish(copy_path)


if __name__ == '__main__':
    unittest.main()
