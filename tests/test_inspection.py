"""Machine-readable CLI contracts against an isolated workspace."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import is_zipfile

from typeast.builtins import assemble
from typeast import (
    layout, StyleSet, StyleSpec, Template, post_parse, post_publish, post_render, pre_parse, pre_publish,
    parser, pre_render, renderer, template_alias,
)
from typeast.workspace.inspection import format_inspection, inspect_extensions
from typeast.workspace.cli import main
from typeast.workspace import configure_pandoc


class InspectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / 'pyproject.toml'
        self.source = self.root / 'entry.md'
        # Use an inline plugin declaration so tests can append workspace keys.
        self.config.write_text(
            '[tool.typeast]\n'
            'plugins = [{ factory = "sample::plugin", options = { key = "private" } }]\n',
            encoding='utf-8',
        )
        self.source.write_text('[Child](child.md){.compose}\n', encoding='utf-8')
        self.child = self.root / 'child.md'
        self.child.write_text('Example', encoding='utf-8')

    def query(self, *args, ok=True):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            argv = [*map(str, args), '--json']
            if ok:
                main(argv)
            else:
                with self.assertRaises(SystemExit) as exit_error:
                    main(argv)
                self.assertEqual(exit_error.exception.code, 1)
        self.assertNotIn('Traceback', stderr.getvalue())
        result = json.loads(stdout.getvalue())
        self.assertEqual(result['schema_version'], 1)
        self.assertEqual(result['ok'], ok)
        if ok:
            self.assertEqual(result['diagnostics'], [])
            return result
        diagnostic, = result['diagnostics']
        self.assertTrue(diagnostic['message'])
        self.assertTrue(diagnostic['hint'])
        return diagnostic

    def test_json_emits_utf8_for_success_and_diagnostics_under_ascii_stdio(self):
        env = dict(os.environ, PYTHONIOENCODING='ascii')
        self.config.write_text('[tool.typeast]\n', encoding='utf-8')
        source = self.root / '章节.md'
        source.write_text('Example', encoding='utf-8')
        for module, args, literal, status in [
            ('typeast', ['inspect', 'parsers', 'composable-markdown', '--builtins', '--lang', 'zh-CN'], '解析器', 0),
            ('typeast', ['inspect', 'renderers', 'markdown', '--builtins', '--lang', 'zh-CN'], '正文', 0),
            ('typeast', ['check', str(source)], '章节', 0),
            ('typeast', ['inspect', 'hooks', '未知步骤', '--builtins'], '未知步骤', 1),
            ('typeast', ['check', str(source), '--profile', '未定义'], '未定义', 1),
        ]:
            with self.subTest(module=module, args=args):
                result = subprocess.run([sys.executable, '-m', module, *args, '--json'],
                                        cwd=self.root, env=env, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, status, result.stderr)
                text = result.stdout.decode('utf-8')
                self.assertIn(literal, text)
                self.assertEqual(json.loads(text)['ok'], status == 0)

    def test_documentation_language_is_per_query_and_defaults_to_english(self):
        for args, topic, title in [
            (['parsers', 'composable-markdown'], 'composable-markdown.md', '# Composable Markdown parser'),
            (['parsers', 'composable-markdown', '--lang', 'zh-CN'], 'composable-markdown.zh-CN.md', '# Composable Markdown 解析器'),
            (['--lang', 'zh', 'parsers', 'composable-markdown'], 'composable-markdown.zh-CN.md', '# Composable Markdown 解析器'),
            (['renderers', 'markdown'], 'markdown.md', '# Markdown renderer'),
            (['--lang', 'zh-CN', 'renderers', 'markdown'], 'markdown.zh-CN.md', '# Markdown 渲染器'),
            (['renderers', 'markdown', '--lang', 'zh'], 'markdown.zh-CN.md', '# Markdown 渲染器'),
            (['renderers', 'markdown', '--lang', 'en'], 'markdown.md', '# Markdown renderer'),
        ]:
            with self.subTest(args=args):
                detail = self.query('inspect', '--builtins', *args)['detail']
                self.assertEqual(detail['docs'], 'typeast::docs/' + topic)
                self.assertTrue(detail['documentation'].startswith(title + '\n'))
        with self.assertRaisesRegex(ValueError, 'language'):
            inspect_extensions('renderers', name='markdown', builtins=True, lang='unknown')

    def test_all_builtin_help_topics_have_chinese_translations(self):
        for kind in ('parsers', 'renderers', 'hooks', 'layouts'):
            for item in inspect_extensions(kind, builtins=True)[kind]:
                with self.subTest(kind=kind, name=item['name']):
                    detail = inspect_extensions(kind, name=item['name'], builtins=True, lang='zh-CN')['detail']
                    self.assertEqual(detail['docs'], item['docs'][:-3] + '.zh-CN.md')
                    self.assertIn('[English](', detail['documentation'])

    def test_untranslated_extension_uses_its_declared_resource(self):
        guide = self.root / 'docs' / 'markdown.md'
        guide.parent.mkdir()
        guide.write_text('# Custom help', encoding='utf-8')
        with patch('typeast.workspace.inspection.resources.files', return_value=self.root):
            detail = self.query('inspect', 'renderers', 'markdown', '--builtins', '--lang', 'zh-CN')['detail']
        self.assertEqual(detail['docs'], 'typeast::docs/markdown.md')
        self.assertEqual(detail['documentation'], '# Custom help')

    def test_builtin_catalog_and_installed_cli(self):
        result = self.query('inspect', 'renderers', '--builtins')
        self.assertIsNone(result['config'])
        self.assertEqual([r['name'] for r in result['renderers']], ['markdown'])
        self.assertEqual(result['aliases'], [])
        args = [sys.executable, '-I', '-m', 'typeast', 'inspect', 'renderers', '--json']
        self.assertEqual(json.loads(subprocess.check_output(args, cwd=self.root.parent)), result)
        hooks = self.query('inspect', 'hooks', '--builtins')['hooks']
        update = next(h for h in hooks if h['name'] == 'word-update')
        self.assertEqual(update['stage'], 'pre-publish')
        self.assertTrue(update['requires_word'])

    def test_overview_details_and_lookup_errors(self):
        result = self.query('inspect', '--builtins')
        self.assertEqual(result['command'], 'inspect')
        markdown, = result['renderers']
        self.assertEqual(set(markdown), {'name', 'summary'})
        self.assertTrue(markdown['summary'])
        self.assertTrue(all(item['summary'] for item in result['hooks']))
        self.assertEqual(result['aliases'], [])
        self.assertEqual([p['name'] for p in result['parsers']], ['composable-markdown'])
        error = self.query('inspect', '--builtins', 'parsers', 'markdown', ok=False)
        self.assertEqual(error['code'], 'unknown_parser')
        detail = self.query('inspect', '--builtins', 'parsers', 'composable-markdown')['detail']
        self.assertEqual(detail['docs'], 'typeast::docs/composable-markdown.md')
        self.assertIn('{.compose}', detail['documentation'])
        renderer = self.query('inspect', '--builtins', 'renderers', 'markdown')['detail']
        self.assertEqual(renderer['docs'], 'typeast::docs/markdown.md')
        self.assertIn('ctx.section.export', renderer['documentation'])
        self.assertIn('(composable-markdown.md)', renderer['documentation'])
        self.assertIn('(markdown.md)', detail['documentation'])
        hook = self.query('inspect', 'hooks', 'word-update', '--builtins')['detail']
        self.assertEqual(hook['stage'], 'pre-publish')
        self.assertTrue(hook['requires_word'])
        for group, code in [('renderers', 'unknown_renderer'), ('hooks', 'unknown_hook')]:
            error = self.query('inspect', group, 'missing', '--builtins', ok=False)
            self.assertEqual(error['code'], code)
            self.assertIsNone(error['path'])
            self.assertIn(group, error['hint'])

    def test_local_package_help_and_source_work_without_installation(self):
        self.config.write_text('[[tool.typeast.plugins]]\nfactory = "notes.plugin::Plugin"\npath = "src"\n',
                               encoding='utf-8')
        package = self.root / 'src/notes'
        package.mkdir(parents=True)
        (package / '__init__.py').touch()
        (package / 'plugin.py').write_text(
            'from typeast import renderer\n'
            '@renderer("note", docs="notes::guide.md")\n'
            'def note(ctx): return ctx.blocks\n'
            'class Plugin:\n'
            '    def __init__(self, root, options): pass\n'
            '    def install(self, engine): engine.register(note)\n', encoding='utf-8')
        (package / 'guide.md').write_text('# Note', encoding='utf-8')
        (package / 'guide.zh-CN.md').write_text('# 提示', encoding='utf-8')
        for lang, title in [('en', '# Note'), ('zh-CN', '# 提示')]:
            detail = inspect_extensions('renderers', name='note', config=self.config, lang=lang)['detail']
            self.assertEqual(detail['source'], 'notes.plugin.note')
            self.assertEqual(detail['documentation'], title)

    def test_shared_package_docs_and_bound_methods_are_loaded_on_demand(self):
        reference = 'typeast::docs/markdown.md'

        class Plugin:
            def install(self, engine):
                engine.register(self.aside, self.prepare,
                                template_alias('tip', renderer='aside', summary='A short tip.', docs=reference))

            @renderer('aside', summary='Render an aside.', docs=reference)
            def aside(self, ctx):
                raise AssertionError('inspection must not render')

            @pre_parse('prepare', summary='Prepare input.', docs=reference)
            def prepare(self, ctx):
                raise AssertionError('inspection must not execute hooks')

        config = ['--config', str(self.config)]
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: Plugin()):
            with patch('typeast.workspace.inspection.resources.files', side_effect=AssertionError('eager read')):
                self.query('inspect', *config)
                for group in ('renderers', 'hooks'):
                    catalog = self.query('inspect', group, *config)
                    self.assertNotIn('documentation', json.dumps(catalog))
                with redirect_stdout(StringIO()) as stdout:
                    main(['inspect', 'renderers', *config])
                self.assertIn('Render an aside.', stdout.getvalue())
                self.assertNotIn('# Introduction', stdout.getvalue())
            for group, name in [('renderers', 'aside'), ('renderers', 'tip'), ('hooks', 'prepare')]:
                item = self.query('inspect', group, name, *config)['detail']
                self.assertEqual(item['docs'], reference)
                self.assertIn('# Introduction', item['documentation'])
                self.assertFalse({'parameters', 'parameter_details', 'description', 'examples'} & item.keys())
                if name == 'aside':
                    self.assertEqual(item['signature'], '(ctx)')
                if name == 'prepare':
                    self.assertEqual(item['summary'], 'Prepare input.')
            with redirect_stdout(StringIO()) as stdout:
                main(['inspect', 'renderers', 'aside', *config])
            self.assertIn(reference, stdout.getvalue())
            self.assertIn('# Introduction', stdout.getvalue())

    def test_missing_docs_fail_only_for_selected_item(self):
        @renderer('local', docs='typeast::docs/absent.md')
        def local(ctx):
            """Available without the guide."""
            return ctx.blocks

        @post_publish('other', docs='no_such_typeast_package::guide.md')
        def other(ctx):
            pass

        plugin = SimpleNamespace(install=lambda engine: engine.register(local, other))
        self.source.write_text('---\nrenderer: local\n---\nExample', encoding='utf-8')
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            self.query('check', self.source)
            self.query('inspect', 'renderers', 'markdown', '--config', self.config)
            for group, name in [('renderers', 'local'), ('hooks', 'other')]:
                catalog = self.query('inspect', group, '--config', self.config)
                record = next(r for r in catalog[group] if r['name'] == name)
                diagnostic = self.query('inspect', group, name, '--config', self.config, ok=False)
                self.assertEqual(diagnostic['code'], 'documentation_error')
                self.assertEqual(diagnostic['field'], 'docs')
                self.assertEqual(diagnostic['path'], record['docs'])

    def test_installed_builtins_have_readable_docs(self):
        config = self.root / 'builtins.toml'
        config.write_text('[tool.typeast]\n', encoding='utf-8')
        for kind in ('inputs', 'parsers', 'renderers', 'layouts', 'hooks'):
            result = inspect_extensions(kind, config=config)
            self.assertEqual(result['config'], str(config))
            for record in result[kind] + result.get('aliases', []):
                with self.subTest(name=record['name']):
                    item = inspect_extensions(kind, name=record['name'], config=config)['detail']
                    self.assertTrue(item['summary'])
                    self.assertEqual(item['docs'], record['docs'])
                    self.assertTrue(item['documentation'].startswith('# '))
                    self.assertNotIn('documentation', record)
        output = subprocess.check_output([sys.executable, '-I', '-m', 'typeast', 'inspect', 'renderers',
                                          'markdown', '--config', str(config), '--json'], cwd=self.root)
        result = json.loads(output)
        self.assertEqual(result['config'], str(config))
        self.assertIn('renderer: markdown', result['detail']['documentation'])

    def style_config(self):
        body = StyleSet('sample.body', (StyleSpec('Sample Body', options={'size-pt': 12}),))
        shared = StyleSet('sample.shared', (StyleSpec('Sample Shared'),))

        @renderer('sample-body', styles=(body, shared))
        def render_body(ctx):
            return ctx.blocks

        @renderer('sample-note', styles=(body,))
        def render_note(ctx):
            return ctx.blocks

        @layout('sample-layout', styles=(body,))
        def apply_layout(ctx):
            pass

        def install(engine):
            engine.register(shared, render_body, render_note, apply_layout, template_alias('note', renderer='sample-note'))

        plugin = SimpleNamespace(install=install)
        loader = patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin)
        loader.start()
        self.addCleanup(loader.stop)
        return ['--config', str(self.config)]

    def catalog(self, *args):
        with redirect_stdout(StringIO()) as output:
            main(['inspect', *map(str, args)])
        return output.getvalue().splitlines()

    def test_overview_reuses_category_tables_without_changing_compact_json(self):
        config = self.style_config()
        renderers = self.catalog('renderers', *config)
        hooks = self.catalog('hooks', *config)
        styles = self.catalog('styles', *config)
        self.assertEqual(renderers[0].split(), ['RENDERER', 'SUMMARY'])
        self.assertEqual(hooks[0].split(), ['STAGE', 'HOOK', 'SUMMARY'])
        self.assertTrue(any(row.startswith('note -> sample-note  ') for row in renderers))
        self.assertFalse(any(row.split()[:2] == ['pre-parse', 'expand'] for row in hooks))
        parsers = self.catalog('parsers', *config)
        self.assertEqual(parsers[0].split(), ['PARSER', 'SUMMARY'])
        self.assertEqual([row.split()[0] for row in parsers[1:]], ['composable-markdown'])
        overview = self.catalog(*config)
        self.assertEqual(overview[:-2], [*self.catalog('inputs', *config), '', *parsers, '', *renderers, '', *self.catalog('layouts', *config), '', *hooks, '', *styles])
        self.assertTrue(overview[-1].startswith('Details  '))
        combined = self.query('inspect', *config)
        self.assertTrue(all(set(item) == {'name', 'summary'} for item in combined['styles']))
        with redirect_stdout(StringIO()) as output:
            format_inspection(None, combined)
        self.assertIn('sample.body', output.getvalue())

    def test_style_counts_are_right_aligned_and_renderer_names_are_complete(self):
        config = self.style_config()
        header, *rows = self.catalog('styles', *config)
        self.assertEqual(header.split(), ['STYLE', 'SET', 'STYLES', 'RENDERERS', 'LAYOUTS'])
        end = header.index('STYLES') + len('STYLES')
        users = header.index('RENDERERS')
        groups = self.query('inspect', 'styles', *config)['styles']
        self.assertEqual(len(rows), len(groups))
        for row, item in zip(rows, groups):
            count = str(len(item['keys']))
            self.assertEqual(row[:end], item['name'].ljust(end - len(count)) + count)
            boundary = header.index('LAYOUTS')
            self.assertEqual(row[users:boundary].strip(), 'global' if item['global_scope'] else ', '.join(item['renderers']))
            self.assertEqual(row[boundary:], ', '.join(item.get('layouts', ())) or '-')
        self.assertEqual(self.catalog('styles', '--builtins'), ['STYLE SET  STYLES  RENDERERS'])
        self.assertNotIn('STYLE SET', '\n'.join(self.catalog('--builtins')))

    def test_wide_extension_names_align_with_ascii_headers(self):
        @renderer('中文', summary='Example.')
        def example(ctx):
            return ctx.blocks

        plugin = SimpleNamespace(install=lambda engine: engine.register(example))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            header, *rows = self.catalog('renderers', '--config', self.config)
        row = next(line for line in rows if line.startswith('中文'))
        self.assertEqual(row.index('Example.') + 2, header.index('SUMMARY'))

    def test_named_styles_and_renderer_dependencies(self):
        config = self.style_config()
        self.assertEqual(self.query('inspect', 'styles', '--builtins')['styles'], [])
        result = self.query('inspect', 'styles', *config)
        self.assertIn('sample.body', {item['name'] for item in result['styles']})
        body = self.query('inspect', 'renderers', 'sample-body', *config)['detail']
        self.assertEqual(body['styles'], ['sample.body', 'sample.shared'])
        detail = self.query('inspect', 'styles', 'sample.body', *config)['detail']
        self.assertFalse(detail['global_scope'])
        self.assertTrue({'sample-body', 'sample-note'} <= set(detail['renderers']))
        self.assertEqual(detail['styles']['Sample Body']['options']['size-pt'], 12)
        self.assertTrue(self.query('inspect', 'styles', 'sample.shared', *config)['detail']['global_scope'])
        diagnostic = self.query('inspect', 'styles', 'absent', *config, ok=False)
        self.assertEqual(diagnostic['code'], 'unknown_style_set')
        with redirect_stdout(StringIO()) as out:
            main(['inspect', 'styles', 'sample.body', *config])
        self.assertIn('Sample Body', out.getvalue())

    def test_manual_style_dependencies_survive_global_registration_and_failed_batches(self):
        declared = StyleSet('declared', (StyleSpec('Declared'),))
        early = StyleSet('early', (StyleSpec('Early'),))
        late = StyleSet('late', (StyleSpec('Late'),))

        @renderer('note', styles=(declared,))
        def note(ctx):
            return ctx.blocks

        def install(engine):
            engine.register(early, note, template_alias('tip', renderer='note'), scoped_styles={'note': (early,)})
            engine.register_styles(late, declared, renderers={'note'})
            engine.register(late)
            with self.assertRaisesRegex(ValueError, 'Duplicate style key'):
                engine.register_styles(StyleSet('failed', (StyleSpec('Temporary'),)), StyleSpec('Late'),
                                       renderers={'note'})

        config = ['--config', self.config]
        plugin = SimpleNamespace(install=install)
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            expected = ['declared', 'early', 'late']
            catalog = self.query('inspect', 'renderers', *config)['renderers']
            self.assertEqual({r['name']: r['styles'] for r in catalog}, {'markdown': [], 'note': expected})
            self.assertEqual(self.query('inspect', 'renderers', 'note', *config)['detail']['styles'], expected)
            alias = self.query('inspect', 'renderers', 'tip', *config)['detail']
            self.assertEqual(alias['target_renderer']['styles'], expected)
            groups = self.query('inspect', 'styles', *config)['styles']
            self.assertEqual({g['name']: g['renderers'] for g in groups}, {name: ['note'] for name in expected})
            self.assertEqual({g['name'] for g in groups if g['global_scope']}, {'early', 'late'})

    def test_summary_uses_only_first_line_of_callback_documentation(self):
        @renderer('note')
        def note(ctx):
            """Short note.

            Long description.
            """
            return ctx.blocks

        @post_parse('analyze')
        def analyze(ctx):
            """Analyze parts.

            More details.
            """

        plugin = SimpleNamespace(install=lambda engine: engine.register(note, analyze))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            result = self.query('inspect', '--config', self.config)
            for group, name, summary in [('renderers', 'note', 'Short note.'), ('hooks', 'analyze', 'Analyze parts.')]:
                item = next(entry for entry in result[group] if entry['name'] == name)
                self.assertEqual(item['summary'], summary)
                detail = self.query('inspect', group, name, '--config', self.config)['detail']
                self.assertTrue(detail['documentation'].startswith(summary + '\n\n'))

    def test_all_decorators_share_resource_validation(self):
        for decorator in (renderer, pre_parse, post_parse, pre_render, post_render, pre_publish, post_publish):
            for reference in ('pkg:docs/legacy.md', 'pkg::docs::bad.md', 'pkg::/tmp/doc.md', 'pkg::../doc.md', 'pkg::docs/../doc.md', 'pkg::docs//doc.md',
                              'pkg::C:/doc.md', 'pkg::docs\\doc.md', 'guide.md', 'pkg::module.py', 42):
                with self.subTest(decorator=decorator, reference=reference), self.assertRaisesRegex(ValueError, 'bad'):
                    decorator('bad', docs=reference)(lambda value: value)
            with self.assertRaisesRegex(ValueError, 'summary'):
                decorator('bad', summary='line\nbreak')(lambda value: value)
        with self.assertRaisesRegex(ValueError, 'docs'):
            template_alias('alias', renderer='markdown', docs='pkg::../outside.md')

    def test_plugin_discovery_and_effective_plan_stop_after_parse(self):
        calls = []

        @renderer('note')
        class Note:
            def render(self, ctx):
                """Render one note."""
                raise AssertionError('unexpected render')

        @parser('generate')
        def generate(ctx):
            calls.append('generate')
            return assemble(ctx, [Template(Path('generated.md'), {}, 'private', 'note')])

        @post_parse('observe')
        def observe(ctx):
            calls.append('observe')

        @pre_render('later')
        def later(ctx):
            self.fail('unexpected pre-render')

        def install(engine):
            print('plugin startup')
            engine.register(Note, template_alias('book', parser='generate'),
                            generate, observe, later)

        (self.root / 'defaults.yml').write_text('build: {pre-publish: [git-review, word-update]}\n', encoding='utf-8')
        with self.config.open('a', encoding='utf-8') as stream:
            stream.write('defaults = "defaults.yml"\n')
        self.source.write_text('---\nauthor: private\nprofiles:\n  draft:\n    renderer: book\n'
                               '    build:\n      post-parse: [observe]\n'
                               '      pre-render: [later]\n      pre-publish-append: [word-update, close-output]\n'
                               '      post-publish: [open-output]\n      output-subdir: drafts\n---\nprivate',
                               encoding='utf-8')
        args = ('inspect', 'pipeline', self.source, '--profile', 'draft')
        with patch('typeast.workspace.pipeline.load_callable',
                   return_value=lambda root, options: SimpleNamespace(install=install)):
            catalog = self.query('inspect', 'renderers', '--config', self.config)
            note = next(r for r in catalog['renderers'] if r['name'] == 'note')
            self.assertIsNone(note['docs'])
            self.assertEqual(note['summary'], 'Render one note.')
            self.assertEqual(note['signature'], '(ctx)')
            self.assertEqual(next(a['source'] for a in catalog['aliases'] if a['name'] == 'book'), 'sample::plugin')
            self.assertEqual(calls, [])
            result = self.query(*args)
            self.assertEqual(calls, ['generate', 'observe'])
            self.assertNotIn('private', json.dumps(result))
            self.assertEqual(result['requested_renderer'], 'book')
            self.assertEqual(result['renderer'], 'markdown')
            self.assertEqual(result['queues']['pre-parse'], [])
            self.assertEqual(result['parser'], 'generate')
            self.assertEqual(result['queues']['pre-publish'], ['git-review', 'word-update', 'close-output'])
            self.assertEqual(result['queues']['post-publish'], ['open-output'])
            self.assertEqual(result['ast_schedule']['post-parse'],
                             [{'name': 'observe', 'paths': [str(self.root / 'generated.md')]}])
            self.assertEqual(result['parts'][0]['renderer'], 'note')
            self.assertEqual(result['templates'][1]['path'], str(self.root / 'generated.md'))
            self.assertTrue(result['requires_word'])
            self.assertEqual(result['output'], str(self.root / 'output/drafts/entry.docx'))
            custom = self.root / 'custom.docx'
            plan = self.query(*args, '--skip-hook', 'git-review', '-o', custom)
            self.assertEqual(plan['output'], str(custom))
            self.assertEqual(plan['queues']['pre-publish'], ['word-update', 'close-output'])
            self.assertFalse(custom.exists())
            self.assertFalse((self.root / 'output').exists())

    def test_check_has_actionable_nested_diagnostics(self):
        self.config.write_text('[tool.typeast]\n', encoding='utf-8')
        self.query('check', self.source)
        for text, code, field in [('renderer: missing', 'unknown_renderer', 'renderer'),
                                  ('build: {pre-render: [missing]}', 'unknown_hook', 'build.pre-render'),
                                  ('build: {post-parse: [word-update]}', 'wrong_hook_stage', 'build.post-parse'),
                                  ('build: {pre-parse: typo}', 'invalid_queue', 'build.pre-parse')]:
            with self.subTest(text=text):
                self.child.write_text('---\n' + text + '\n---\nExample', encoding='utf-8')
                for command in [('check',), ('inspect', 'pipeline')]:
                    # A child build becomes effective only when it is the entry.
                    if text.startswith('build:'):
                        self.query(*command, self.source)
                    target = self.child if text.startswith('build:') else self.source
                    error = self.query(*command, target, ok=False)
                    self.assertEqual((error['code'], error['field'], error['path']), (code, field, str(self.child)))
        error = self.query('check', self.source, '--profile', 'unknown', ok=False)
        self.assertEqual(error['code'], 'unknown_profile')

    def test_nearest_workspace_skips_unrelated_projects_and_respects_explicit_config(self):
        self.config.write_text('[tool.typeast]\noutput-dir = "shared"\n', encoding='utf-8')
        sub = self.root / 'sub'
        sub.mkdir()
        project = sub / 'pyproject.toml'
        source = sub / 'note.md'
        source.write_text('Text', encoding='utf-8')
        project.write_text('[project]\nname = "library"\n[tool.other]\n', encoding='utf-8')
        plan = self.query('inspect', 'pipeline', source)
        self.assertEqual(plan['config'], str(self.config))
        self.assertEqual(plan['output'], str(self.root / 'shared/sub/note.docx'))
        error = self.query('inspect', '--config', project, ok=False)
        self.assertEqual((error['code'], error['field']), ('invalid_workspace', 'tool.typeast'))

        project.write_text('[tool.typeast]\n', encoding='utf-8')
        self.assertEqual(self.query('inspect', 'pipeline', source)['config'], str(project))
        explicit = self.query('inspect', 'pipeline', source, '--config', self.config)
        self.assertEqual(explicit['output'], plan['output'])
        for content, code in [('[tool.typeast', 'invalid_toml'), ('[tool]\ntypeast = 1', 'invalid_workspace')]:
            project.write_text(content, encoding='utf-8')
            error = self.query('check', source, ok=False)
            self.assertEqual((error['code'], error['path']), (code, str(project)))

    def test_no_live_yaml_workspace_or_implicit_plugin_loading(self):
        legacy = self.root / 'workspace.yml'
        legacy.write_text('plugins: [{factory: sample::plugin}]\n', encoding='utf-8')
        self.config.write_text('[project]\nname = "library"\n', encoding='utf-8')
        with patch('typeast.workspace.pipeline.load_callable') as loader:
            self.assertEqual(self.query('check', self.source, ok=False)['code'], 'workspace_not_found')
            self.config.unlink()
            self.assertEqual(self.query('check', self.source, ok=False)['code'], 'workspace_not_found')
            self.assertEqual(self.query('check', self.source, '--config', legacy, ok=False)['code'],
                             'invalid_workspace')
            self.assertEqual(self.query('inspect', '--config', legacy, ok=False)['code'], 'invalid_workspace')
            self.assertEqual(self.query('inspect', '--config', self.config, ok=False)['code'], 'workspace_not_found')
            self.config.write_text('[tool.typeast]\n', encoding='utf-8')
            self.assertEqual(self.query('inspect', 'pipeline', self.source)['plugins'], [])
            loader.assert_not_called()

    def test_bad_config_reports_workspace_field(self):
        for text, code, field in [
            ('plugins = [', 'invalid_toml', None),
            ('source-root = []', 'invalid_workspace', 'source-root'),
            ('plugins = false', 'invalid_workspace', 'plugins'),
            ('plugins = [{factroy = "sample::plugin"}]', 'invalid_workspace', 'plugins[0].factory'),
            ('plugins = [{factory = "sample::plugin", options = 1}]', 'invalid_workspace', 'plugins[0].options'),
            ('plugins = [{factory = "sample::plugin", path = 1}]', 'invalid_workspace', 'plugins[0].path'),
            ('plugins = [{factory = "sample::plugin", path = ""}]', 'invalid_workspace', 'plugins[0].path'),
            ('plugins = [{factory = "sample::plugin", path = "../lib"}]', 'invalid_workspace', 'plugins[0].path'),
            ('plugins = [{factory = "sample::plugin", path = "C:/src"}]', 'invalid_workspace', 'plugins[0].path'),
            ('plugins = [{factory = "sample::plugin", path = "/src"}]', 'invalid_workspace', 'plugins[0].path'),
            ('plugins = [{factory = "sample::plugin", path = "missing"}]', 'plugin_load_error', 'plugins[0].path'),
            ('plugins = [{factory = "json::loads", path = "."}]', 'plugin_load_error', 'plugins[0].factory'),
            ('plugins = [{factory = "json::missing"}]', 'plugin_load_error', 'plugins[0].factory'),
        ]:
            with self.subTest(text=text):
                self.config.write_text('[tool.typeast]\n' + text, encoding='utf-8')
                error = self.query('check', self.source, ok=False)
                self.assertEqual((error['code'], error['field'], error['path']), (code, field, str(self.config)))

    def test_engine_api_finds_bundled_pandoc_without_path_changes(self):
        before = os.environ.get('PATH')
        configure_pandoc()
        configure_pandoc()
        self.assertEqual(os.environ.get('PATH'), before)
        env = dict(os.environ, PATH=str(Path(os.environ.get('SystemRoot', '/')) / 'System32'))
        env.pop('PYPANDOC_PANDOC', None)
        script = """
from pathlib import Path
import sys
from typeast import RenderEngine, render_docx

source = Path('entry.md')
engine = RenderEngine()
assert engine.parse(source)['blocks']
assert not hasattr(engine, 'expand')
assert not hasattr(sys.modules['typeast'], 'expanded_markdown')
Path('result.docx').write_bytes(render_docx(source, engine=engine))
assert 'typeast.workspace' not in sys.modules
"""
        result = subprocess.run([sys.executable, '-I', '-c', script], env=env, capture_output=True,
                                cwd=self.root, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(is_zipfile(self.root / 'result.docx'))
