"""Terminal, pipe and JSON contracts for workspace result commands."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import StyleSet, StyleSpec, hook, renderer
from typeast.workspace import inspect_pipeline
from typeast.workspace.cli import main
from typeast.workspace.locking import publish_lock


class Terminal(StringIO):
    def isatty(self):
        return True


class CommandDisplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / 'pyproject.toml'
        self.source = self.root / 'report.md'
        self.config.write_text('[tool.typeast]\nsource-root = "."\n', encoding='utf-8')
        self.source.write_text('Example\n', encoding='utf-8')
        # Rich may retain a reference to os.environ. Restore only these keys,
        # since clearing the entire mapping can lose empty Git variables on Windows.
        for key, value in {'TERM': 'xterm-256color', 'NO_COLOR': '1', 'COLUMNS': '105'}.items():
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ[key])
            else:
                self.addCleanup(os.environ.pop, key, None)
            os.environ[key] = value

    def run_cli(self, *args, out=StringIO, err=StringIO, status=0):
        stdout, stderr = out(), err()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            if status:
                with self.assertRaises(SystemExit) as raised:
                    main(list(map(str, args)))
                self.assertEqual(raised.exception.code, status)
            else:
                main(list(map(str, args)))
        return stdout.getvalue(), stderr.getvalue()

    def plugin(self, *handlers):
        self.config.write_text(
            '[tool.typeast]\n'
            'source-root = "."\n'
            'plugins = [{ factory = "sample::plugin" }]\n', encoding='utf-8')
        installed = SimpleNamespace(install=lambda engine: engine.register(*handlers))
        return patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: installed)

    def test_auto_uses_the_destination_of_each_message(self):
        args = ('parse', self.source)
        plain, errors = self.run_cli(*args, err=Terminal)
        self.assertEqual(plain, f'Template parsed: {self.source}\n')
        self.assertEqual(errors, '')
        rich, _ = self.run_cli(*args, out=Terminal)
        self.assertIn('Through post-parse', rich)
        self.assertNotIn('\x1b', rich)
        self.assertEqual(self.run_cli(*args, '--format', 'plain', out=Terminal)[0], plain)
        self.assertEqual(self.run_cli(*args, '--format', 'rich')[0], rich)
        os.environ['TERM'] = 'dumb'
        self.assertEqual(self.run_cli(*args, out=Terminal)[0], plain)
        self.assertEqual(self.run_cli(*args, '--format', 'rich', out=Terminal)[0], rich)

    def test_catalog_format_before_and_after_category_and_no_color(self):
        args = ('hooks', '--builtins')
        before, _ = self.run_cli('inspect', '--format', 'rich', *args)
        after, _ = self.run_cli('inspect', *args, '--format', 'rich')
        self.assertEqual(before, after)
        self.assertIn('Registered hooks', before)
        self.assertRegex(before, r'word-update\s+Yes')
        self.assertEqual(before.count('pre-publish'), 1)
        self.assertNotIn('\x1b', before)
        plain, _ = self.run_cli('inspect', *args)
        self.assertEqual(plain, self.run_cli('inspect', *args, '--format', 'plain', out=Terminal)[0])
        self.assertNotIn('Registered hooks', plain)
        os.environ.pop('NO_COLOR')
        colored, _ = self.run_cli('inspect', *args, out=Terminal)
        self.assertIn('\x1b[', colored)
        self.assertNotIn('\x1b', self.run_cli('inspect', *args, '--format', 'rich')[0])

    def test_narrow_catalog_rule_styles_and_literal_plugin_text(self):
        styles = StyleSet('sample.body', (StyleSpec('Body', options={'size-pt': 12}),))

        @renderer.transform('.note', name='中文', styles=(styles,), summary='Keep [red]literal[/red] text.')
        def example(ctx):
            return None

        os.environ['COLUMNS'] = '44'
        with self.plugin(example):
            flags = ('--format', 'rich', '--config', self.config)
            overview, _ = self.run_cli('inspect', *flags)
            for part in ('PARSERS', 'HOOKS', 'RENDERER', 'STYLE SETS',
                         '中文', '.note', '[red]literal[/red]', 'sample.body', 'svg-rasterize'):
                self.assertIn(part, overview)
            self.assertNotIn('…', overview)
            detail, _ = self.run_cli('inspect', *flags, 'renderer', '中文')
            self.assertIn('Selector', detail)
            self.assertIn('中文', detail)
            details, _ = self.run_cli('inspect', *flags, 'styles', 'sample.body')
            for part in ('Body', 'size-pt', '12', '中文'):
                self.assertIn(part, details)
        empty, _ = self.run_cli('inspect', 'styles', '--builtins', '--format', 'rich')
        self.assertIn('No registered style sets', empty)

    def test_markdown_help_is_loaded_only_for_named_items(self):
        with patch('typeast.workspace.inspection._read_docs') as read:
            self.run_cli('inspect', '--builtins', '--format', 'rich')
            read.assert_not_called()
        args = ('inspect', 'hooks', 'svg-rasterize', '--builtins', '--lang', 'zh')
        plain, _ = self.run_cli(*args)
        self.assertIn('```markdown', plain)
        rich, _ = self.run_cli(*args, '--format', 'rich')
        self.assertIn('将 SVG 插图嵌入 DOCX', rich)
        self.assertIn('pre-render: [svg-rasterize]', rich)
        self.assertIn('typeast::docs/svg-rasterize.zh-CN.md', rich)
        self.assertNotIn('```', rich)

    def test_pipeline_shows_actual_queues_and_stops_at_post_parse(self):
        calls = []

        @hook.post_parse('normalize')
        def normalize(ctx):
            calls.append('post-parse')

        @hook.pre_render('later')
        def later(ctx):
            self.fail('unexpected pre-render')

        @hook.pre_publish('refresh', requires_word=True)
        def refresh(ctx):
            self.fail('unexpected Word invocation')

        self.source.write_text('---\nprofiles:\n  draft:\n    build:\n'
                               '      post-parse: [normalize, normalize]\n'
                               '      pre-render: [later]\n'
                               '      pre-publish: [git-review, refresh]\n'
                               '      post-publish: [export-pdf]\n---\n'
                               '[Intro](intro.md){.compose #first}\n\n'
                               '[More](intro.md){.compose #second}', encoding='utf-8')
        (self.root / 'intro.md').write_text('Example', encoding='utf-8')
        with self.plugin(normalize, later, refresh) as loader:
            result, errors = self.run_cli('inspect', '--format', 'rich', 'pipeline', self.source,
                                          '--profile', 'draft', '--skip-hook', 'git-review', '-o', self.root / 'custom.docx')
        self.assertEqual(errors, '')
        loader.assert_called_once_with('sample::plugin')
        self.assertEqual(calls, ['post-parse', 'post-parse'])
        self.assertFalse((self.root / 'custom.docx').exists())
        self.assertEqual(result.count('normalize'), 2)
        self.assertNotIn('git-review', result)
        self.assertRegex(result, r'refresh\s+Word')
        self.assertRegex(result, r'export-pdf\s+Word')
        # The input graph loads intro.md once. Both insertion sites remain in the document.
        for part in ('draft', '2 templates', '3 parts', 'custom.docx', 'sample::plugin'):
            self.assertIn(part, result)
        labels = ['CHECKED', 'INIT', 'LOAD', 'PARSE', 'normalize', 'PLANNED', 'later',
                  'RENDER', 'refresh', 'PUBLISH', 'export-pdf', 'DOCUMENT ORDER', '#first', '#second']
        positions = [result.index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(result.count('intro.md'), 2)

    def test_pipeline_keeps_additional_divs(self):
        self.source.write_text(':::: {#outer .extra}\n::: {#extra .extra}\n'
                               'Body\n:::\n::::\n', encoding='utf-8')
        result, _ = self.run_cli('inspect', 'pipeline', self.source, '--format', 'rich', '--explain', 'Div.extra')
        self.assertIn('Rule preview', result)
        self.assertIn('#extra', result)
        self.assertIn('1 template', result)
        self.assertIn('No Word steps', result)

    def test_json_wins_without_changing_schema_or_reading_a_console(self):
        with patch('typeast.workspace.cli.console_for', side_effect=AssertionError):
            for args in [('inspect', '--builtins'), ('inspect', 'pipeline', self.source),
                         ('parse', self.source), ('inspect', 'hooks', 'missing', '--builtins')]:
                with self.subTest(args=args):
                    status = int('missing' in args)
                    actual, err = self.run_cli(*args, '--json', '--format', 'rich',
                                               out=Terminal, err=Terminal, status=status)
                    plain, _ = self.run_cli(*args, '--json', status=status)
                    self.assertEqual(actual, plain)
                    self.assertEqual(err, '')
                    self.assertEqual(json.loads(actual)['ok'], status == 0)
                    self.assertNotIn('word_steps', actual)
                    self.assertNotIn('\x1b', actual)
                    if 'pipeline' in args:
                        expected = dict(schema_version=3, command='inspect pipeline', ok=True,
                                        diagnostics=[], **inspect_pipeline(self.source))
                        self.assertEqual(json.loads(actual), expected)

    def test_parse_json_is_a_diagnostic_summary_with_an_optional_output_path(self):
        self.source.write_text('---\nprofiles: {draft: {title: Draft}}\n---\nExample\n', encoding='utf-8')
        args = 'parse', self.source, '--json', '--profile', 'draft'
        expected = dict(schema_version=3, command='parse', ok=True, diagnostics=[],
                        source=str(self.source), profile='draft', resource_base='.',
                        input={'provider': 'filesystem', 'identity': None})
        before = set(self.root.rglob('*'))
        out, err = self.run_cli(*args)
        self.assertEqual(err, '')
        self.assertEqual(json.loads(out), expected)
        self.assertEqual(set(self.root.rglob('*')), before)
        target = self.root / 'new/tree.JSON'
        out, err = self.run_cli(*args, '--output', target, '--format', 'rich', out=Terminal)
        self.assertEqual(err, '')
        self.assertEqual(json.loads(out), dict(expected, output=str(target)))
        self.assertEqual(json.loads(target.read_bytes())['meta']['title']['c'], 'Draft')
        for form in ('plain', 'rich'):
            with self.subTest(form=form):
                path = self.root / f'{form}.json'
                out, err = self.run_cli('parse', self.source, '-o', path, '--format', form)
                self.assertEqual(err, '')
                self.assertIn('Template parsed', out)
                self.assertIn('AST', out)
                self.assertIn(path.name, out)
                self.assertNotIn('pandoc-api-version', out)

    def test_parse_export_does_not_replace_outputs_or_write_an_invalid_build(self):
        path = self.root / 'unchanged.json'
        path.write_text('keep', encoding='utf-8')
        with patch('typeast.workspace.pipeline.initialize_workspace', side_effect=AssertionError):
            out, _ = self.run_cli('parse', self.source, '-o', path, '--json', status=1)
        error = json.loads(out)['diagnostics'][0]
        self.assertEqual((error['code'], error['field'], error['path']), ('output_exists', 'output', str(path)))
        self.assertEqual(path.read_bytes(), b'keep')
        out, _ = self.run_cli('parse', self.source, '-o', path / 'tree.json', '--json', status=1)
        self.assertEqual(json.loads(out)['diagnostics'][0]['code'], 'io_error')
        self.assertEqual(path.read_bytes(), b'keep')
        target = self.root / 'missing/tree.json'
        self.source.write_text('---\nbuild: {post-parse: [typo]}\n---\nText', encoding='utf-8')
        out, _ = self.run_cli('parse', self.source, '-o', target, '--json', status=1)
        self.assertFalse(json.loads(out)['ok'])
        self.assertNotIn('output', json.loads(out))
        self.assertFalse(target.parent.exists())

    def test_parse_handles_a_late_collision_and_unencodable_data_without_partial_files(self):
        target = self.root / 'tree.json'
        self.source.write_text('---\nbuild: {post-parse: [step]}\n---\nText', encoding='utf-8')

        @hook.post_parse('step')
        def step(ctx):
            print('plugin log')
            if case == 'output_exists':
                target.write_bytes(b'concurrent output')
            else:
                ctx.ast['blocks'][0]['extra'] = object()

        with self.plugin(step):
            for case in ('invalid_ast', 'output_exists'):
                with self.subTest(case=case):
                    out, err = self.run_cli('parse', self.source, '-o', target, '--json', status=1)
                    self.assertEqual(err.strip(), 'plugin log')
                    diagnostic = json.loads(out)['diagnostics'][0]
                    self.assertEqual((diagnostic['code'], diagnostic['path']), (case, str(target)))
                    self.assertEqual(list(self.root.glob('*.tmp')), [])
                    if case == 'output_exists':
                        self.assertEqual(target.read_bytes(), b'concurrent output')
                    else:
                        self.assertFalse(target.exists())

    def test_json_argument_errors_report_the_selected_query_and_exit_two(self):
        cases = [
            (['init', '.', '--starter', 'unknown', '--json'], 'init', '--starter'),
            (['parse', '--json'], 'parse', 'source'),
            (['render', '--json'], 'render', 'source'),
            (['publish', '--json'], 'publish', 'source'),
            (['render', self.source, '--keep-intermediate', '--json'], 'render', '--keep-intermediate'),
            (['publish', '--progress', 'bad', '--json'], 'publish', '--progress'),
            (['parse', self.source, '-o', 'out.docx', '--json'], 'parse', '-o'),
            (['parse', self.source, '-o', '-', '--json'], 'parse', '-o'),
            (['parse', self.source, '--keep-intermediate', '--json'], 'parse', '--keep-intermediate'),
            (['parse', self.source, '--set', '--json'], 'parse', '--set'),
            (['parse', self.source, '--json', '--unknown'], 'parse', '--unknown'),
            (['inspect', 'rules', '--json'], 'inspect', 'rules'),
            (['inspect', '--json', 'pipeline'], 'inspect pipeline', 'source'),
            (['inspect', 'pipeline', self.source, '--explain', '--json'], 'inspect pipeline', '--explain'),
            (['inspect', 'renderer', 'section', '--lang', 'xx', '--json'], 'inspect renderer', '--lang'),
            (['inspect', '--json', 'hooks', 'git-review', '--extra'], 'inspect hooks', '--extra'),
            (['inspect', 'renderer', '--config', self.config, '--builtins', '--json'], 'inspect renderer', '--builtins'),
            (['inspect', '--builtins', 'pipeline', self.source, '--json'], 'inspect pipeline', '--builtins'),
            (['inspect', '--config', 'pipeline', '--format', 'bad', '--json'], 'inspect', '--format'),
        ]
        with patch('typeast.workspace.cli._query') as query:
            for args, command, fragment in cases:
                with self.subTest(args=args):
                    out, err = self.run_cli(*args, out=Terminal, err=Terminal, status=2)
                    self.assertEqual(err, '')
                    self.assertEqual(len(out.splitlines()), 1)
                    payload = json.loads(out)
                    diagnostic, = payload.pop('diagnostics')
                    self.assertEqual(payload, dict(schema_version=3, command=command, ok=False))
                    self.assertEqual(diagnostic['code'], 'invalid_arguments')
                    self.assertIn(fragment, diagnostic['message'])
                    self.assertIn(f'typeast {command} --help', diagnostic['hint'])
            query.assert_not_called()

    def test_json_help_errors_keep_plugin_output_off_stdout(self):
        def broken_plugin(*args, **kwargs):
            print('Loading plugin')
            raise ValueError('Invalid configuration')

        with patch('typeast.workspace.inspection.extension_registry', side_effect=broken_plugin) as load:
            out, err = self.run_cli('parse', '--config', self.config, '--help', '--json', status=2)
            self.assertEqual(err, 'Loading plugin\n')
            diagnostic, = json.loads(out)['diagnostics']
            self.assertEqual(diagnostic['code'], 'invalid_arguments')
            self.assertIn('Invalid configuration', diagnostic['message'])
            out, err = self.run_cli('parse', '--config', '--help', '--json', status=2)
            self.assertEqual(err, '')
            self.assertIn('--config', json.loads(out)['diagnostics'][0]['message'])
            load.assert_called_once()

    def test_json_does_not_replace_help_or_change_unrelated_usage_errors(self):
        for args in (['parse', '--json', '--help'], ['inspect', 'renderer', '--help', '--json'],
                     ['render', '--help', '--json'], ['publish', '--json', '--help']):
            with self.subTest(args=args):
                with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                    with self.assertRaises(SystemExit) as shown:
                        main(args)
                self.assertEqual(shown.exception.code, 0)
                self.assertIn('usage:', out.getvalue())
                self.assertEqual(err.getvalue(), '')
        for args in (['init', '--starter', 'invalid'], ['inspect', 'pipeline'],
                     ['parse', '--format', 'bad', '--', '--json'],
                     ['clean', '--json'], ['publish'], ['render', '--progress', 'bad', '--', '--json']):
            with self.subTest(args=args):
                out, err = self.run_cli(*args, status=2)
                self.assertEqual(out, '')
                self.assertIn('usage:', err)

    def test_diagnostic_fields_cycles_and_plain_errors(self):
        self.source.write_text('---\nparser: not-a-parser\n---\nExample', encoding='utf-8')
        out, err = self.run_cli('parse', self.source, err=Terminal, status=1)
        self.assertEqual(out, '')
        for part in ('Parse failed', 'unknown_parser', 'Source', 'Field', 'Hint', 'not-a-parser'):
            self.assertIn(part, err)
        self.source.write_text('[Again](report.md){.compose}', encoding='utf-8')
        _, err = self.run_cli('inspect', 'pipeline', self.source, '--format', 'rich', status=1)
        for part in ('Inspect failed', 'template_cycle', 'Circular template reference', 'Hint'):
            self.assertIn(part, err)
        self.assertGreaterEqual(err.count('report.md'), 2)
        _, err = self.run_cli('parse', self.source, '--format', 'plain', err=Terminal, status=1)
        self.assertTrue(err.startswith('Error: '))
        self.assertNotIn('Parse failed', err)

    def test_document_commands_resolve_an_explicit_path_from_a_subdirectory(self):
        self.config.write_text('[tool.typeast]\nsource-root = "pages"\n',
                               encoding='utf-8')
        pages = self.root / 'pages'
        pages.mkdir()
        entry = pages / 'start.md'
        entry.write_text('# Default\n', encoding='utf-8')
        folder = self.root / 'other'
        folder.mkdir()
        (folder / 'pyproject.toml').write_text('[tool.other]\n', encoding='utf-8')
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder)
        relative = Path('../pages/start.md')
        for args in (('parse',), ('inspect', 'pipeline')):
            out, _ = self.run_cli(*args, relative, '--json')
            self.assertEqual(json.loads(out)['source'], str(entry))
        for command in ('render', 'publish'):
            out, _ = self.run_cli(command, relative, '--quiet')
            self.assertIn('start.docx', out)
        self.assertTrue((self.root / 'output/start.docx').is_file())
        self.assertTrue((self.root / 'output/intermediate/start.docx').is_file())

    def test_explicit_config_selects_workspace_for_the_given_template(self):
        custom = self.root / 'custom.toml'
        custom.write_text('[tool.typeast]\noutput-dir = "custom"\n', encoding='utf-8')
        out, _ = self.run_cli('inspect', '--config', custom, 'pipeline', self.source, '--json')
        plan = json.loads(out)
        self.assertEqual(plan['config'], str(custom))
        self.assertEqual(plan['output'], str(self.root / 'custom/report.docx'))

    def test_document_commands_require_source_even_with_an_old_entry_setting(self):
        self.config.write_text('[tool.typeast]\nentry = "report.md"\n', encoding='utf-8')
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        for args in (('parse',), ('inspect', 'pipeline'), ('render',), ('publish',)):
            for options in ((), ('--config', self.config)):
                with self.subTest(command=args, options=options):
                    out, err = self.run_cli(*args, *options, status=2)
                    self.assertEqual(out, '')
                    self.assertIn('source', err)
        self.assertFalse((self.root / 'output').exists())

    def test_init_tree_next_commands_and_json(self):
        args = ('init', 'Book Club', '--starter', 'combined', '--lang', 'zh', '-o', self.root)
        out, err = self.run_cli(*args, '--format', 'rich')
        self.assertEqual(err, '')
        for part in ('Workspace created', 'book-club', 'pyproject.toml', '[tool.typeast]', 'manuscript/', 'defaults.yml',
                     'src/', 'typeast_book_club_plugin/', 'renderer.py', 'AGENTS.md', 'tests/', 'test_plugin.py',
                     'typeast parse manuscript/main.md', 'typeast render manuscript/main.md',
                     'typeast publish manuscript/main.md'):
            self.assertIn(part, out)
        _, err = self.run_cli(*args, '--format', 'rich', status=1)
        self.assertIn('output_exists', err)
        out, _ = self.run_cli('init', 'demo', '-o', self.root, '--format', 'rich', '--json', out=Terminal)
        self.assertEqual(json.loads(out)['project_slug'], 'demo')

    def test_in_place_init_shows_only_selected_files_and_commands(self):
        self.addCleanup(os.chdir, Path.cwd())
        for starter in ('manuscript', 'plugin', 'combined'):
            with self.subTest(starter=starter):
                folder = self.root / starter
                folder.mkdir()
                os.chdir(folder)
                (folder / 'private.txt').touch()
                args = () if starter == 'manuscript' else ('--starter', starter)
                out, _ = self.run_cli('init', '.', *args, '--format', 'rich')
                for part in ('manuscript/', 'main.md', 'defaults.yml', 'typeast publish manuscript/main.md'):
                    self.assertEqual(part in out, starter != 'plugin')
                for part in ('src/', 'renderer.py', 'tests/', 'test_plugin.py', 'python -m unittest'):
                    self.assertEqual(part in out, starter != 'manuscript')
                for part in ('cd "', 'uv ', 'pip ', 'conda ', 'private.txt'):
                    self.assertNotIn(part, out)
        plain, _ = self.run_cli('init', 'my-plugin', '--starter', 'plugin', '--format', 'plain')
        self.assertIn('src/my_plugin/renderer.py', plain)
        self.assertNotIn('manuscript/', plain)

    def test_clean_reports_skipped_publications_on_stderr(self):
        folder = self.root / 'output'
        folder.mkdir()
        busy = folder / 'busy.docx'
        busy.touch()
        (folder / 'old.docx').touch()
        args = ('clean', '--config', self.config, '--format', 'rich')
        preview, _ = self.run_cli(*args, '--dry-run')
        self.assertIn('Would remove 2 items from', preview)
        self.assertIn('old.docx', preview)
        self.assertIn('busy.docx', preview)
        with publish_lock(busy, workspace=self.root) as held:
            self.assertTrue(held)
            out, err = self.run_cli(*args)
        self.assertIn('Removed 0 items from', out)
        self.assertNotIn('busy.docx', out)
        self.assertIn('Skipped cleanup of busy workspace outputs', err)
        self.assertIn('output', err)
        self.assertNotIn('RuntimeWarning', err)
        self.assertTrue(busy.exists())
        self.assertTrue((folder / 'old.docx').exists())
        self.config.write_text('[tool.typeast]\noutput-dir = "."\n', encoding='utf-8')
        out, err = self.run_cli(*args, status=1)
        self.assertEqual(out, '')
        self.assertIn('Clean failed', err)
        self.assertTrue(busy.exists())

    def test_redirected_rule_help_is_utf8_under_legacy_stdio(self):
        for mode, encoding in (('plain', 'cp1252'), ('auto', 'gbk'), ('rich', 'ascii')):
            with self.subTest(mode=mode):
                result = subprocess.run(
                    [sys.executable, '-m', 'typeast', 'inspect', 'renderer', 'running-title',
                     '--builtins', '--lang', 'zh-CN', '--format', mode],
                    cwd=self.root, capture_output=True, env=dict(os.environ, PYTHONIOENCODING=encoding),
                    timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('页眉标题', result.stdout.decode('utf-8'))
                self.assertNotIn(b'\x1b', result.stdout)

    def test_legacy_pipes_use_utf8_for_plain_text_progress_and_json(self):
        entry = self.source.rename(self.root / '原稿.md')

        def invoke(*args, encoding='cp1252', status=0, cwd=self.root):
            result = subprocess.run([sys.executable, '-m', 'typeast', *map(str, args)], cwd=cwd,
                                    env=dict(os.environ, PYTHONIOENCODING=encoding), timeout=45, capture_output=True)
            out, err = result.stdout.decode('utf-8'), result.stderr.decode('utf-8')
            self.assertEqual(result.returncode, status, (out, err))
            self.assertNotIn('Traceback', err)
            self.assertNotIn('\ufffd', out + err)
            return out, err

        sample = self.root / '项目' / 'sample'
        sample.mkdir(parents=True)
        out, _ = invoke('init', '.', '--no-input', '--format', 'plain', cwd=sample)
        self.assertIn(str(sample), out)
        self.assertTrue((sample / 'pyproject.toml').is_file())
        out, _ = invoke('parse', entry, '--format', 'plain')
        self.assertIn(str(entry), out)
        out, err = invoke('parse', '缺少.md', '--format', 'plain', status=1)
        self.assertEqual(out, '')
        self.assertIn('缺少.md', err)
        out, err = invoke('render', entry, '--progress', '未知', status=2)
        self.assertEqual(out, '')
        self.assertIn('未知', err)
        for command, encoding in [('render', 'cp1252'), ('publish', 'cp936')]:
            target = self.root / 'output' / f'手册-📋-{command}.docx'
            out, err = invoke(command, entry, '-o', target, '--quiet', encoding=encoding)
            self.assertEqual((out.strip(), err), ('DOCX: ' + str(target), ''))
            self.assertTrue(target.is_file())
            if command == 'publish':
                self.assertEqual(json.loads(target.with_suffix('.build.json').read_bytes())['status'], 'completed')
            extra = target.with_stem(target.stem + '-json')
            out, err = invoke(command, entry, '-o', extra, '--json', '--progress', 'plain', encoding=encoding)
            data = json.loads(out)
            self.assertTrue(data['ok'])
            self.assertIn('手册-📋', out)
            self.assertIn('原稿.md', err)
            self.assertEqual(data['outputs'][0], dict(name='DOCX', path=str(extra)))
        out, _ = invoke('clean', '--dry-run', '--format', 'plain')
        self.assertIn('手册-📋-render.docx', out)
        self.assertTrue(target.exists())

    def test_numbered_fallback_and_progress_redirected_to_files_use_utf8(self):
        entry = self.source.rename(self.root / '原稿.md')
        target = self.root / '手册-📋.docx'
        target.write_bytes(b'previous')
        stdout, stderr = self.root / 'stdout.txt', self.root / 'stderr.txt'
        with publish_lock(target, workspace=self.root) as acquired, stdout.open('wb') as out, stderr.open('wb') as err:
            self.assertTrue(acquired)
            result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(entry), '-o', str(target),
                                     '--progress', 'plain'], stdout=out, stderr=err, cwd=self.root,
                                    env=dict(os.environ, PYTHONIOENCODING='cp1252'), timeout=45)
        log = stderr.read_text(encoding='utf-8')
        self.assertEqual(result.returncode, 0, log)
        chosen = target.with_stem(target.stem + '-1')
        self.assertEqual(stdout.read_text(encoding='utf-8').strip(), 'DOCX: ' + str(chosen))
        self.assertIn(chosen.name, log)
        self.assertIn(entry.name, log)
        self.assertTrue(chosen.with_suffix('.build.json').is_file())
        self.assertEqual(target.read_bytes(), b'previous')

    def test_json_stays_utf8_on_a_legacy_interactive_stream(self):
        class LegacyTerminal(TextIOWrapper):
            def isatty(self):
                return True

        entry = self.source.rename(self.root / '手册-📋.md')
        for codec in ('cp1252', 'gbk'):
            with self.subTest(codec=codec), LegacyTerminal(BytesIO(), encoding=codec) as out:
                with redirect_stdout(out), redirect_stderr(Terminal()):
                    main(['parse', str(entry), '--json'])
                self.assertEqual(json.loads(out.buffer.getvalue().decode('utf-8'))['source'], str(entry))
                self.assertEqual(out.encoding, codec)

    def test_main_borrows_binary_streams_without_reconfiguring_or_closing_them(self):
        entry = self.source.rename(self.root / '原稿.md')
        with TextIOWrapper(BytesIO(), encoding='ascii') as out, TextIOWrapper(BytesIO(), encoding='gbk') as err:
            with redirect_stdout(out), redirect_stderr(err):
                main(['parse', str(entry)])
                self.assertIs(sys.stdout, out)
                self.assertIs(sys.stderr, err)
                with self.assertRaises(SystemExit):
                    main(['parse', str(self.root / '缺少-📋.md')])
            self.assertEqual((out.encoding, err.encoding), ('ascii', 'gbk'))
            self.assertIn(entry.name, out.buffer.getvalue().decode('utf-8'))
            self.assertIn('缺少-📋.md', err.buffer.getvalue().decode('utf-8'))

    def test_redirected_rich_help_is_utf8_under_legacy_stdio(self):
        env = dict(os.environ, PYTHONIOENCODING='ascii')
        env.pop('NO_COLOR', None)
        result = subprocess.run([sys.executable, '-m', 'typeast', 'inspect', 'hooks', 'svg-rasterize',
                                 '--builtins', '--lang', 'zh-CN', '--format', 'rich'],
                                cwd=self.root, capture_output=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('将 SVG 插图嵌入 DOCX', result.stdout.decode('utf-8'))
        self.assertNotIn(b'\x1b', result.stdout)

    def test_plugin_pipeline_rule_and_layout(self):
        self.source.write_text('---\nclasses: [book, page-layout]\n'
                               'header: {text: Running title}\n---\nBody', encoding='utf-8')
        @renderer.transform('.book')
        def book(ctx):
            self.fail('Preview must not transform the document')

        with self.plugin(book):
            output, _ = self.run_cli('inspect', 'pipeline', self.source, '--format', 'rich')
        self.assertIn('transform  book  .book', output)
        self.assertIn('page-layout', output)
        self.assertIn('writes=', output)

    def test_format_does_not_silence_interactive_init(self):
        with patch('cookiecutter.prompt.read_user_variable', return_value='my-report'), \
                patch('cookiecutter.prompt.read_user_choice', side_effect=['en', 'plugin']):
            out, _ = self.run_cli('init', '-o', self.root, '--format', 'rich')
        self.assertIn('my_report/', out)
        self.assertIn('python -m unittest', out)
        self.assertNotIn('typeast publish', out)

    def test_invalid_format_rejected_before_side_effects(self):
        out, err = self.run_cli('init', 'demo', '-o', self.root, '--format', 'bad', status=2)
        self.assertFalse((self.root / 'demo').exists())
        self.assertEqual(out, '')
        self.assertIn('--format', err)
