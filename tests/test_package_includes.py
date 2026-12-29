"""YAML remains ordinary metadata whether it comes from a file or an enabled package."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document

from typeast import DiagnosticError, Template, nodes, toolkit
from typeast.workspace import WorkspaceEngine, parse, inspect_pipeline, publish
from typeast.workspace.cli import main


PLUGIN = '''from typeast import hook

@hook.post_parse("annotate")
def annotate(ctx):
    label = ctx.meta.param("label", "default")
    ctx.ast["blocks"].append({"t": "Para", "c": [{"t": "Str", "c": label}]})

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(annotate)
'''


class PackageIncludeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.write('pyproject.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n'
                   '[[tool.typeast.plugins]]\nfactory = "notes.plugin::Plugin"\npath = "src"\n')
        self.write('defaults.yml', '{}')
        self.write('src/notes/__init__.py', '')
        self.write('src/notes/plugin.py', PLUGIN)
        self.entry = self.write('main.md', '# Notes\n')

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def preset(self, name, text):
        return self.write('src/notes/presets/' + name, text)

    def test_defaults_queues_profiles_and_skip_use_existing_hook_contract(self):
        self.preset('book.yml', 'build: {post-parse: [annotate], read-only: false}\n'
                    'params: {hook: {annotate: {label: Packaged}}}\n'
                    'profiles: {draft: {build: {post-parse: []}}}\n')
        self.write('defaults.yml', 'include: notes::presets/book.yml\n')
        self.assertEqual(toolkit.plain(parse(self.entry)['blocks'][-1]), 'Packaged')
        plan = inspect_pipeline(self.entry)
        self.assertEqual(plan['queues']['post-parse'], ['annotate'])
        self.assertFalse(plan['output_read_only'])
        self.assertEqual(inspect_pipeline(self.entry, profile='draft')['queues']['post-parse'], [])
        self.assertEqual(inspect_pipeline(self.entry, skip_hooks=['annotate'])['queues']['post-parse'], [])
        output = publish(self.entry)
        self.assertEqual(Document(output).paragraphs[-1].text, 'Packaged')

    def test_local_and_package_selectors_apply_after_nested_includes(self):
        self.preset('base.yml', '\ufefftheme: {color: blue, size: 11}\nitems: [base]\n')
        self.preset('sub/part.yaml', 'include: ../base.yml::theme\n'
                    'theme: {size: 12}\nprivate: hidden\n')
        self.preset('guide.yml', 'include: [sub/part.yaml, ./base.yml::items]\n')
        self.write('theme.yml', 'include: notes::presets/guide.yml::theme\nother: ignored\n')
        self.write('main.md', '---\ninclude:\n  - theme.yml::theme\n'
                   '  - notes::presets/guide.yml::items\n  - typeast::presets/review.yml::profiles.review\n'
                   'theme: {color: red}\nitems: []\n---\nBody\n')
        tree = WorkspaceEngine(self.root, self.entry).parse(self.entry)
        self.assertEqual(toolkit.plain(tree['meta']['theme']['c']['color']), 'red')
        self.assertEqual(toolkit.plain(tree['meta']['theme']['c']['size']), '12')
        self.assertEqual(tree['meta']['items']['c'], [])
        self.assertFalse({'other', 'private', 'include'} & tree['meta'].keys())
        self.assertEqual(inspect_pipeline(self.entry, profile='review')['queues']['pre-publish'], ['git-review'])

    def test_child_can_read_metadata_but_cannot_change_entry_queue(self):
        self.preset('chapter.yml', 'build: {post-parse: [missing]}\nclasses: [chapter]\n')
        self.write('child.md', '---\ninclude: notes::presets/chapter.yml\n---\n# Part\n')
        self.write('main.md', '[Part](child.md){.compose}\n')
        plan = inspect_pipeline(self.entry)
        self.assertEqual(plan['queues']['post-parse'], [])
        tree = WorkspaceEngine(self.root, self.entry).parse(self.entry)
        self.assertIn('Part', [toolkit.plain(h[2]) for h in nodes(tree['blocks'], 'Header')])
        with self.assertRaisesRegex(ValueError, 'missing'):
            parse(self.root / 'child.md')

    def test_runtime_include_supports_cli_and_api_and_preserves_merge_order(self):
        self.preset('run.yml', 'include: typeast::presets/review.yml\n'
                    'build: {profile: review, post-parse: [annotate]}\n'
                    'params: {hook: {annotate: {label: Default}}}\n')
        overrides = {'include': 'notes::presets/run.yml', 'params': {'hook': {'annotate': {'label': 'Run'}}}}
        output = publish(self.entry, overrides=overrides, skip_hooks=['git-review'])
        self.assertEqual(Document(output).paragraphs[-1].text, 'Run')
        with redirect_stdout(StringIO()) as stream:
            main(['inspect', 'pipeline', str(self.entry), '--json', '--set', 'include=notes::presets/run.yml'])
        plan = json.loads(stream.getvalue())
        self.assertEqual(plan['profile'], 'review')
        self.assertEqual(plan['queues']['pre-publish'], ['git-review'])
        self.assertEqual(plan['queues']['post-parse'], ['annotate'])
        self.assertEqual(inspect_pipeline(self.entry)['queues']['post-parse'], [])

    def test_only_loaded_plugin_packages_are_visible_even_between_workspaces(self):
        self.preset('value.yml', 'title: First\n')
        self.write('main.md', '---\ninclude: notes::presets/value.yml\n---\n# Test\n')
        self.write('other/src/notes/__init__.py', PLUGIN)
        self.write('other/src/notes/presets/value.yml', 'title: Second\n')
        self.write('other/pyproject.toml', '[tool.typeast]\nplugins = [{factory="notes::Plugin", path="src"}]\n')
        other = self.write('other/main.md', self.entry.read_text('utf-8'))
        first = WorkspaceEngine(self.root, self.entry)
        second = WorkspaceEngine(other.parent, other)
        for engine, path, expected in [(first, self.entry, 'First'), (second, other, 'Second')]:
            self.assertEqual(toolkit.plain(engine.parse(path)['meta']['title']), expected)
        with self.assertRaisesRegex(ValueError, 'not enabled'):
            Template.load(self.entry)
        self.write('src/notes/undeclared/__init__.py', 'raise AssertionError("Unexpected import")')
        for pkg in ['json', 'notes.undeclared', 'unknown']:
            with self.subTest(pkg=pkg), self.assertRaisesRegex(ValueError, 'not enabled'):
                first.parse(self.entry, overrides={'include': f'{pkg}::test.yml'})

    def test_duplicate_package_names_only_fail_when_referenced(self):
        self.write('extra/notes/__init__.py', 'def Plugin(root, options): pass\n')
        self.write('pyproject.toml', '[tool.typeast]\nplugins = ['
                   '{factory="notes.plugin::Plugin", path="src"}, {factory="notes::Plugin", path="extra"}]\n')
        self.assertEqual(toolkit.plain(parse(self.entry)['blocks']), 'Notes')
        with self.assertRaisesRegex(ValueError, 'Ambiguous plugin package'):
            parse(self.entry, overrides={'include': 'notes::a.yml'})

    def test_conflicting_queues_replace_in_order_even_with_multiple_presets(self):
        self.preset('first.yml', 'build: {post-parse: [annotate], pre-render: [svg-rasterize]}\n')
        self.preset('second.yaml', 'build: {post-parse: [blank-compact]}\n')
        self.write('main.md', '---\ninclude: [notes::presets/first.yml, notes::presets/second.yaml]\n---\nBody')
        queues = inspect_pipeline(self.entry)['queues']
        self.assertEqual(queues['post-parse'], ['blank-compact'])
        self.assertEqual(queues['pre-render'], ['svg-rasterize'])

    def test_package_paths_stay_inside_their_package(self):
        engine = WorkspaceEngine(self.root, self.entry)
        self.write('src/private.yml', 'title: Private\n')
        self.preset('escape.yml', 'include: ../../private.yml\n')
        for name in ('../private.yml', '/absolute.yml', 'C:/private.yml', r'..\private.yml',
                     'presets//a.yml', 'presets/escape.yml', 'a.yml:stream.yml'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'package path'):
                engine.parse(self.entry, overrides={'include': 'notes::' + name})

    def test_link_outside_package_is_not_an_export(self):
        target = self.write('private.yml', 'title: Private\n')
        try:
            (self.root / 'src/notes/alias.yml').symlink_to(target)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'Cannot create symbolic links: {exc}')
        with self.assertRaisesRegex(ValueError, 'escapes its package'):
            parse(self.entry, overrides={'include': 'notes::alias.yml'})

    def test_errors_identify_package_and_canonical_cycle(self):
        self.preset('a.yml', 'include: sub/b.yaml::theme\n')
        self.preset('sub/b.yaml', 'include: ../a.yml\n')
        self.preset('bad.yml', 'key: [')
        self.preset('binary.yml', '').write_bytes(b'\xff\xff')
        self.preset('list.yml', '- a')
        self.preset('empty.yml', '')
        for item, error in [
            ('a.yml', r'Circular YAML include: .*notes::presets/a.yml -> notes::presets/sub/b.yaml -> notes::presets/a.yml'),
            ('binary.yml', 'notes::presets/binary.yml: expected UTF-8'),
            ('bad.yml', 'notes::presets/bad.yml: invalid YAML'), ('list.yml', 'must be a mapping'),
            ('none.yaml', 'does not exist: notes::presets/none.yaml'), ('bad.md', 'requires a .yaml or .yml'),
            ('empty.yml::unknown', 'not found'), ('empty.yml::', 'invalid include selector'),
            ('empty.yml::a..b', 'invalid include selector'), ('empty.yml::a::b', 'invalid include selector'),
        ]:
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, error):
                parse(self.entry, overrides={'include': 'notes::presets/' + item})

    def test_nested_preset_diagnostic_uses_the_package_reference(self):
        self.write('defaults.yml', 'include: notes::presets/first.yml')
        self.preset('first.yml', 'include: sub/second.yml')
        self.preset('sub/second.yml', 'broken: [')
        for action in (parse, inspect_pipeline):
            with self.subTest(action=action), self.assertRaises(DiagnosticError) as caught:
                action(self.entry)
            self.assertEqual(caught.exception.path, 'notes::presets/sub/second.yml')
            self.assertTrue(caught.exception.message.startswith('invalid YAML'))
            self.assertNotIn(str(self.root), str(caught.exception))

    def test_installed_package_from_zip_needs_no_real_resource_path(self):
        archive = self.root / 'plugin.zip'
        with ZipFile(archive, 'w') as z:
            z.writestr('zip_notes/__init__.py', PLUGIN)
            z.writestr('zip_notes/presets/guide.yml', 'include: ../base.yml\n')
            z.writestr('zip_notes/base.yml', 'build: {post-parse: [annotate]}\n')
        self.write('pyproject.toml', '[tool.typeast]\nplugins = [{factory="zip_notes::Plugin"}]\n')
        self.write('main.md', '---\ninclude: zip_notes::presets/guide.yml::build\n---\nBody')
        self.addCleanup(sys.path_importer_cache.pop, str(archive), None)
        self.addCleanup(sys.modules.pop, 'zip_notes', None)
        with patch.object(sys, 'path', [str(archive), *sys.path]):
            self.assertEqual(inspect_pipeline(self.entry)['queues']['post-parse'], ['annotate'])
