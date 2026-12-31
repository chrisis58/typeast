"""The generic engine distribution must work without the application package."""
from importlib import metadata
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PackageBoundaryTests(unittest.TestCase):
    def test_engine_distribution_excludes_application_modules_and_resources(self):
        distribution = metadata.distribution("typeast")
        files = {str(path).replace("\\", "/") for path in distribution.files}
        for module in ("_api", "builtins/_defaults", "engine/pipeline", "engine/plan", "engine/extensions",
                       "engine/validation", "engine/docx_validation", "engine/pandoc_io",
                       "engine/template", "engine/source_parameters",
                       "engine/rules", "engine/selectors", "engine/sources", "engine/scopes", "engine/tracking",
                       "builtins/renderer/pagination", "builtins/renderer/tables", "workspace/cli",
                       "builtins/renderer/layouts", "builtins/renderer/_pages",
                       "workspace/pipeline", "workspace/document",
                       "builtins/renderer/markdown", "builtins/hooks/git_review", "builtins/hooks/numbered_references",
                       "builtins/parsers/composable_markdown", "builtins/parsers/markdown_reader",
                       "builtins/parsers/html_blocks", "builtins/parsers/html_images",
                       "builtins/parsers/composition", "builtins/parsers/assembly"):
            self.assertIn(f"typeast/{module}.py", files)
        self.assertIn("typeast/py.typed", files)
        self.assertNotIn("typeast/build/pipeline.py", files)
        self.assertNotIn("typeast/engine.py", files)
        self.assertNotIn("typeast/engine/inputs.py", files)
        self.assertNotIn("typeast/engine/markdown.py", files)
        for name in ('markdown_reader', 'html_blocks', 'html_images'):
            self.assertNotIn(f'typeast/engine/{name}.py', files)
        self.assertNotIn("typeast/builtins.py", files)
        self.assertNotIn("typeast/_compat.py", files)
        self.assertNotIn("typeast/workspace/review.py", files)
        self.assertNotIn("typeast/workspace/verification.py", files)
        self.assertNotIn("typeast/engine/cli.py", files)
        self.assertNotIn("typeast/engine/__main__.py", files)
        for module in ("engine/parameters", "engine/options", "engine/arguments", "workspace/_contracts",
                       "workspace/inputs", "builtins/filesystem", "builtins/git_input"):
            self.assertIn(f"typeast/{module}.py", files)
        self.assertNotIn("typeast/builtins/parsers/markdown.py", files)
        scripts = {ep.name: ep.value for ep in distribution.entry_points if ep.group == 'console_scripts'}
        self.assertEqual(scripts, {'typeast': 'typeast.workspace.cli:main'})
        modules = {file for file in files if file.endswith('.py')}
        self.assertTrue(all(file.startswith('typeast/') for file in modules))
        self.assertEqual({file.split('/')[1] for file in modules},
                         {'__init__.py', '__main__.py', '_api.py', 'engine', 'workspace', 'builtins'})
        for topic in ('filesystem', 'git-review', 'composable-markdown', 'running-title', 'keep-together',
                      'table-header', 'layout'):
            for suffix in ('.md', '.zh-CN.md'):
                self.assertIn(f'typeast/docs/{topic}{suffix}', files)
        for obsolete in ('engine/bindings.py', 'engine/keep_together.py', 'docs/markdown.md',
                         'docs/markdown.zh-CN.md', 'builtins/renderers.py'):
            self.assertNotIn(f'typeast/{obsolete}', files)
        self.assertFalse(any('/renderers/' in path or path.endswith('/renderers.py') for path in files))
        self.assertIn('typeast/workspace/templates/workspace/{{cookiecutter.__slug}}/'
                      'src/{{cookiecutter.__module}}/renderer.py', files)
        self.assertNotIn('typeast/workspace/templates/workspace/{{cookiecutter.__slug}}/'
                         'src/{{cookiecutter.__module}}/rules.py', files)
        self.assertNotIn('typeast/builtins/layouts.py', files)
        self.assertFalse(any(path.startswith('typeast/builtins/rules/') for path in files))
        self.assertNotIn('typeast/docs/markdown-parser.md', files)
        self.assertNotIn('typeast/docs/markdown-parser.zh-CN.md', files)
        self.assertIn('typeast/presets/review.yml', files)
        self.assertIn('typeast/workspace/templates/workspace/{{cookiecutter.__slug}}/'
                      'src/{{cookiecutter.__module}}/presets/reading.yml', files)
        self.assertIn('typeast/workspace/templates/workspace/cookiecutter.json', files)

    def test_public_packages_and_default_registration(self):
        import typeast
        from typeast import builtins, engine, workspace
        from typeast.builtins.hooks import docx_diff
        from typeast.engine import docx_writer
        from typeast.workspace import word

        for package in (typeast, builtins, workspace):
            self.assertEqual(len(package.__all__), len(set(package.__all__)))
            for name in package.__all__:
                self.assertTrue(hasattr(package, name), (package, name))
        self.assertTrue(set(typeast.__all__).isdisjoint(builtins.__all__ + workspace.__all__))
        self.assertTrue(set(workspace.__all__).isdisjoint(builtins.__all__))
        self.assertTrue({'nodes', 'pandoc', 'renderer', 'hook', 'RenderEngine', 'RenderPipeline', 'read_source', 'render_docx',
                         'toolkit'} <= set(typeast.__all__))
        self.assertEqual(set(builtins.__all__), {'assemble', 'composable_markdown', 'parse_markdown', 'compare_docx'})
        self.assertFalse(hasattr(workspace, "build"))
        self.assertFalse(hasattr(builtins, "markdown"))
        self.assertFalse(hasattr(docx_diff, 'compare_docx'))
        self.assertFalse(hasattr(docx_writer, 'render_docx'))
        self.assertFalse(hasattr(word, 'AppliedWordLayout'))
        self.assertEqual(workspace.AppliedWordLayout(b'data').data, b'data')
        self.assertEqual(engine.__all__, [])
        for name in (*typeast.__all__, *builtins.__all__, 'Rule', 'Hook', 'pandoc_executable'):
            self.assertFalse(hasattr(engine, name), name)
        empty = typeast.RenderPipeline()
        self.assertEqual((empty.default_parser, empty.rules, empty.parsers), (None, (), {}))
        default = typeast.RenderEngine()
        self.assertIs(default.parsers["composable-markdown"], builtins.composable_markdown)
        self.assertEqual(default.default_parser, "composable-markdown")
        self.assertIn('running-title', [r.declaration.name for r in default.rules])
        self.assertTrue(all(r.source == 'typeast.builtins' for r in default.rules))
        self.assertNotIn("git-review", default._hooks)
        self.assertIn("git-review", workspace.WorkspaceEngine(ROOT, None, config={})._hooks)

    def test_only_workspace_registers_input_providers_and_mixed_batches_are_atomic(self):
        from contextlib import contextmanager
        from typeast import RenderEngine, RenderPipeline, hook, input_provider
        from typeast.workspace import WorkspaceEngine

        @input_provider('edition')
        @contextmanager
        def edition(original, selector):
            yield original

        @hook.pre_render('inspect-opts')
        def observe(ctx):
            pass

        for pipeline in (RenderPipeline(), RenderEngine()):
            self.assertFalse(hasattr(pipeline, 'input_providers'))
            with self.assertRaises(ValueError):
                pipeline.register(observe, edition)
            self.assertNotIn('inspect-opts', pipeline._hooks)
        engine = WorkspaceEngine(ROOT, None, config={})
        with self.assertRaises(ValueError):
            engine.register(edition, observe, observe)
        self.assertNotIn('edition', engine.input_providers)
        self.assertNotIn('inspect-opts', engine._hooks)
        with self.assertRaisesRegex(ValueError, 'duplicate input provider'):
            engine.register(edition, observe, edition)
        self.assertNotIn('inspect-opts', engine._hooks)
        engine.register(edition, observe)
        with self.assertRaises(TypeError):
            engine.input_providers['other'] = edition
        self.assertIs(engine.input_providers['edition'], edition)
        self.assertIn('inspect-opts', engine._hooks)
        with self.assertRaises(ValueError):
            hook.pre_parse('second-use')(edition)
        with self.assertRaises(ValueError):
            input_provider('second-use')(observe)

    def test_toolkit_is_a_stateless_namespace_with_one_public_import(self):
        from types import ModuleType

        import typeast
        from typeast import toolkit
        from typeast.engine import metadata, resources

        helpers = {
            'bool': metadata.metadata_bool,
            'text': metadata.metadata_text,
            'mapping': metadata.metadata_mapping,
            'list': metadata.metadata_list,
            'merge_metadata': metadata.merge_metadata,
            'to_meta': metadata.to_meta,
            'from_meta': metadata.from_meta,
            'plain': metadata.plain,
            'resource_path': resources.resource_path,
            'image_target': resources.image_target,
        }
        self.assertNotIsInstance(toolkit, ModuleType)
        self.assertFalse(callable(toolkit))
        self.assertEqual({n for n in dir(toolkit) if not n.startswith('_')}, set(helpers))
        with self.assertRaises(AttributeError):
            toolkit.state = {}
        with self.assertRaises(ImportError):
            exec('from typeast.toolkit import plain', {})
        for name, helper in helpers.items():
            with self.subTest(helper=name):
                self.assertIs(getattr(toolkit, name), helper)
                self.assertNotIn(helper.__name__, typeast.__all__)
                self.assertFalse(hasattr(typeast, helper.__name__))
                with self.assertRaises(ImportError):
                    exec(f'from typeast import {helper.__name__}', {})

    def test_toolkit_validates_values_and_keeps_pandoc_and_path_semantics(self):
        from typeast import toolkit

        fields = toolkit.mapping({'draft': False, 'ids': [1]}, 'options', {'draft', 'ids'})
        self.assertIs(toolkit.bool(fields['draft'], 'draft'), False)
        self.assertEqual(toolkit.text(toolkit.list(fields['ids'], 'ids')[0], 'id'), '1')
        for helper, invalid in ((toolkit.bool, 'false'), (toolkit.bool, 1), (toolkit.text, False),
                                (toolkit.mapping, []), (toolkit.list, 'abc'), (toolkit.list, (1,))):
            with self.subTest(helper=helper, invalid=invalid), self.assertRaisesRegex(ValueError, 'note.label'):
                helper(invalid, 'note.label')
        with self.assertRaisesRegex(ValueError, 'nonempty'):
            toolkit.text('  ', 'title', nonempty=True)
        with self.assertRaisesRegex(ValueError, 'unknown option extra'):
            toolkit.mapping({'extra': 1}, 'note', {'label'})
        fields = toolkit.merge_metadata({'info': {'active': True, 'tags': ['old']}},
                                        {'info': {'tags': ['new']}})
        self.assertEqual(fields, {'info': {'active': True, 'tags': ['new']}})
        self.assertEqual(toolkit.from_meta(toolkit.to_meta(fields)), fields)
        marked = {'t': 'MetaInlines', 'c': [{'t': 'Strong', 'c': [{'t': 'Str', 'c': 'Title'}]}]}
        self.assertEqual(toolkit.plain(marked), 'Title')
        self.assertEqual(toolkit.to_meta('Title', native=marked), marked)
        src = ROOT / 'parts' / 'chapter.md'
        path = toolkit.resource_path(src, '../my file.png')
        self.assertEqual(path, ROOT / 'my file.png')
        self.assertTrue(toolkit.image_target(path).endswith('/my%20file.png'))

    def test_decorators_have_one_public_path_and_no_shared_registration_state(self):
        from types import ModuleType

        import typeast
        from typeast import RenderPipeline, hook, renderer
        from typeast.engine import extensions

        for group, names in (
            (renderer, ('transform', 'write', 'layout')),
            (hook, ('pre_parse', 'post_parse', 'pre_render', 'post_render', 'pre_publish', 'post_publish')),
        ):
            self.assertNotIsInstance(group, ModuleType)
            self.assertFalse(callable(group))
            self.assertEqual({n for n in dir(group) if not n.startswith('_')}, set(names))
            with self.assertRaises(AttributeError):
                group.state = {}
            for name in names:
                with self.subTest(name=name):
                    self.assertIs(getattr(group, name), getattr(extensions, name))
                    self.assertNotIn(name, typeast.__all__)
                    self.assertFalse(hasattr(typeast, name))
                    with self.assertRaises(ImportError):
                        exec(f'from typeast import {name}', {})
        self.assertIs(typeast.parser, extensions.parser)
        self.assertFalse(hasattr(extensions, 'input_provider'))
        for interface in (typeast.input_provider, typeast.BuildInput, typeast.PrePublishContext):
            self.assertTrue(interface.__module__.startswith('typeast.workspace.'))

        @renderer.transform('Div.note')
        def label(ctx):
            pass

        @hook.post_render('count')
        def count(ctx):
            pass

        configured = RenderPipeline(label, count)
        empty = RenderPipeline()
        self.assertEqual([r.declaration.name for r in configured.rules], ['label'])
        self.assertIn('count', configured._hooks)
        self.assertEqual(empty.rules, ())
        self.assertNotIn('count', empty._hooks)

    def test_core_imports_stay_inside_the_engine_even_for_local_imports(self):
        import ast
        from importlib.util import resolve_name
        from typeast import engine

        folder = Path(engine.__file__).parent
        for module in folder.rglob('*.py'):
            package = '.'.join(('typeast', 'engine', *module.parent.relative_to(folder).parts))
            for node in ast.walk(ast.parse(module.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [resolve_name('.' * node.level + (node.module or ''), package)]
                else:
                    continue
                for name in names:
                    if name.split('.')[0] == 'typeast':
                        self.assertTrue(name == 'typeast.engine' or name.startswith('typeast.engine.'),
                                        f'{module.name}:{node.lineno} imports {name}')

    def test_workspace_import_and_parse_do_not_load_the_writer(self):
        script = """
from pathlib import Path
import sys
from typeast.workspace import AppliedWordLayout, ParsedDocument, parse

assert AppliedWordLayout(b'data').data == b'data'
assert 'typeast.builtins' not in sys.modules
source = Path('note.md').resolve()
doc = parse(source)
assert isinstance(doc, ParsedDocument)
assert doc['blocks'][0]['t'] == 'Header'
assert ParsedDocument.from_json(doc.to_json()) == doc
assert not Path('output').exists()
from typeast.workspace.cli import main
main(['parse', str(source), '-o', 'tree.json'])
assert Path('tree.json').is_file()
assert not {'typeast.engine.docx_writer', 'typeast.workspace.word', 'lxml', 'docx',
            'PIL', 'resvg_py'} & sys.modules.keys()
assert not Path('output').exists()
"""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf8')
            (root / 'note.md').write_text('# Example\n', encoding='utf8')
            subprocess.run([sys.executable, '-I', '-B', '-c', script], cwd=root, check=True, timeout=30)

    def test_explicit_pipeline_writes_docx_without_default_extensions(self):
        script = """
from pathlib import Path
from io import BytesIO
import sys
from zipfile import ZipFile

sys.modules['typeast.builtins'] = None
sys.modules['typeast.workspace'] = None
from typeast import RenderPipeline, parser, render_docx

@parser('literal')
def literal(ctx):
    return {'pandoc-api-version': [1, 23], 'meta': {},
            'blocks': [{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.template.body}]}]}

entry = Path('source.txt')
entry.write_text('CustomBody', encoding='utf8')
pipeline = RenderPipeline(literal)
data = render_docx(entry, engine=pipeline)
with ZipFile(BytesIO(data)) as package:
    assert b'CustomBody' in package.read('word/document.xml')
assert list(pipeline.parsers) == ['literal'] and not pipeline.rules
"""
        with TemporaryDirectory() as directory:
            subprocess.run([sys.executable, '-I', '-B', '-c', script], cwd=directory, check=True, timeout=30)

    def test_custom_parser_and_preparsed_parameters_require_no_builtins_or_pandoc(self):
        script = '''
from pathlib import Path
import sys

sys.modules["typeast.builtins"] = None
sys.modules["pypandoc"] = None
for name in ('typeast.engine.docx_writer', 'typeast.workspace', 'lxml', 'PIL', 'resvg_py', 'docx'):
    sys.modules[name] = None
from typeast import LoadedSource, ParameterLoader, RenderPipeline, Template, hook, parser, read_source, renderer, toolkit

assert toolkit.plain(toolkit.to_meta("Title")) == "Title"
assert toolkit.bool(False, "draft") is False

@renderer.transform('Para')
def paragraph(ctx):
    pass

@hook.post_parse('review')
def review(ctx):
    pass

@parser("literal")
def literal(ctx):
    assert ctx.template.body == original
    return {"pandoc-api-version": [1, 23], "meta": {}, "blocks": []}

path = Path("entry.txt").resolve()
original = path.read_text(encoding="utf-8")
assert Template.load(path).body == original
loader = ParameterLoader()
source = loader.load(path)
assert isinstance(source, LoadedSource)
assert source.body == original and source.declared == source.params == {}
tree = RenderPipeline(literal, paragraph, review, parameter_loader=loader).parse(path)
view = read_source(source, tree)
assert view.select(':root')[0].node is tree
assert view.parameters == ((path, {}),)
assert sys.modules["typeast.workspace"] is None
'''
        with TemporaryDirectory() as directory:
            entry = Path(directory) / 'entry.txt'
            entry.write_text('---\n\nOrdinary text\n\n---\n', encoding='utf-8')
            subprocess.run([sys.executable, '-I', '-B', '-c', script], cwd=directory, check=True, timeout=30)

    def test_builtin_helpers_do_not_install_or_load_the_default_registry(self):
        script = """
import sys
from typeast.builtins import assemble, compare_docx, composable_markdown, parse_markdown

assert 'typeast.builtins._defaults' not in sys.modules
assert 'typeast.builtins.hooks.docx_diff' not in sys.modules
assert 'typeast.workspace' not in sys.modules
assert not {'lxml', 'PIL', 'docx', 'resvg_py', 'pypandoc'} & sys.modules.keys()
"""
        subprocess.run([sys.executable, '-I', '-c', script], check=True, timeout=30)

    def test_core_and_default_rules_load_without_workspace(self):
        script = (
            "import sys, typeast\n"
            "assert 'typeast.builtins' not in sys.modules\n"
            "assert set(typeast.__all__) <= set(dir(typeast))\n"
            "engine = typeast.RenderEngine()\n"
            "assert 'running-title' in [r.declaration.name for r in engine.rules] and set(engine.parsers) == {'composable-markdown'} and 'expand' not in engine._hooks\n"
            "assert 'git-review' not in engine._hooks\n"
            "assert not hasattr(engine, 'input_providers')\n"
            "assert 'typeast.builtins.filesystem' not in sys.modules\n"
            "assert 'typeast.builtins.git_input' not in sys.modules\n"
            "assert 'typeast.workspace' not in sys.modules\n"
            "assert not {'typeast.builtins.hooks.git_review', 'typeast.engine.docx_writer', 'lxml', 'docx', "
            "'PIL', 'resvg_py', 'pypandoc'} & sys.modules.keys()\n"
        )
        subprocess.run([sys.executable, '-I', '-c', script], check=True)

    def test_installed_module_entry_points_in_an_isolated_workspace(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf-8')
            (root / 'entry.md').write_text('# Example\n', encoding='utf-8')
            for module in ('typeast', 'typeast.workspace'):
                with self.subTest(module=module):
                    args = ['publish', 'entry.md', '-o', module + '.docx']
                    result = subprocess.run([sys.executable, '-I', '-m', module, *args],
                                            cwd=root, capture_output=True, text=True, encoding='utf-8')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue((root / args[-1]).is_file())

    def test_engine_package_has_no_cli_entry_point(self):
        for module in ('typeast.engine', 'typeast.engine.cli'):
            with self.subTest(module=module):
                result = subprocess.run([sys.executable, '-I', '-m', module, '--help'],
                                        capture_output=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(module.encode(), result.stderr)
