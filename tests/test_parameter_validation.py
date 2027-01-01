"""Fast, non-mutating checks for resolved parameters and source occurrences."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from typeast import (
    DiagnosticError, ParameterLoader, RenderEngine, RenderPipeline, Template, hook, parser, read_source,
    render_docx, renderer,
)
from typeast.workspace import WorkspaceEngine, parse, init_workspace, inspect_pipeline, render_bytes
from typeast.workspace.cli import main


class ParameterValidationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = init_workspace('.', output_dir=folder.name)
        self.entry = self.root / 'manuscript/main.md'

    def source(self, fields, body='Body'):
        self.entry.write_text(f'---\n{fields}\n---\n{body}', encoding='utf-8')
        return self.entry

    def test_loaded_settings_need_no_files_parser_layout_or_build_state(self):
        @parser('literal')
        def literal(ctx):
            self.fail('parser called')

        @hook.post_parse('unused')
        def unused(ctx):
            self.fail('hook called')

        @renderer.layout(':root', docx_keys=('watermark',), validate=lambda params: self.fail('layout plan'))
        def mark(ctx):
            self.fail('layout called')

        self.source("""parser: literal
classes: [chapter]
include: local.yml
typeast: {context: {source: notes/original.txt}}
build: {post-parse: [unused], output-filename: Report, pre-publish: [git-review]}
docx: {watermark: sample}
""", '[Missing](missing.md){.compose}')
        include = self.entry.with_name('local.yml')
        include.write_text('profiles: {proof: {theme: {ink: blue}}}', encoding='utf-8')
        engine = WorkspaceEngine(self.root, self.entry)
        engine.register(literal, unused, mark)
        choose = Mock(return_value='proof')
        loaded = engine.parameter_loader.load(self.entry, profile=choose, overrides={'theme': {'size': 12}})
        original = deepcopy(loaded)
        include.unlink()
        self.entry.unlink()
        trace = engine.trace
        calls = []

        def change(classes, params, path):
            params['theme'].clear()
            params['build'].clear()

        def observe(classes, params, path):
            calls.append((classes, params['theme'], params['build']['post-parse'], path))

        engine.register_parameter_check(change)
        engine.register_parameter_check(observe)
        with (patch('subprocess.run', side_effect=AssertionError('external process')),
              patch.object(Path, 'read_text', side_effect=AssertionError('read file')),
              patch.object(ParameterLoader, 'load', side_effect=AssertionError('reloaded parameters'))):
            self.assertIsNone(engine.validate_parameters(loaded))
        choose.assert_called_once_with(frozenset({'proof'}))
        self.assertEqual(calls, [(('chapter',), {'ink': 'blue', 'size': 12}, ['unused'],
                                  self.entry.parent / 'notes/original.txt')])
        self.assertEqual(loaded, original)
        self.assertIs(engine.trace, trace)
        self.assertIsNone(engine.scopes)
        self.assertEqual((engine.effective_profile, engine.output_filename, engine.pre_publish), (None, None, ()))

    def test_explicit_scope_checks_use_the_supplied_path_and_do_not_read_the_body(self):
        source = ParameterLoader().load(self.source('title: Report'))
        block = dict(t='Div', c=[['', [], [['label', 'local']]], []])
        view = read_source(source, {'pandoc-api-version': [1, 23], 'meta': {}, 'blocks': [block]})
        engine = RenderPipeline()
        calls = []
        engine.register_parameter_check(lambda classes, params, path: calls.append((path, params)))
        for path, params in view.parameters:
            engine.validate_parameters(path, params)
        self.assertEqual(tuple(calls), view.parameters)
        self.assertEqual(calls[-1], (self.entry, {'label': 'local'}))
        with self.assertRaises(TypeError):
            engine.validate_parameters(source, {})
        with self.assertRaises(TypeError):
            engine.validate_parameters(self.entry)

    def test_plugin_can_check_another_source_without_consuming_or_recording_its_queues(self):
        config = self.root / 'pyproject.toml'
        with config.open('a', encoding='utf-8') as project:
            project.write('\n[[tool.typeast.plugins]]\nfactory = "example::Plugin"\n')
        self.source('title: Article')

        def install(engine):
            template = Template(self.entry.with_name('other.md'), {
                'build': {'post-parse': ['blank-compact'], 'pre-publish': ['git-review']},
            }, '')
            loaded = engine.parameter_loader.load(template)
            engine.validate_parameters(loaded)
            self.assertEqual(loaded.params['build'], template.params['build'])

        plugin = SimpleNamespace(install=install)
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin):
            plan = inspect_pipeline(self.entry)
        self.assertNotIn('blank-compact', plan['queues']['post-parse'])
        self.assertNotIn('git-review', plan['queues']['pre-publish'])

    def filesystem_diagnostic(self, error):
        """Static reads have no provider. The build adds exactly its input to the same diagnostic."""
        self.assertIsNone(error.input)
        return dict(error.as_dict(), input={'provider': 'filesystem', 'identity': None})

    def test_static_and_workspace_diagnostics_share_source_field_and_error_code(self):
        engine = WorkspaceEngine(self.root, self.entry)
        cases = [
            ('parser: absent', 'unknown_parser', 'parser'),
            ('build: {pre-parse: [absent]}', 'unknown_hook', 'build.pre-parse'),
            ('build: {pre-render: [blank-compact]}', 'wrong_hook_stage', 'build.pre-render'),
            ('build: {post-render: [absent]}', 'unknown_hook', 'build.post-render'),
            ('build: {pre-publish-append: [absent]}', 'unknown_hook', 'build.pre-publish-append'),
            ('build: {post-publish: [absent]}', 'unknown_hook', 'build.post-publish'),
            ('build: {output-subdir: ../outside}', 'invalid_build_option', 'build.output-subdir'),
            ('build: {output-filename: bad.txt}', 'invalid_build_option', 'build.output-filename'),
            ('build: {read-only: 1}', 'invalid_build_option', 'build.read-only'),
        ]
        for fields, code, field in cases:
            with self.subTest(fields=fields):
                loaded = engine.parameter_loader.load(self.source(fields))
                with self.assertRaises(DiagnosticError) as static:
                    engine.validate_parameters(loaded)
                with self.assertRaises(DiagnosticError) as workspace:
                    parse(self.entry)
                error = static.exception
                self.assertEqual((error.path, error.code, error.field), (str(self.entry), code, field))
                self.assertEqual(workspace.exception.as_dict(), self.filesystem_diagnostic(error))
        self.assertFalse((self.root / 'output').exists())

    def test_loader_and_cli_locate_bad_yaml_and_nested_include_declarations(self):
        engine = WorkspaceEngine(self.root, self.entry)
        defaults = self.entry.parent / 'defaults.yml'
        shared = self.entry.parent / 'shared.yml'
        nested = self.entry.parent / 'nested.yml'
        nested.write_text('title: [broken', encoding='utf8')
        self.source('title: Main')
        for first, second, location, field in (
            ('title: [broken', '', defaults, None),
            ('include: shared.yml', 'include: nested.yml', nested, None),
            ('include: shared.yml', 'include: absent.yml', shared, 'include'),
            ('title: Demo', '', self.entry, 'include[1]'),
        ):
            with self.subTest(location=location, field=field):
                defaults.write_text(first, encoding='utf8')
                shared.write_text(second, encoding='utf8')
                if location == self.entry:
                    self.source('include: [shared.yml, shared.yml::missing]')
                with self.assertRaises(DiagnosticError) as loaded:
                    engine.parameter_loader.load(self.entry)
                diagnostic = loaded.exception.as_dict()
                self.assertEqual((diagnostic['path'], diagnostic['field']), (str(location), field))
                self.assertEqual(diagnostic['code'], 'invalid_template')
                self.assertNotIn(str(location) + ': ', diagnostic['message'])
                with redirect_stdout(StringIO()) as stream, self.assertRaises(SystemExit):
                    main(['parse', str(self.entry), '--json'])
                self.assertEqual(json.loads(stream.getvalue())['diagnostics'],
                                 [self.filesystem_diagnostic(loaded.exception)])

    def test_profile_fields_do_not_become_part_of_the_file_path(self):
        loader = ParameterLoader()
        for body, field in (('{build: {typo: true}}', 'profiles.preview.build.typo'),
                            ('{build: false}', 'profiles.preview.build'),
                            ('{build: {profile: preview}}', 'profiles.preview.build.profile'),
                            ('{include: other.yml}', 'profiles.preview.include'),
                            ('false', 'profiles.preview')):
            self.source('profiles: {preview: ' + body + '}')
            for run in (loader.load, loader.load_child, read_source, parse):
                with self.subTest(body=body, run=run), self.assertRaises(DiagnosticError) as error:
                    run(self.entry)
                self.assertEqual((error.exception.path, error.exception.field), (str(self.entry), field))
        child = self.entry.with_name('other.md')
        child.write_text('---\nprofiles: {preview: {build: {oops: true}}}\n---\nChild', encoding='utf8')
        self.entry.write_text('[Child](other.md){.compose}', encoding='utf8')
        with redirect_stdout(StringIO()) as stream, self.assertRaises(SystemExit):
            main(['parse', str(self.entry), '--json'])
        error, = json.loads(stream.getvalue())['diagnostics']
        self.assertEqual((error['code'], error['path'], error['field']),
                         ('unknown_build_option', str(child), 'profiles.preview.build.oops'))

    def test_invalid_docx_values_have_the_same_diagnostic_without_writing(self):
        engine = WorkspaceEngine(self.root, self.entry)
        cases = [
            ('false', 'docx'),
            ('{page-szie: A4}', 'docx.page-szie'),
            ('{page-size: wrong}', 'docx.page-size'),
            ('{header-distance-cm: -0.1}', 'docx.header-distance-cm'),
            ('{styles: {Label: {letter-spacing-pt: .inf}}}', 'docx.styles.Label.letter-spacing-pt'),
            ('{styles: {Label: {small-caps: "true"}}}', 'docx.styles.Label.small-caps'),
            ('{styles: {Label: {type: character, tab-stops: []}}}', 'docx.styles.Label.tab-stops'),
            ('{styles: {Row: {tab-stops: true}}}', 'docx.styles.Row.tab-stops'),
            ('{styles: {Row: {tab-stops: [{position-pt: -1}]}}}', 'docx.styles.Row.tab-stops'),
            ('{styles: {Row: {tab-stops: [{position-pt: 10}, {position-pt: 10.01}]}}}', 'docx.styles.Row.tab-stops'),
            ('{styles: {Row: {tab-stops: [{position-pt: 10, alignment: typo}]}}}', 'docx.styles.Row.tab-stops'),
            ('{styles: {Row: {tab-stops: [{position-pt: 10, leader: typo}]}}}', 'docx.styles.Row.tab-stops'),
            ('{margin-cm: 0}', 'docx.margin-cm'),
            ('{margin-cm: {top: 1, bottom: 2, left: 1}}', 'docx.margin-cm'),
            ('{margin-cm: {top: 1, bottom: 2, inside: 1, right: 3}}', 'docx.margin-cm'),
            ('{margin-cm: {top: 1, bottom: 2, left: 1, right: 0}}', 'docx.margin-cm.right'),
            ('{margin-cm: {top: 1, bottom: 2, inside: true, outside: 1}}', 'docx.margin-cm.inside'),
            ('{compress-images: "false"}', 'docx.compress-images'),
            ('{page-numbering: {format: roman}}', 'docx.page-numbering.format'),
            ('{page-numbering: {start: 0}}', 'docx.page-numbering.start'),
            ('{page-number-position: {relative-to: top}}', 'docx.page-number-position'),
            ('{header-style: ""}', 'docx.header-style'),
        ]
        for options, field in cases:
            with self.subTest(options=options):
                loaded = engine.parameter_loader.load(self.source('docx: ' + options))
                with self.assertRaises(DiagnosticError) as static:
                    engine.validate_parameters(loaded)
                error = static.exception
                self.assertEqual((error.path, error.field, error.stage), (str(self.entry), field, 'parameter-check'))
                with patch('typeast.engine.docx_writer._render_docx_from_ast', side_effect=AssertionError('writer')):
                    for run in (parse, render_bytes):
                        with self.assertRaises(DiagnosticError) as runtime:
                            run(self.entry)
                        self.assertEqual(runtime.exception.as_dict(), self.filesystem_diagnostic(error))

    def test_composed_child_uses_entry_profile_and_reports_the_child_in_cli_json(self):
        self.source('profiles: {proof: {}}', '[Chapter](chapter.md){.compose}')
        part = self.entry.with_name('chapter.md')
        part.write_text('---\nprofiles:\n  proof:\n    docx: {page-numbering: {start: 0}}\n---\nBody',
                        encoding='utf-8')
        engine = WorkspaceEngine(self.root, self.entry)
        parse(self.entry)
        loaded = engine.parameter_loader.load_child(part, profile='proof')
        with self.assertRaises(DiagnosticError) as static:
            engine.validate_parameters(loaded)
        error = static.exception
        self.assertEqual((error.path, error.field), (str(part), 'docx.page-numbering.start'))
        for run in (parse, inspect_pipeline, render_bytes):
            with self.assertRaises(DiagnosticError) as runtime:
                run(self.entry, profile='proof')
            self.assertEqual(runtime.exception.as_dict(), self.filesystem_diagnostic(error))
        with redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit) as exit_code:
            main(['parse', str(self.entry), '--profile', 'proof', '--json'])
        self.assertEqual(exit_code.exception.code, 1)
        self.assertEqual(json.loads(out.getvalue())['diagnostics'], [self.filesystem_diagnostic(error)])

    def test_parse_and_render_validate_each_occurrence_then_recheck_only_edits(self):
        self.source('build: {post-parse: [label], pre-render: [prepare]}',
                    '[A](part.md){.compose}\n\n[B](part.md){.compose}')
        part = self.entry.with_name('part.md')
        part.write_text('---\nclasses: [item]\nvalue: 1\n---\nBody', encoding='utf-8')
        engine = WorkspaceEngine(self.root, self.entry)
        seen = []

        @hook.post_parse('label')
        def label(ctx):
            ctx.ast['meta']['value'] = 2

        @hook.pre_render('prepare')
        def prepare(ctx):
            ctx.ast['meta']['value'] = 3

        @renderer.transform('Div.item')
        def item(ctx):
            ctx.defer(lambda: seen.append('defer'))

        def check_value(classes, params, path):
            seen.append((path, classes, params['value']))
            params.clear()

        engine.register(label, prepare, item)
        engine.register_parameter_check(check_value)
        child = (part, ('item',), 1)
        engine._parse_document(engine.entry)
        self.assertEqual(seen, [(self.entry, (), 2), child, child])
        seen.clear()
        engine.render(self.entry)
        self.assertEqual(seen, [(self.entry, (), 2), child, child, (self.entry, (), 3), 'defer', 'defer'])

    def test_pre_render_rechecks_new_replaced_moved_and_mutated_sources(self):
        self.source('build: {pre-render: [prepare]}', '\n\n'.join(f'[{n}](part.md){{.compose}}' for n in range(4)))
        part = self.entry.with_name('part.md')
        part.write_text('---\nsettings: {size: 1}\n---\nBody', encoding='utf-8')
        moved = part.with_name('moved.md')
        seen = []

        @hook.pre_render('prepare')
        def prepare(ctx):
            kept, replaced, relocated, edited = ctx.sources
            blocks = ctx.ast['blocks']
            blocks[next(i for i, block in enumerate(blocks) if block is replaced)] = deepcopy(replaced)
            relocated.source_path = moved
            edited.params['settings']['size'] = True
            blocks.append(deepcopy(kept))

        def record(classes, params, path):
            if 'settings' in params:
                seen.append((path, type(params['settings']['size'])))

        engine = WorkspaceEngine(self.root, self.entry)
        engine.register(prepare)
        engine.register_parameter_check(record)
        engine.render(self.entry)
        self.assertEqual(seen, [(part, int)] * 4 + [(part, int), (moved, int), (part, bool), (part, int)])

    def test_static_checks_accept_registered_options_and_leave_dynamic_checks_to_the_writer(self):
        source = self.source('docx: {custom-option: 2}')
        engine = WorkspaceEngine(self.root, source)
        loaded = engine.parameter_loader.load(source)
        with self.assertRaises(DiagnosticError) as unknown:
            engine.validate_parameters(loaded)
        self.assertEqual(unknown.exception.field, 'docx.custom-option')

        @renderer.layout('Div.dynamic', docx_keys=('custom-option',))
        def dynamic(ctx):
            self.fail('unmatched layout called')

        engine.register(dynamic)
        engine.validate_parameters(loaded)
        engine._parse_document(engine.entry)
        with self.assertRaises(DiagnosticError) as unmatched:
            render_docx(source, engine=engine)
        self.assertEqual(unmatched.exception.field, 'docx.custom-option')
        self.source('docx: {reference-doc: missing.docx}')
        with self.assertWarnsRegex(UserWarning, 'resource_missing.*missing.docx'):
            parse(source)
        with self.assertRaisesRegex(ValueError, 'file does not exist'):
            render_docx(source)

    def test_replacing_a_root_layout_also_replaces_its_parameter_policy(self):
        source = self.source('docx: {page-numbering: custom}')
        engine = WorkspaceEngine(self.root, source)
        loaded = engine.parameter_loader.load(source)
        with self.assertRaises(DiagnosticError):
            engine.validate_parameters(loaded)

        events = []

        @renderer.layout('Div.card', key='page.defaults')
        def local(ctx):
            self.fail('a local selector cannot replace the root layout')

        @renderer.layout('Document', key='page.defaults', docx_keys=('page-numbering',))
        def replacement(ctx):
            events.append(ctx.docx['page-numbering'])

        def policy(classes, params, path):
            events.append(params['docx']['page-numbering'])

        engine.register(local)
        with self.assertRaisesRegex(ValueError, 'root_layout'):
            engine.register_parameter_check(policy, root_layout=local)
        with self.assertRaises(DiagnosticError):
            engine.validate_parameters(loaded)
        engine.register(replacement)
        engine.register_parameter_check(policy, root_layout=replacement)
        engine.validate_parameters(loaded)
        engine._parse_document(engine.entry)
        self.assertEqual(events, ['custom', 'custom'])
        render_docx(source, engine=engine)
        self.assertEqual(events, ['custom'] * 4)

    def test_default_page_validation_belongs_to_the_builtin_not_the_core(self):
        @renderer.layout(':root', docx_keys=('page-numbering',))
        def custom(ctx):
            self.fail('static check called a layout')

        loaded = ParameterLoader().load(self.source('docx: {page-numbering: custom}'))
        RenderPipeline(custom).validate_parameters(loaded)
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine().validate_parameters(loaded)
        self.assertEqual(caught.exception.field, 'docx.page-numbering')
