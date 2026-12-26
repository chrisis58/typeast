"""Template preflight shares build configuration without generating output."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast.builtins import assemble
from typeast import parser
from typeast import edit_bindings, post_parse, pre_parse, pre_publish, pre_render, renderer
from typeast.workspace.cli import main
from typeast.workspace import check


class CheckCommandTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding='utf-8')
        return path

    def test_check_uses_profile_plugins_includes_and_dynamic_children(self):
        config = self.write('custom.toml', '[tool.typeast]\n'
                                           'source-root = "."\n'
                                           'plugins = [{ factory = "sample::plugin" }]\n')
        self.write('profiles.yml', 'profiles: {preview: {parser: children, build: {post-parse: [ast-step], pre-render: [render-step]}}}\n')
        self.write('child.md', '---\nrenderer: custom\n---\nText')
        root = self.write('entry.md', '---\ninclude: profiles.yml\nbuild: {pre-publish: [word-step, git-review]}\n---\nText')
        expanded = []
        parsed = []

        @parser('children')
        def children(ctx):
            expanded.append(ctx.template.path)
            return assemble(ctx, [Path('child.md')])

        @post_parse('ast-step')
        def ast_step(ctx):
            with edit_bindings(ctx) as bindings:
                renderer_name, _, blocks = bindings[0]
                self.assertEqual(renderer_name, 'custom')
                parsed.append(blocks[0]['t'])

        @pre_render('render-step')
        def render_step(ctx):
            self.fail('Check must not run render preparation')

        @renderer('custom')
        def custom(ctx):
            self.fail('Check must not render leaf parts')

        @pre_publish('word-step', requires_word=True)
        def word_step(ctx):
            self.fail('Check must not execute Word steps')

        def install(engine):
            engine.register(children, ast_step, render_step, custom, word_step)

        plugin = SimpleNamespace(install=install, prepare_markdown=lambda *args: parsed.append('workspace'))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin) as loader, \
                patch('typeast.workspace.pipeline._render_docx_from_ast') as render_docx, \
                patch('typeast.workspace.review.default_base') as git, \
                patch('typeast.workspace.word.update_with_word') as word, redirect_stdout(StringIO()) as stdout:
            main(['check', str(root), '--profile', 'preview', '--config', str(config)])
        loader.assert_called_once_with('sample::plugin')
        self.assertEqual(expanded, [root])
        self.assertEqual(parsed, ['Para', 'workspace'])
        self.assertIn('Template check passed', stdout.getvalue())
        render_docx.assert_not_called()
        git.assert_not_called()
        word.assert_not_called()
        self.assertFalse((self.root / 'output').exists())
        self.assertFalse(list(self.root.glob('*.docx')))

    def test_detects_invalid_template_assembly_and_effective_queues(self):
        child = self.root / 'child.md'
        compose = '[Child](child.md){.compose}'
        cases = [
            ('---\nrenderer: typo\n---\nText', None, r'entry\.md: Unknown renderer'),
            (compose, None, r'child\.md'),
            (compose, '---\nrenderer: typo\n---\nText', r'child\.md: Unknown renderer'),
            (compose, '[Entry](entry.md){.compose}', 'Circular template reference'),
            ('---\nbuild: {pre-parse: [typo]}\n---\nText', None, 'Unknown preprocessor'),
            ('---\nbuild: {post-render: typo}\n---\nText', None, 'post-render must be a list'),
            ('---\nbuild: {post-render: [typo]}\n---\nText', None, 'unknown postprocessor'),
            ('---\nbuild: {post-publish: [typo]}\n---\nText', None, 'unknown post-publish action'),
            ('---\nbuild: {post-parse: [svg-rasterize]}\n---\nText', None, 'belongs in build.pre-render'),
            ('---\nbuild: {pre-render: [blank-compact]}\n---\nText', None, 'belongs in build.post-parse'),
            ('---\nbuild: {post-render: [word-update]}\n---\nText', None, 'belongs in build.pre-publish'),
            ('---\nbuild: {post-render: [git-review]}\n---\nText', None, 'belongs in build.pre-publish'),
            ('---\nbuild: {pre-publish: [typo]}\n---\nText', None, 'unknown postprocessor'),
        ]
        for entry, nested, error in cases:
            with self.subTest(error=error, entry=entry):
                root = self.write('entry.md', entry)
                if nested is None:
                    child.unlink(missing_ok=True)
                else:
                    self.write('child.md', nested)
                with self.assertRaisesRegex(ValueError, error):
                    check(root)

    def test_invalid_profile_exits_with_diagnostic(self):
        root = self.write('entry.md', 'Text')
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main(['check', str(root), '--profile', 'missing'])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("unknown build profile 'missing'", stderr.getvalue())
