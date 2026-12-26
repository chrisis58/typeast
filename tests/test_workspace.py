from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from typeast.workspace.cli import main
from typeast.workspace.config import find_root, resolve_source, merge
from typeast.workspace.pipeline import atomic_write

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'examples'


class WorkspaceTests(unittest.TestCase):
    def test_local_plugins_are_scoped_to_the_workspace_source_directory(self):
        from typeast.workspace.pipeline import WorkspaceEngine

        before = list(sys.path)
        with tempfile.TemporaryDirectory() as directory:
            for name in ("first", "second"):
                root = Path(directory) / name
                package = root / "custom" / "json"
                package.mkdir(parents=True)
                (package / "values.py").write_text(f'VALUE = "{name}"\n', encoding="utf-8")
                (package / "__init__.py").write_text(
                    "from .values import VALUE\n"
                    "def Plugin(root, options):\n"
                    "    return VALUE + options['suffix']\n", encoding="utf-8")
                (root / "pyproject.toml").write_text(
                    '[[tool.typeast.plugins]]\nfactory = "json::Plugin"\npath = "custom"\n'
                    '[tool.typeast.plugins.options]\nsuffix = "!"\n', encoding="utf-8")
                self.assertEqual(WorkspaceEngine(root, None).plugins, [name + "!"])
                self.assertEqual(sys.path, before)
                self.assertIs(sys.modules["json"], json)

    def test_double_colon_callbacks(self):
        from typeast.workspace.config import load_callable, load_config

        self.assertIs(load_callable('json::loads'), json.loads)
        for spec in ('json:loads', 'json::', 'json:::loads', 'json::loads::extra', '::loads'):
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, 'module::callable'):
                load_callable(spec)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'pyproject.toml'
            for old in ('plugins = [{factory = "example:plugin"}]', 'validator = "json:loads"'):
                path.write_text('[tool.typeast]\n' + old, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'module::callable'):
                    load_config(root)

    def test_toml_keeps_plugin_order_and_options_and_ignores_other_tools(self):
        from typeast.workspace.config import load_config

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text(
                '[project]\nname = "sample"\n[tool.other]\noutput-dir = "ignored"\n'
                '[tool.typeast]\nvalidator = "sample::verify"\n'
                '[[tool.typeast.plugins]]\nfactory = "sample::first"\n'
                '[tool.typeast.plugins.options]\nstrict = true\n'
                '[[tool.typeast.plugins]]\nfactory = "sample::second"\n', encoding='utf-8-sig')
            self.assertEqual(load_config(root), {
                'validator': 'sample::verify',
                'plugins': [{'factory': 'sample::first', 'options': {'strict': True}},
                            {'factory': 'sample::second'}],
            })

    def test_verify_dispatches_configured_validator(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / 'sample.docx'
            (root / 'pyproject.toml').write_text(
                '[tool.typeast]\n'
                'validator = "custom.module::verify"\n', encoding='utf-8')
            with patch('typeast.workspace.config.load_callable') as loader, redirect_stdout(StringIO()):
                main(['verify', str(source), '--quiet'])
            loader.assert_called_once_with('custom.module::verify')
            loader.return_value.assert_called_once_with(source, root / 'sample-word.docx',
                                                         root / 'sample-word-check.json', root / 'sample-word.pdf')

    def test_verify_fails_without_a_validator(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf-8')
            stderr = StringIO()
            with patch('typeast.workspace.config.load_callable') as loader, redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as raised:
                    main(['verify', str(root / 'sample.docx'), '--quiet'])
            self.assertEqual(raised.exception.code, 1)
            self.assertIn('validator = "module::callable"', stderr.getvalue())
            loader.assert_not_called()

    def test_find_root_locates_workspace(self):
        self.assertEqual(find_root(FIXTURE / 'pages/notes.md'), FIXTURE)

    def test_resolve_source_accepts_fixture_markdown(self):
        source, manuscript = resolve_source(FIXTURE, FIXTURE / 'pages/notes.md')
        self.assertEqual(source, (FIXTURE / 'pages/notes.md').resolve())
        self.assertEqual(manuscript, (FIXTURE / 'pages').resolve())

    def test_resolve_source_rejects_outside_source_or_missing(self):
        for path in (FIXTURE / 'pyproject.toml', FIXTURE / 'pages/missing.md', FIXTURE / 'pages/missing.txt'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                resolve_source(FIXTURE, path)

    def test_shared_defaults_preserve_nested_overrides(self):
        defaults = {'docx': {'a': 1, 'b': {'x': 'old', 'y': True}}}
        overrides = {'docx': {'b': {'x': 'new'}}}
        result = merge(defaults, overrides)
        self.assertEqual(result['docx']['b']['x'], 'new')
        self.assertTrue(result['docx']['b']['y'])
        self.assertEqual(defaults['docx']['b']['x'], 'old')

    def test_renderer_and_scoped_style_registration_is_atomic(self):
        from typeast import RenderEngine, StyleSpec, renderer

        @renderer('synthetic-note')
        def note(ctx):
            return ctx.blocks

        engine = RenderEngine()
        style = StyleSpec('Synthetic Note', 'paragraph')
        with self.assertRaisesRegex(ValueError, 'Unknown style renderer'):
            engine.register(note, styles=(style,), scoped_styles={'missing': (style,)})
        self.assertNotIn('synthetic-note', engine.renderers)

        def interrupted_styles():
            yield style
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            engine.register(note, styles=interrupted_styles())
        self.assertNotIn('synthetic-note', engine.renderers)
        engine.register(note, scoped_styles={'synthetic-note': (style,)})
        self.assertIs(engine.renderers['synthetic-note'], note)

    def test_atomic_output_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'nested/output.docx'
            atomic_write(target, b'first')
            atomic_write(target, b'second')
            self.assertEqual(target.read_bytes(), b'second')
            self.assertEqual(list(target.parent.iterdir()), [target])
