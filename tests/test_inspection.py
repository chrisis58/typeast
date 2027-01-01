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

from typeast import DiagnosticError, StyleSet, StyleSpec, Template, hook, parser, renderer, toolkit
from typeast.builtins import assemble
from typeast.workspace import configure_pandoc, inspect_extensions
from typeast.workspace.cli import main
from typeast.workspace.inspection import format_inspection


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
        self.assertEqual(result['schema_version'], 3)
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
            ('typeast', ['inspect', 'renderer', 'running-title', '--builtins', '--lang', 'zh-CN'], '页眉标题', 0),
            ('typeast', ['parse', str(source)], '章节', 0),
            ('typeast', ['inspect', 'hooks', '未知步骤', '--builtins'], '未知步骤', 1),
            ('typeast', ['parse', str(source), '--profile', '未定义'], '未定义', 1),
            ('typeast', ['init', '.', '--starter', '无效模板'], '无效模板', 2),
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
            (['renderer', 'running-title'], 'running-title.md', '# Running title'),
            (['--lang', 'zh-CN', 'renderer', 'running-title'], 'running-title.zh-CN.md', '# 页眉标题'),
            (['renderer', 'running-title', '--lang', 'zh'], 'running-title.zh-CN.md', '# 页眉标题'),
            (['renderer', 'running-title', '--lang', 'en'], 'running-title.md', '# Running title'),
        ]:
            with self.subTest(args=args):
                detail = self.query('inspect', '--builtins', *args)['detail']
                self.assertEqual(detail['docs'], 'typeast::docs/' + topic)
                self.assertTrue(detail['documentation'].startswith(title + '\n'))
        with self.assertRaisesRegex(ValueError, 'language'):
            inspect_extensions('renderer', name='markdown', builtins=True, lang='unknown')

    def test_offline_help_uses_the_public_import_paths(self):
        for lang in ('en', 'zh-CN'):
            for kind, name, imports in (
                ('parsers', 'composable-markdown', ('from typeast import nodes', 'from typeast import pandoc',
                                                     'from typeast.builtins import composable_markdown',
                                                     'from typeast import toolkit', 'toolkit.plain(',
                                                     'toolkit.to_meta(', 'toolkit.from_meta(',
                                                     'typeast parse manuscript/main.md', 'typeast.workspace.parse(source)',
                                                     '-o output/main.ast.json --json', 'pandoc -f json -t plain',
                                                     'from typeast.workspace import parse', 'read_source(source, tree)',
                                                     'from typeast.workspace import ParsedDocument, parse, render_bytes',
                                                     'doc.to_json()', '["pandoc"]', 'ParsedDocument.from_json(',
                                                     'render_bytes(restored)', 'typeast.plan', 'frozen_entry_config',
                                                     'typeast.resources', 'typeast.absolute_resources', '`file:`',
                                                     'ctx.resources.add(', 'typeast.dependencies', 'invalid_resource',
                                                     'SourceView', 'ctx.view.select("Div.chapter")',
                                                     'relative_to=hit.path', 'field="data_file"', 'docx.reference-doc',
                                                     'SourceMatch.closest(selector)', 'hit.closest("Div.example")',
                                                     'SHA-256', '`sha256`', '`null`',
                                                     'toolkit.resource_path(ctx.template.path,',
                                                     'ctx.resource_base / "figures/plot.png"',
                                                     'toolkit.resource_path(ctx.path,',
                                                     'assets/plot%231.png?v=2#detail', 'assets/plot#1.png',
                                                     'file:data%20set.bib', 'file:data%2520set.bib',
                                                     'docProps/custom.xml', '../refs/paper.bib',
                                                     'resource_changed', 'resource_missing', 'error.related', '`--quiet`',
                                                     'bibliography', 'citation-abbreviations', 'plain+tex_math_dollars',
                                                     'resource_unreadable', 'pandoc_conversion_failed', 'pandoc_event',
                                                     'copy.deepcopy(block)', 'ambiguous_node',
                                                     'coverage.executed', 'coverage.planned', 'rule_conflict',
                                                     'layout_conflict', '`warnings`', '`diagnostics`', '`--final`',
                                                     'typeast render manuscript/main.md', 'typeast publish manuscript/main.md')),
                ('renderer', 'running-title', ('from typeast import TransformContext, renderer, toolkit',
                                                'toolkit.text(')),
                ('renderer', 'section', ('@renderer.transform(', 'coverage.executed', '`diagnostics`')),
                ('renderer', 'table-header', ('equal_priority', '`warnings`', '`diagnostics`')),
                ('renderer', 'page-layout', ('@renderer.layout(', 'layout_conflict', 'coverage.planned',
                                             '`warnings`', '`diagnostics`', 'bottom-margin', 'invalid_docx_option',
                                             'paper-defaults', 'Letter', '3.175', '2.54')),
                ('hooks', 'blank-compact', ('@hook.post_parse(',)),
                ('hooks', 'open-output', ('--quiet --json', 'output_renamed', 'actual_path', 'io_error', 'running',
                                          'render --json', 'output_exists', '`field`', '`path`',
                                          'main-1.build.json', 'main-2.docx', 'output_rollback_failed')),
                ('hooks', 'svg-rasterize', ('ctx.resource_base', 'file:assets/plot%20A.svg?rev=2',
                                            'assets/plot A.svg', 'file:assets/plot%2520A.svg',
                                            'ctx.warn()', 'ignored_raster_settings', 'metadata.raster',
                                            '--final --json', 'render --json', 'publish --json', '--quiet')),
                ('hooks', 'git-review', ('from typeast.builtins import compare_docx', 'input.role',
                                         'input.identity', '`warnings`', 'pandoc_event', 'doc.to_json()',
                                         'input_mismatch', 'ctx.resources.add(', 'typeast.dependencies',
                                         'ctx.view.select("Div.chapter")', 'invalid_resource', 'field="data_file"',
                                         'error.related', '`--quiet`')),
                ('hooks', 'word-update', ('from typeast.workspace import AppliedWordLayout',)),
            ):
                with self.subTest(lang=lang, name=name):
                    detail = inspect_extensions(kind, name=name, builtins=True, lang=lang)['detail']
                    self.assertNotIn('typeast check', detail['documentation'])
                    for statement in imports:
                        self.assertIn(statement, detail['documentation'])

    def test_both_parser_help_pages_cover_every_public_toolkit_method(self):
        for lang in ('en', 'zh-CN'):
            page = inspect_extensions('parsers', name='composable-markdown', builtins=True, lang=lang)
            for name in dir(toolkit):
                if not name.startswith('_'):
                    with self.subTest(lang=lang, helper=name):
                        self.assertIn(f'toolkit.{name}(', page['detail']['documentation'])

    def test_all_builtin_help_topics_have_chinese_translations(self):
        for kind in ('inputs', 'parsers', 'renderer', 'hooks'):
            for item in inspect_extensions(kind, builtins=True)[kind]:
                with self.subTest(kind=kind, name=item['name']):
                    lookup = item['identifier'] if kind == 'renderer' else item['name']
                    detail = inspect_extensions(kind, name=lookup, builtins=True, lang='zh-CN')['detail']
                    if kind == 'renderer':
                        self.assertIn(lookup, detail['documentation'])
                        english = inspect_extensions(kind, name=lookup, builtins=True)['detail']
                        self.assertIn(lookup, english['documentation'])
                    self.assertEqual(detail['docs'], item['docs'][:-3] + '.zh-CN.md')
                    self.assertIn('[English](', detail['documentation'])

    def test_filesystem_help_describes_live_resources_in_both_languages(self):
        catalog = inspect_extensions('inputs', builtins=True)['inputs']
        self.assertEqual([item['name'] for item in catalog], ['filesystem', 'git'])
        for lang in ('en', 'zh-CN'):
            with self.subTest(lang=lang):
                detail = inspect_extensions('inputs', name='filesystem', builtins=True, lang=lang)['detail']
                for text in ('--input filesystem --json', '"provider":"filesystem","identity":null',
                             'ctx.input.is_relocated', 'selector: null', 'relocate(root)', 'pin(identity,',
                             'git::HEAD', 'git-review', 'invalid_parsed_document', 'typeast.workspace.parse(entry)'):
                    self.assertIn(text, detail['documentation'])

    def test_git_help_distinguishes_targets_from_baselines_in_both_languages(self):
        for lang in ('en', 'zh-CN'):
            for kind, name in (('inputs', 'git'), ('hooks', 'git-review')):
                with self.subTest(lang=lang, kind=kind):
                    detail = inspect_extensions(kind, name=name, builtins=True, lang=lang)['detail']
                    for field in ('@input_provider("git")', 'typeast render layout.md --input git::HEAD',
                                  'ctx.render_bytes(', 'input.provider', 'input.identity', 'input.selector', 'input.role',
                                  'baseline', '--input git::HEAD~1 --json', 'ctx.resource_base / "figures/plot.png"',
                                  '`post-parse`', '`pre-render`'):
                        self.assertIn(field, detail['documentation'])

    def test_offline_help_distinguishes_ast_hooks_and_renderer_in_both_languages(self):
        topics = [
            ('parsers', 'composable-markdown', ('post-parse', 'pre-render', 'numbered-references',
                                                 'svg-rasterize', 'write::keep-together', 'extension-points')),
            ('hooks', 'numbered-references', ('post-parse', 'provide.numbered-references', 'Transform')),
            ('hooks', 'svg-rasterize', ('post-parse', 'pre-render', 'write::keep-together')),
            ('renderer', 'write::keep-together', ('pre-render', 'svg-rasterize', 'Div.keep-together')),
        ]
        for lang in ('en', 'zh-CN'):
            for kind, name, terms in topics:
                with self.subTest(lang=lang, name=name):
                    detail = inspect_extensions(kind, name=name, builtins=True, lang=lang)['detail']
                    for term in terms:
                        self.assertIn(term, detail['documentation'])

    def test_bundled_help_explains_final_matches_and_state_in_both_languages(self):
        for lang in ('en', 'zh-CN'):
            for name in ('composable-markdown', 'running-title', 'section', 'keep-together', 'table-header', 'page-layout'):
                with self.subTest(lang=lang, name=name):
                    kind = 'parsers' if name == 'composable-markdown' else 'renderer'
                    detail = inspect_extensions(kind, name=name, builtins=True, lang=lang)['detail']
                    text = detail['documentation']
                    self.assertIn('--final', text)
                    self.assertIn('--explain', text)
                    if kind == 'renderer':
                        self.assertIn('ctx.local', text)
                    if name in ('composable-markdown', 'page-layout'):
                        self.assertIn('engine.validate_parameters(source)', text)
                    if name in ('section', 'page-layout'):
                        for term in ('ctx.path', 'defer', 'DiagnosticError(', 'path=path', '`origin`'):
                            self.assertIn(term, text)
                        for removed in ('ctx.origin', 'RuleOrigin', 'origin.error('):
                            self.assertNotIn(removed, text)
                    if name in ('section', 'running-title'):
                        self.assertIn('Literal', text)
                        self.assertIn('ctx: TransformContext', text)
                    if name == 'section':
                        self.assertIn('py.typed', text)
                        self.assertIn('page_break', text)
                    if name == 'page-layout':
                        self.assertIn('ctx: LayoutContext', text)
                        self.assertIn('root_layout=my_layout', text)
                        self.assertNotIn('section', detail)
                        self.assertNotIn('page_break', detail)
                        self.assertIn('partial_section', text)
                    if name == 'section':
                        for needle in ('ctx.section.mark(', 'exclusive=True', 'page-break', 'section_overlap'):
                            self.assertIn(needle, text)
                    if name == 'table-header':
                        self.assertIn('post_parse_index', text)

    def test_native_callback_can_lack_module_and_signature_metadata(self):
        class Opaque:
            __signature__ = 'unavailable'

            def __call__(self, ctx):
                raise AssertionError('inspection must not execute the callback')

        callback = Opaque()
        callback.__module__ = None
        callback.__qualname__ = 'native.note'
        renderer.transform('.note', name='note', summary='Format a note.')(callback)
        plugin = SimpleNamespace(install=lambda engine: engine.register(callback))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin):
            detail = self.query('inspect', 'renderer', 'transform::note', '--config', self.config)['detail']
        self.assertEqual(detail['summary'], 'Format a note.')
        self.assertIsNone(detail['signature'])
        self.assertEqual(detail['source'], 'native.note')

    def test_untranslated_extension_uses_its_declared_resource(self):
        guide = self.root / 'docs' / 'running-title.md'
        guide.parent.mkdir()
        guide.write_text('# Custom help', encoding='utf-8')
        with patch('typeast.workspace.inspection.resources.files', return_value=self.root):
            detail = self.query('inspect', 'renderer', 'running-title', '--builtins', '--lang', 'zh-CN')['detail']
        self.assertEqual(detail['docs'], 'typeast::docs/running-title.md')
        self.assertEqual(detail['documentation'], '# Custom help')

    def test_only_renderer_addresses_the_catalog(self):
        with self.assertRaisesRegex(ValueError, 'renderer'):
            inspect_extensions('rules', builtins=True)
        with redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as caught:
            main(['inspect', 'rules', '--builtins'])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('renderer', err.getvalue())
        for group in ((), ('renderer',)):
            result = self.query('inspect', *group, '--builtins')
            self.assertNotIn('rules', result)
            self.assertEqual({r['stage'] for r in result['renderer']}, {'transform', 'write', 'layout'})
            for item in result['renderer']:
                self.assertEqual(item['kind'], 'renderer')
                self.assertEqual(item['identifier'], f"{item['stage']}::{item['name']}")
        for identifier in ('transform::section', 'write::keep-together', 'layout::page-layout'):
            name = identifier.split('::')[1]
            result = self.query('inspect', 'renderer', name, '--builtins')
            self.assertEqual(result, self.query('inspect', 'renderer', identifier, '--builtins'))
            self.assertEqual(result['detail']['identifier'], identifier)
            self.assertEqual(result['command'], 'inspect renderer')
            self.assertEqual(result['detail']['kind'], 'renderer')
            self.assertTrue(result['detail']['source'].startswith('typeast.builtins.renderer.'))

    def test_builtin_catalog_and_installed_cli(self):
        result = self.query('inspect', 'renderer', '--builtins')
        self.assertIsNone(result['config'])
        self.assertEqual({r['name'] for r in result['renderer']},
                         {'page-layout', 'page-defaults', 'running-title', 'section', 'keep-together', 'table-header'})
        self.assertNotIn('aliases', result)
        args = [sys.executable, '-I', '-m', 'typeast', 'inspect', 'renderer', '--json']
        self.assertEqual(json.loads(subprocess.check_output(args, cwd=self.root.parent)), result)
        hooks = self.query('inspect', 'hooks', '--builtins')['hooks']
        update = next(h for h in hooks if h['name'] == 'word-update')
        self.assertEqual(update['stage'], 'pre-publish')
        self.assertTrue(update['requires_word'])

    def test_overview_details_and_lookup_errors(self):
        result = self.query('inspect', '--builtins')
        self.assertEqual(result['command'], 'inspect')
        markdown = next(i for i in result['renderer'] if i['name'] == 'running-title')
        self.assertEqual(set(markdown), {'kind', 'name', 'summary', 'selector', 'stage', 'key', 'plugin', 'identifier'})
        self.assertTrue(markdown['summary'])
        self.assertTrue(all(item['summary'] for item in result['hooks']))
        self.assertNotIn('aliases', result)
        self.assertEqual([p['name'] for p in result['parsers']], ['composable-markdown'])
        error = self.query('inspect', '--builtins', 'parsers', 'markdown', ok=False)
        self.assertEqual(error['code'], 'unknown_parser')
        detail = self.query('inspect', '--builtins', 'parsers', 'composable-markdown')['detail']
        self.assertEqual(detail['docs'], 'typeast::docs/composable-markdown.md')
        self.assertIn('{.compose}', detail['documentation'])
        rule = self.query('inspect', '--builtins', 'renderer', 'running-title')['detail']
        self.assertEqual(rule['docs'], 'typeast::docs/running-title.md')
        self.assertIn('ctx.section.export', rule['documentation'])
        self.assertIn('(composable-markdown.md)', rule['documentation'])
        self.assertIn('(running-title.md)', detail['documentation'])
        word_update = self.query('inspect', 'hooks', 'word-update', '--builtins')['detail']
        self.assertEqual(word_update['stage'], 'pre-publish')
        self.assertTrue(word_update['requires_word'])
        for group, code in [('renderer', 'unknown_rule'), ('hooks', 'unknown_hook')]:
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
            '@renderer.transform(".note", name="note", docs="notes::guide.md")\n'
            'def note(ctx): return None\n'
            'class Plugin:\n'
            '    def __init__(self, root, options): pass\n'
            '    def install(self, engine): engine.register(note)\n', encoding='utf-8')
        (package / 'guide.md').write_text('# Note', encoding='utf-8')
        (package / 'guide.zh-CN.md').write_text('# 提示', encoding='utf-8')
        for lang, title in [('en', '# Note'), ('zh-CN', '# 提示')]:
            detail = inspect_extensions('renderer', name='note', config=self.config, lang=lang)['detail']
            self.assertEqual(detail['source'], 'notes.plugin.note')
            self.assertEqual(detail['documentation'], title)

    def test_shared_package_docs_and_bound_methods_are_loaded_on_demand(self):
        reference = 'typeast::docs/running-title.md'

        class Plugin:
            def install(self, engine):
                engine.register(self.aside, self.prepare)

            @renderer.transform('.aside', name='aside', summary='Render an aside.', docs=reference)
            def aside(self, ctx):
                raise AssertionError('inspection must not render')

            @hook.pre_parse('prepare', summary='Prepare input.', docs=reference)
            def prepare(self, ctx):
                raise AssertionError('inspection must not execute hooks')

        config = ['--config', str(self.config)]
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: Plugin()):
            with patch('typeast.workspace.inspection.resources.files', side_effect=AssertionError('eager read')):
                self.query('inspect', *config)
                for group in ('renderer', 'hooks'):
                    catalog = self.query('inspect', group, *config)
                    self.assertNotIn('documentation', json.dumps(catalog))
                with redirect_stdout(StringIO()) as stdout:
                    main(['inspect', 'renderer', *config])
                self.assertIn('Render an aside.', stdout.getvalue())
                self.assertNotIn('# Running title', stdout.getvalue())
            for group, name in [('renderer', 'aside'), ('hooks', 'prepare')]:
                item = self.query('inspect', group, name, *config)['detail']
                self.assertEqual(item['docs'], reference)
                self.assertIn('# Running title', item['documentation'])
                self.assertFalse({'parameters', 'parameter_details', 'description', 'examples'} & item.keys())
                if name == 'aside':
                    self.assertEqual(item['signature'], '(ctx)')
                if name == 'prepare':
                    self.assertEqual(item['summary'], 'Prepare input.')
            with redirect_stdout(StringIO()) as stdout:
                main(['inspect', 'renderer', 'aside', *config])
            self.assertIn(reference, stdout.getvalue())
            self.assertIn('# Running title', stdout.getvalue())

    def test_missing_docs_fail_only_for_selected_item(self):
        @renderer.transform('.local', name='local', docs='typeast::docs/absent.md')
        def local(ctx):
            """Available without the guide."""
            return None

        @hook.post_publish('other', docs='no_such_typeast_package::guide.md')
        def other(ctx):
            pass

        plugin = SimpleNamespace(install=lambda engine: engine.register(local, other))
        self.source.write_text('---\nclasses: [local]\n---\nExample', encoding='utf-8')
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            self.query('parse', self.source)
            self.query('inspect', 'renderer', 'running-title', '--config', self.config)
            for group, name in [('renderer', 'local'), ('hooks', 'other')]:
                catalog = self.query('inspect', group, '--config', self.config)
                record = next(r for r in catalog[group] if r['name'] == name)
                diagnostic = self.query('inspect', group, name, '--config', self.config, ok=False)
                self.assertEqual(diagnostic['code'], 'documentation_error')
                self.assertEqual(diagnostic['field'], 'docs')
                self.assertEqual(diagnostic['path'], record['docs'])

    def test_installed_builtins_have_readable_docs(self):
        config = self.root / 'builtins.toml'
        config.write_text('[tool.typeast]\n', encoding='utf-8')
        for kind in ('inputs', 'parsers', 'renderer', 'hooks'):
            result = inspect_extensions(kind, config=config)
            self.assertEqual(result['config'], str(config))
            for record in result[kind]:
                with self.subTest(name=record['name']):
                    item = inspect_extensions(kind, name=record['name'], config=config)['detail']
                    self.assertTrue(item['summary'])
                    self.assertEqual(item['docs'], record['docs'])
                    self.assertTrue(item['documentation'].startswith('# '))
                    self.assertNotIn('documentation', record)
        output = subprocess.check_output([sys.executable, '-I', '-m', 'typeast', 'inspect', 'renderer',
                                          'running-title', '--config', str(config), '--json'], cwd=self.root)
        result = json.loads(output)
        self.assertEqual(result['config'], str(config))
        self.assertIn('header-title', result['detail']['documentation'])

    def style_config(self):
        body = StyleSet('sample.body', (StyleSpec('Sample Body', options={'size-pt': 12}),))
        shared = StyleSet('sample.shared', (StyleSpec('Sample Shared'),))

        @renderer.transform('.sample-body', name='sample-body', styles=(body, shared))
        def render_body(ctx):
            return None

        @renderer.transform('.sample-note', name='sample-note', styles=(body,))
        def render_note(ctx):
            return None

        @renderer.layout('.sample-layout', name='sample-layout', styles=(body,))
        def apply_layout(ctx):
            pass

        def install(engine):
            engine.register(shared, render_body, render_note, apply_layout)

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
        rules = self.catalog('renderer', *config)
        hooks = self.catalog('hooks', *config)
        styles = self.catalog('styles', *config)
        self.assertEqual(rules[0].split(), ['STAGE', 'RENDERER', 'SELECTOR', 'SUMMARY'])
        self.assertEqual(hooks[0].split(), ['STAGE', 'HOOK', 'SUMMARY'])
        self.assertTrue(any(row.split()[:3] == ['transform', 'sample-note', '.sample-note'] for row in rules))
        self.assertFalse(any(row.split()[:2] == ['pre-parse', 'expand'] for row in hooks))
        parsers = self.catalog('parsers', *config)
        self.assertEqual(parsers[0].split(), ['PARSER', 'SUMMARY'])
        self.assertEqual([row.split()[0] for row in parsers[1:]], ['composable-markdown'])
        overview = self.catalog(*config)
        self.assertEqual(overview[:-2], [*self.catalog('inputs', *config), '', *parsers, '', *rules, '', *hooks, '', *styles])
        self.assertTrue(overview[-1].startswith('Details  '))
        combined = self.query('inspect', *config)
        self.assertTrue(all(set(item) == {'name', 'summary'} for item in combined['styles']))
        with redirect_stdout(StringIO()) as output:
            format_inspection(None, combined)
        self.assertIn('sample.body', output.getvalue())

    def test_style_counts_and_rule_names_are_complete(self):
        config = self.style_config()
        header, *rows = self.catalog('styles', *config)
        count, users = header.index('STYLES'), header.index('RULES')
        groups = self.query('inspect', 'styles', *config)['styles']
        for row, item in zip(rows, groups, strict=True):
            self.assertEqual(row[:count].strip(), item['name'])
            self.assertEqual(row[count:users].rstrip(), str(len(item['keys'])).rjust(len('STYLES')))
            self.assertEqual(row[users:].strip(), 'global' if item['global_scope'] else ', '.join(item['rules']))
        self.assertEqual(self.catalog('styles', '--builtins'), ['STYLE SET  STYLES  RULES'])
        self.assertNotIn('STYLE SET', '\n'.join(self.catalog('--builtins')))

    def test_wide_extension_names_align_with_ascii_headers(self):
        @renderer.transform('.中文', name='中文', summary='Example.')
        def example(ctx):
            return None

        plugin = SimpleNamespace(install=lambda engine: engine.register(example))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            header, *rows = self.catalog('renderer', '--config', self.config)
        row = next(line for line in rows if '中文' in line)
        self.assertEqual(row.index('Example.') + 4, header.index('SUMMARY'))

    def test_named_styles_and_rule_dependencies(self):
        config = self.style_config()
        self.assertEqual(self.query('inspect', 'styles', '--builtins')['styles'], [])
        result = self.query('inspect', 'styles', *config)
        self.assertIn('sample.body', {item['name'] for item in result['styles']})
        body = self.query('inspect', 'renderer', 'sample-body', *config)['detail']
        self.assertEqual(body['styles'], ['sample.body', 'sample.shared'])
        detail = self.query('inspect', 'styles', 'sample.body', *config)['detail']
        self.assertFalse(detail['global_scope'])
        self.assertEqual(detail['rules'], ['layout::sample-layout', 'transform::sample-body', 'transform::sample-note'])
        self.assertEqual(detail['styles']['Sample Body']['options']['size-pt'], 12)
        self.assertTrue(self.query('inspect', 'styles', 'sample.shared', *config)['detail']['global_scope'])
        diagnostic = self.query('inspect', 'styles', 'absent', *config, ok=False)
        self.assertEqual(diagnostic['code'], 'unknown_style_set')
        with redirect_stdout(StringIO()) as out:
            main(['inspect', 'styles', 'sample.body', *config])
        self.assertIn('Sample Body', out.getvalue())

    def test_qualified_renderer_queries_disambiguate_style_consumers(self):
        style = StyleSet('notes', (StyleSpec('Note'),))

        @renderer.transform('Para', name='note', styles=(style,))
        def change(ctx):
            pass

        @renderer.write('Para', name='note', styles=(style,))
        def write(ctx):
            pass

        @renderer.layout(':root', name='note', styles=(style,))
        def layout(ctx):
            pass

        plugin = SimpleNamespace(install=lambda engine: engine.register(change, write, layout))
        config = ['--config', self.config]
        ids = ['layout::note', 'transform::note', 'write::note']
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin):
            error = self.query('inspect', 'renderer', 'note', *config, ok=False)
            self.assertEqual(error['code'], 'ambiguous_rule')
            self.assertNotIn('sample::plugin', error['message'])
            for identifier in ids:
                self.assertIn(identifier, error['message'])
                detail = self.query('inspect', 'renderer', identifier, *config)['detail']
                self.assertEqual((detail['identifier'], detail['name'], detail['plugin']),
                                 (identifier, 'note', 'sample::plugin'))
            self.assertEqual(self.query('inspect', 'styles', 'notes', *config)['detail']['rules'], ids)
            group, = self.query('inspect', 'styles', *config)['styles']
            self.assertEqual(group['rules'], ids)
            for invalid in ('sample::plugin:transform:note', 'typeast.builtins:write:keep-together',
                            'transform::keep-together', 'render::note', 'write:note', '::note', 'write::'):
                with self.subTest(invalid=invalid):
                    error = self.query('inspect', 'renderer', invalid, *config, ok=False)
                    self.assertEqual(error['code'], 'unknown_rule')

    def test_rule_style_dependencies_survive_global_registration_and_failed_batches(self):
        early = StyleSet('early', (StyleSpec('Early'),))
        late = StyleSet('late', (StyleSpec('Late'),))

        @renderer.write('Para', name='note', styles=(early, late))
        def note(ctx):
            pass

        def install(engine):
            engine.register(early, note, late)
            with self.assertRaises(ValueError):
                engine.register_styles(StyleSet('failed', (StyleSpec('Temporary'),)), StyleSpec('Late', 'table'))

        config = ['--config', self.config]
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: SimpleNamespace(install=install)):
            catalog = self.query('inspect', 'renderer', *config)['renderer']
            self.assertEqual(next(r['styles'] for r in catalog if r['name'] == 'note'), ['early', 'late'])
            detail = self.query('inspect', 'renderer', 'note', *config)['detail']
            self.assertEqual(detail['styles'], ['early', 'late'])
            groups = self.query('inspect', 'styles', *config)['styles']
            self.assertEqual({g['name']: g['rules'] for g in groups},
                             {'early': ['write::note'], 'late': ['write::note']})

    def test_summary_uses_only_first_line_of_callback_documentation(self):
        @renderer.transform('.note', name='note')
        def note(ctx):
            """Short note.

            Long description.
            """
            return None

        @hook.post_parse('analyze')
        def analyze(ctx):
            """Analyze parts.

            More details.
            """

        plugin = SimpleNamespace(install=lambda engine: engine.register(note, analyze))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            result = self.query('inspect', '--config', self.config)
            for group, name, summary in [('renderer', 'note', 'Short note.'), ('hooks', 'analyze', 'Analyze parts.')]:
                item = next(entry for entry in result[group] if entry['name'] == name)
                self.assertEqual(item['summary'], summary)
                detail = self.query('inspect', group, name, '--config', self.config)['detail']
                self.assertTrue(detail['documentation'].startswith(summary + '\n\n'))

    def test_all_decorators_share_resource_validation(self):
        def bad(ctx):
            pass

        for decorator in (renderer.transform, renderer.write, renderer.layout, hook.pre_parse, hook.post_parse,
                          hook.pre_render, hook.post_render, hook.pre_publish, hook.post_publish):
            target = '.bad' if decorator in (renderer.transform, renderer.write, renderer.layout) else 'bad'
            for reference in ('pkg:docs/legacy.md', 'pkg::docs::bad.md', 'pkg::/tmp/doc.md', 'pkg::../doc.md', 'pkg::docs/../doc.md', 'pkg::docs//doc.md',
                              'pkg::C:/doc.md', 'pkg::docs\\doc.md', 'guide.md', 'pkg::module.py', 42):
                with self.subTest(decorator=decorator, reference=reference), self.assertRaisesRegex(ValueError, 'bad'):
                    decorator(target, docs=reference)(bad)
            with self.assertRaisesRegex(ValueError, 'summary'):
                decorator(target, summary='line\nbreak')(bad)

    def test_plugin_discovery_and_effective_plan_stop_after_parse(self):
        calls = []

        @renderer.transform('.note')
        def note(ctx):
            """Render one note."""
            raise AssertionError('unexpected render')

        @parser('generate')
        def generate(ctx):
            calls.append('generate')
            return assemble(ctx, [Template(Path('generated.md'), {'classes': ['note']}, 'private')])

        @hook.post_parse('observe')
        def observe(ctx):
            calls.append('observe')

        @hook.pre_render('later')
        def later(ctx):
            self.fail('unexpected pre-render')

        def install(engine):
            print('plugin startup')
            engine.register(note, generate, observe, later)

        (self.root / 'defaults.yml').write_text('build: {pre-publish: [git-review, word-update]}\n', encoding='utf-8')
        with self.config.open('a', encoding='utf-8') as stream:
            stream.write('defaults = "defaults.yml"\n')
        self.source.write_text('---\nauthor: private\nprofiles:\n  draft:\n    parser: generate\n'
                               '    build:\n      post-parse: [observe]\n'
                               '      pre-render: [later]\n      pre-publish-append: [word-update, close-output]\n'
                               '      post-publish: [open-output]\n      output-subdir: drafts\n---\nprivate',
                               encoding='utf-8')
        args = ('inspect', 'pipeline', self.source, '--profile', 'draft')
        with patch('typeast.workspace.pipeline.load_callable',
                   return_value=lambda root, options: SimpleNamespace(install=install)):
            catalog = self.query('inspect', 'renderer', '--config', self.config)
            item = next(r for r in catalog['renderer'] if r['name'] == 'note')
            self.assertIsNone(item['docs'])
            self.assertEqual(item['summary'], 'Render one note.')
            self.assertEqual(item['signature'], '(ctx)')
            self.assertEqual(item['plugin'], 'sample::plugin')
            self.assertEqual(calls, [])
            result = self.query(*args)
            self.assertEqual(calls, ['generate', 'observe'])
            self.assertNotIn('private', json.dumps(result))
            self.assertEqual(result['requested_parser'], 'generate')
            self.assertEqual(result['queues']['pre-parse'], [])
            self.assertEqual(result['parser'], 'generate')
            self.assertEqual(result['queues']['pre-publish'], ['git-review', 'word-update', 'close-output'])
            self.assertEqual(result['queues']['post-publish'], ['open-output'])
            self.assertEqual(result['ast_schedule']['post-parse'],
                             [{'name': 'observe', 'paths': [str(self.source), str(self.root / 'generated.md')]}])
            self.assertEqual(result['parts'][-1]['classes'], ['note'])
            self.assertEqual(result['templates'][1]['path'], str(self.root / 'generated.md'))
            self.assertTrue(result['requires_word'])
            self.assertEqual(result['output'], str(self.root / 'output/drafts/entry.docx'))
            custom = self.root / 'custom.docx'
            plan = self.query(*args, '--skip-hook', 'git-review', '-o', custom)
            self.assertEqual(plan['output'], str(custom))
            self.assertEqual(plan['queues']['pre-publish'], ['word-update', 'close-output'])
            self.assertFalse(custom.exists())
            self.assertFalse((self.root / 'output').exists())

    def test_incompatible_compose_child_fails_at_parse_before_export_or_render(self):
        @parser('foreign')
        def foreign(ctx):
            return {'pandoc-api-version': [0, 0], 'meta': {}, 'blocks': []}

        self.child.write_text('---\nparser: foreign\n---\n', encoding='utf8')
        plugin = SimpleNamespace(install=lambda engine: engine.register(foreign))
        output = self.root / 'result.json'
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin):
            for args in [('parse', self.source, '-o', output), ('inspect', 'pipeline', self.source)]:
                error = self.query(*args, ok=False)
                self.assertEqual((error['code'], error['stage'], error['extension']),
                                 ('invalid_parser_result', 'parser', 'foreign'))
                self.assertEqual((error['field'], error['path']), ('pandoc-api-version', str(self.child)))
                self.assertIn('[0, 0]', error['message'])
            self.assertFalse(output.exists())

    def test_parse_has_actionable_nested_diagnostics(self):
        self.config.write_text('[tool.typeast]\n', encoding='utf-8')
        self.query('parse', self.source)
        for text, code, field in [('classes: missing', 'invalid_classes', 'classes'),
                                  ('build: {pre-render: [missing]}', 'unknown_hook', 'build.pre-render'),
                                  ('build: {post-parse: [word-update]}', 'wrong_hook_stage', 'build.post-parse'),
                                  ('build: {pre-parse: typo}', 'invalid_queue', 'build.pre-parse')]:
            with self.subTest(text=text):
                self.child.write_text('---\n' + text + '\n---\nExample', encoding='utf-8')
                for command in [('parse',), ('inspect', 'pipeline')]:
                    # A child build becomes effective only when it is the entry.
                    if text.startswith('build:'):
                        self.query(*command, self.source)
                    target = self.child if text.startswith('build:') else self.source
                    error = self.query(*command, target, ok=False)
                    self.assertEqual((error['code'], error['field'], error['path']), (code, field, str(self.child)))
        error = self.query('parse', self.source, '--profile', 'unknown', ok=False)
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
            error = self.query('parse', source, ok=False)
            self.assertEqual((error['code'], error['path']), (code, str(project)))

    def test_no_live_yaml_workspace_or_implicit_plugin_loading(self):
        legacy = self.root / 'workspace.yml'
        legacy.write_text('plugins: [{factory: sample::plugin}]\n', encoding='utf-8')
        self.config.write_text('[project]\nname = "library"\n', encoding='utf-8')
        with patch('typeast.workspace.pipeline.load_callable') as loader:
            self.assertEqual(self.query('parse', self.source, ok=False)['code'], 'workspace_not_found')
            self.config.unlink()
            self.assertEqual(self.query('parse', self.source, ok=False)['code'], 'workspace_not_found')
            self.assertEqual(self.query('parse', self.source, '--config', legacy, ok=False)['code'],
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
                error = self.query('parse', self.source, ok=False)
                self.assertEqual((error['code'], error['field'], error['path']), (code, field, str(self.config)))

    def test_plugin_load_and_init_errors_are_consistent_across_commands(self):
        cases = [
            ('bad_syntax', '\ndef broken(ctx)\n    pass\n', SyntaxError, 'plugin_load_error'),
            ('bad_import', 'raise RuntimeError("import failed")', RuntimeError, 'plugin_load_error'),
            ('bad_factory', 'def Plugin(*args):\n    raise RuntimeError("factory failed")',
             RuntimeError, 'plugin_init_error'),
            ('bad_install', 'class Plugin:\n    def __init__(self, *args): pass\n'
                            '    def install(self, engine): raise LookupError("install failed")',
             LookupError, 'plugin_init_error'),
        ]
        for package, body, cause, code in cases:
            with self.subTest(package=package):
                directory = self.root / 'src' / package
                directory.mkdir(parents=True)
                spec = package + '::Plugin'
                self.config.write_text(f'[[tool.typeast.plugins]]\npath = "src"\nfactory = "{spec}"\n',
                                       encoding='utf8')
                (directory / '__init__.py').write_text('from .renderer import Plugin\n', encoding='utf8')
                module = directory / 'renderer.py'
                module.write_text(body, encoding='utf8')
                with self.assertRaises(DiagnosticError) as caught:
                    inspect_extensions('renderer', config=self.config)
                error = caught.exception
                self.assertIsInstance(error.__cause__, cause)
                self.assertEqual((error.code, error.stage, error.extension), (code, 'plugin', spec))
                self.assertEqual(error.field, 'plugins[0].factory' if code == 'plugin_load_error' else 'plugins[0]')
                detail = error.as_dict()
                if cause is SyntaxError:
                    self.assertEqual((detail['path'], detail['line']), (str(module), 2))
                    self.assertEqual(detail['column'], error.__cause__.offset)
                    self.assertIn(error.__cause__.msg, detail['message'])
                else:
                    self.assertEqual(error.path, str(self.config))
                    self.assertNotIn('line', detail)
                    self.assertNotIn('column', detail)
                    self.assertIn(str(error.__cause__), error.message)
                self.assertEqual(self.query('inspect', 'renderer', '--config', self.config, ok=False), detail)
                # A catalog lookup has no input. Document commands also identify their source.
                for query in [('parse', self.source), ('inspect', 'pipeline', self.source)]:
                    self.assertEqual(self.query(*query, ok=False),
                                     dict(detail, input={'provider': 'filesystem', 'identity': None}))
                for cmd in (['publish'], ['render'], ['parse'], ['inspect', 'pipeline']):
                    args = [*cmd, '--config', str(self.config), '--help']
                    runs = [(args, 2)]
                    if cmd[0] in ('publish', 'render'):
                        runs.append(([*cmd, str(self.source), '--quiet'], 1))
                    for argv, status in runs:
                        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as exit_error:
                            main(argv)
                        self.assertEqual(exit_error.exception.code, status)
                        self.assertIn(str(error), stderr.getvalue())
                        self.assertNotIn('Traceback', stderr.getvalue())
                self.assertFalse((self.root / 'output').exists())

    def test_plugin_boundary_preserves_explicit_diagnostics_and_control_exceptions(self):
        for error in (DiagnosticError('plugin_config', 'Missing option', field='options.size'),
                      KeyboardInterrupt(), SystemExit(23)):
            with self.subTest(error=type(error).__name__), patch(
                    'typeast.workspace.pipeline.load_callable', side_effect=error):
                with self.assertRaises(type(error)) as caught:
                    inspect_extensions('renderer', config=self.config)
                self.assertIs(caught.exception, error)
                if isinstance(error, DiagnosticError):
                    self.assertEqual((error.code, error.field), ('plugin_config', 'options.size'))
                    self.assertEqual((error.stage, error.extension), ('plugin', 'sample::plugin'))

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
