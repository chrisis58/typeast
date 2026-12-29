"""The PARSE endpoint shares build configuration without generating output."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast.builtins import assemble
from typeast import hook, parser, renderer, workspace
from typeast.workspace.cli import main
from typeast.workspace import parse


class ParseCommandTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding='utf-8')
        return path

    def test_parse_replaces_the_old_command_and_workspace_entry(self):
        self.assertIs(workspace.parse, parse)
        self.assertIn('parse', workspace.__all__)
        self.assertNotIn('check', workspace.__all__)
        self.assertFalse(hasattr(workspace, 'check'))
        self.assertFalse(hasattr(workspace.WorkspaceEngine, 'check_assembly'))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            main(['check', 'entry.md'])
        self.assertEqual(caught.exception.code, 2)
        with redirect_stdout(StringIO()) as output, self.assertRaises(SystemExit) as help_exit:
            main(['parse', '--help'])
        self.assertEqual(help_exit.exception.code, 0)
        self.assertIn('post-parse', output.getvalue())
        self.assertIn('pre-render', output.getvalue())

    def test_parse_uses_profile_plugins_includes_and_dynamic_children(self):
        config = self.write('custom.toml', '[tool.typeast]\n'
                                           'source-root = "."\n'
                                           'plugins = [{ factory = "sample::plugin" }]\n')
        self.write('profiles.yml', 'profiles: {preview: {parser: children, build: {post-parse: [ast-step], pre-render: [render-step]}}}\n')
        self.write('child.md', '---\nclasses: [custom]\n---\nText')
        root = self.write('entry.md', '---\ninclude: profiles.yml\nbuild: {pre-publish: [word-step, git-review]}\n---\nText')
        expanded = []
        parsed = []

        @parser('children')
        def children(ctx):
            expanded.append(ctx.template.path)
            return assemble(ctx, [Path('child.md')])

        @hook.post_parse('ast-step')
        def ast_step(ctx):
            node, = ctx.select('Div.custom')
            parsed.append(node['c'][1][0]['t'])

        @hook.pre_render('render-step')
        def render_step(ctx):
            self.fail('Parse must not run render preparation')

        @renderer.transform('.custom', name='custom', when='leave')
        def custom(ctx):
            self.fail('Parse must not render leaf parts')

        @hook.pre_publish('word-step', requires_word=True)
        def word_step(ctx):
            self.fail('Parse must not execute Word steps')

        def install(engine):
            engine.register(children, ast_step, render_step, custom, word_step)

        plugin = SimpleNamespace(install=install, prepare_markdown=lambda *_: self.fail('Implicit callback'))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin) as loader, \
                patch('typeast.engine.docx_writer._render_docx_from_ast') as render_docx, \
                patch('typeast.builtins.hooks.git_review.default_base') as git, \
                patch('typeast.workspace.word.update_with_word') as word, redirect_stdout(StringIO()) as stdout:
            main(['parse', str(root), '--profile', 'preview', '--config', str(config)])
        loader.assert_called_once_with('sample::plugin')
        self.assertEqual(expanded, [root])
        self.assertEqual(parsed, ['Para'])
        self.assertIn('Template parsed', stdout.getvalue())
        render_docx.assert_not_called()
        git.assert_not_called()
        word.assert_not_called()
        self.assertFalse((self.root / 'output').exists())
        self.assertFalse(list(self.root.glob('*.docx')))

    def test_detects_invalid_template_assembly_and_effective_queues(self):
        child = self.root / 'child.md'
        compose = '[Child](child.md){.compose}'
        cases = [
            ('---\nclasses: typo\n---\nText', None, r'entry\.md: classes must be'),
            (compose, None, r'child\.md'),
            (compose, '---\nclasses: typo\n---\nText', r'child\.md: classes must be'),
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
                    parse(root)

    def test_invalid_profile_exits_with_diagnostic(self):
        root = self.write('entry.md', 'Text')
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main(['parse', str(root), '--profile', 'missing'])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("unknown build profile 'missing'", stderr.getvalue())
