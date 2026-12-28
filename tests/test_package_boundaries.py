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
        for module in ("engine/pipeline", "engine/extensions", "engine/validation", "engine/docx_validation",
                       "engine/markdown_reader", "engine/source_parameters",
                       "engine/rules", "engine/selectors", "engine/sources", "engine/scopes", "engine/tracking",
                       "builtins/rules/pagination", "builtins/rules/tables", "workspace/cli",
                       "workspace/pipeline",
                       "builtins/rules/markdown", "builtins/hooks/git_review", "builtins/hooks/numbered_references",
                       "builtins/parsers/composable_markdown",
                       "builtins/parsers/composition", "builtins/parsers/assembly"):
            self.assertIn(f"typeast/{module}.py", files)
        self.assertNotIn("typeast/build/pipeline.py", files)
        self.assertNotIn("typeast/engine.py", files)
        self.assertNotIn("typeast/engine/markdown.py", files)
        self.assertNotIn("typeast/builtins.py", files)
        self.assertNotIn("typeast/_compat.py", files)
        self.assertNotIn("typeast/workspace/review.py", files)
        self.assertNotIn("typeast/workspace/verification.py", files)
        self.assertNotIn("typeast/engine/cli.py", files)
        self.assertNotIn("typeast/engine/__main__.py", files)
        for module in ("engine/parameters", "engine/options", "engine/arguments", "engine/inputs",
                       "workspace/inputs", "builtins/git_input"):
            self.assertIn(f"typeast/{module}.py", files)
        self.assertNotIn("typeast/builtins/parsers/markdown.py", files)
        scripts = {ep.name: ep.value for ep in distribution.entry_points if ep.group == 'console_scripts'}
        self.assertEqual(scripts, {'typeast': 'typeast.workspace.cli:main'})
        modules = {file for file in files if file.endswith('.py')}
        self.assertTrue(all(file.startswith('typeast/') for file in modules))
        self.assertEqual({file.split('/')[1] for file in modules},
                         {'__init__.py', '__main__.py', 'engine', 'workspace', 'builtins'})
        for topic in ('composable-markdown', 'running-title', 'keep-together', 'table-header', 'layout'):
            for suffix in ('.md', '.zh-CN.md'):
                self.assertIn(f'typeast/docs/{topic}{suffix}', files)
        for obsolete in ('engine/bindings.py', 'engine/keep_together.py', 'docs/markdown.md',
                         'docs/markdown.zh-CN.md', 'builtins/renderers.py'):
            self.assertNotIn(f'typeast/{obsolete}', files)
        self.assertFalse(any('/renderers/' in path or path.endswith('/renderers.py') for path in files))
        self.assertIn('typeast/workspace/templates/workspace/{{cookiecutter.__slug}}/'
                      'src/{{cookiecutter.__module}}/rules.py', files)
        self.assertNotIn('typeast/docs/markdown-parser.md', files)
        self.assertNotIn('typeast/docs/markdown-parser.zh-CN.md', files)
        self.assertIn('typeast/presets/review.yml', files)
        self.assertIn('typeast/workspace/templates/workspace/{{cookiecutter.__slug}}/'
                      'src/{{cookiecutter.__module}}/presets/reading.yml', files)
        self.assertIn('typeast/workspace/templates/workspace/cookiecutter.json', files)

    def test_public_packages_and_default_registration(self):
        import typeast
        from typeast import builtins, engine, workspace
        from typeast.workspace import pipeline

        self.assertIs(typeast.RenderEngine, engine.RenderEngine)
        self.assertIs(typeast.PostPublishContext, engine.PostPublishContext)
        self.assertIs(workspace.WorkspaceEngine, pipeline.WorkspaceEngine)
        self.assertFalse(hasattr(workspace, "build"))
        self.assertFalse(hasattr(builtins, "markdown"))
        self.assertIs(engine.RenderEngine().parsers["composable-markdown"], builtins.composable_markdown)
        self.assertIn(builtins.running_header, [r.callback for r in engine.RenderEngine().rules])
        self.assertEqual(engine.RenderPipeline().rules, ())
        workspace_engine = workspace.WorkspaceEngine(ROOT, None, config={})
        self.assertIs(workspace_engine._hooks["git-review"].callback, builtins.git_review)

    def test_core_and_default_rules_load_without_workspace(self):
        script = (
            "import sys, typeast\n"
            "engine = typeast.RenderEngine()\n"
            "assert 'running-title' in [r.declaration.name for r in engine.rules] and set(engine.parsers) == {'composable-markdown'} and 'expand' not in engine._hooks\n"
            "assert 'git-review' not in engine._hooks\n"
            "assert 'typeast.workspace' not in sys.modules\n"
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
