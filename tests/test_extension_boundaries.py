"""Extension contracts shared by the core, workspace checks and CLI diagnostics."""
from contextlib import redirect_stderr, redirect_stdout
from functools import lru_cache, partial
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import warnings
from zipfile import ZipFile

from lxml import etree

from typeast import (
    DiagnosticError, RenderEngine, RenderPipeline, Template, hook, input_provider, nodes, parser,
    render_docx, renderer, toolkit,
)
from typeast.builtins import parse_markdown
from typeast.workspace import WorkspaceEngine, parse, inspect_pipeline
from typeast.workspace.cli import main


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.write('pyproject.toml', '[tool.typeast]\n')
        self.entry = self.write('main.md', 'Body')

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')
        return path

    def query_error(self, *args):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            main([*args, '--json'])
        self.assertEqual(caught.exception.code, 1)
        response = json.loads(out.getvalue())
        self.assertFalse(response['ok'])
        error, = response['diagnostics']
        return error

    def test_native_callables_run_as_parser_and_all_renderer_stages(self):
        # These stdlib callables exercise the compiled plugin contract without a compiler in CI.
        events = []

        @parser('native')
        @lru_cache(maxsize=0)
        def read(ctx):
            events.append('parse')
            return ctx.document([{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.template.body}]}])

        @renderer.transform('Para')
        @lru_cache(maxsize=0)
        def accent(ctx):
            events.append('transform')
            ctx.node['c'][0]['c'] = 'Changed'

        def record(stage, ctx):
            events.append(stage)

        write = partial(record, 'write')
        layout = partial(record, 'layout')
        self.assertIs(renderer.write('Para', name='mark')(write), write)
        self.assertIs(renderer.layout(':root', name='page')(layout), layout)
        engine = RenderPipeline(read, accent, write, layout)
        self.assertIs(engine.parsers['native'], read)
        self.assertEqual([rule.identifier for rule in engine.rules],
                         ['transform::accent', 'write::mark', 'layout::page'])
        with ZipFile(BytesIO(render_docx(self.entry, engine=engine))) as doc:
            self.assertIn(b'Changed', doc.read('word/document.xml'))
        self.assertEqual(events, ['parse', 'transform', 'write', 'layout'])

    def test_native_declarations_require_a_writable_callable_and_a_single_role(self):
        for decorate in (parser('reader'), renderer.transform('Para', name='label'),
                         hook.post_parse('check'), input_provider('edition')):
            with self.subTest(decorate=decorate):
                with self.assertRaisesRegex(ValueError, 'callable'):
                    decorate(object())
                with self.assertRaisesRegex(ValueError, 'writable'):
                    decorate(len)
                callback = partial(str)
                self.assertIs(decorate(callback), callback)
                with self.assertRaisesRegex(ValueError, 'already'):
                    renderer.write('Para', name='other')(callback)

        unnamed = partial(str)
        with self.assertRaisesRegex(ValueError, 'name='):
            renderer.layout(':root')(unnamed)
        self.assertIs(renderer.layout(':root', name='page')(unnamed), unnamed)

    def test_equal_callable_instances_are_distinct_rules_and_layout_owners(self):
        class Callback:
            def __call__(self, ctx):
                pass

            def __eq__(self, other):
                return isinstance(other, Callback)

        first = renderer.layout(':root', name='first')(Callback())
        second = renderer.layout(':root', name='second')(Callback())
        engine = RenderPipeline(first, first, second)
        self.assertEqual([rule.identifier for rule in engine.rules], ['layout::first', 'layout::second'])
        other = renderer.layout(':root', name='first')(Callback())
        with self.assertRaisesRegex(ValueError, 'registered layout'):
            engine.register_parameter_check(lambda *args: None, root_layout=other)
        with self.assertRaises(DiagnosticError) as error:
            engine.register(other)
        self.assertEqual(error.exception.code, 'duplicate_rule')

    def test_bound_native_method_is_idempotent_only_for_the_same_instance(self):
        class Plugin:
            @renderer.layout(':root')
            @lru_cache(maxsize=0)
            def page(self, ctx):
                pass

        plugin = Plugin()
        engine = RenderPipeline(plugin.page, plugin.page)
        self.assertEqual(len(engine.rules), 1)
        engine.register_parameter_check(lambda *args: None, root_layout=plugin.page)
        with self.assertRaises(DiagnosticError) as error:
            engine.register(Plugin().page)
        self.assertEqual(error.exception.code, 'duplicate_rule')

    def test_incomplete_native_declaration_leaves_no_marker(self):
        class Restricted:
            __slots__ = ('__typeast_extension__',)

            def __call__(self, ctx):
                pass

        callback = Restricted()
        with self.assertRaisesRegex(ValueError, 'writable'):
            parser('reader')(callback)
        self.assertFalse(hasattr(callback, '__typeast_extension__'))

    def test_layout_attributes_and_docx_bookmarks_survive_dispatch(self):
        self.write('part.md', '---\nclasses: [page-layout, section]\n---\n[leaf](leaf.md){.compose}')
        self.write('leaf.md', '# Heading\n\nBody')
        for content in ('::: {#part .chapter .page-layout .section lang="en"}\n\n# Heading\n\n:::',
                        '[part](part.md){.compose #part}'):
            with self.subTest(content=content):
                self.write('main.md', '[Go](#part)\n\n' + content)
                engine = RenderEngine()
                before = engine.parse(self.entry)['blocks']
                after = engine.render(self.entry)['blocks']
                attr, = [a for a, _ in nodes(before, 'Div') if a[0] == 'part']
                kept, = [a for a, _ in nodes(after, 'Div') if a[0] == 'part']
                self.assertEqual(kept, attr)
                self.assertFalse(list(nodes(after, 'CodeBlock')))
                with ZipFile(BytesIO(render_docx(self.entry))) as doc:
                    xml = etree.fromstring(doc.read('word/document.xml'))
                self.assertIn('part', xml.xpath('//w:hyperlink/@w:anchor', namespaces=xml.nsmap))
                self.assertEqual(xml.xpath('//w:bookmarkStart/@w:name', namespaces=xml.nsmap).count('part'), 1)

    def test_pandoc_title_survives_assembly_and_docx(self):
        self.write('leaf.md', '% Local title\n% Local author\n\nBody')
        for body in ('Body', '[leaf](leaf.md){.compose}'):
            with self.subTest(body=body):
                self.write('main.md', '% A *book*\n% Writer\n\n' + body)
                engine = RenderEngine()
                for build in (engine.parse, engine.render):
                    tree = build(self.entry)
                    self.assertEqual(tree['meta']['title']['c'][-1]['t'], 'Emph')
                    self.assertEqual(tree['meta']['author']['c'][0]['c'][0]['c'], 'Writer')
                    self.assertNotIn('%', list(nodes(tree['blocks'], 'Str')))
                with ZipFile(BytesIO(render_docx(self.entry))) as doc:
                    xml = etree.fromstring(doc.read('docProps/core.xml'))
                    self.assertEqual(xml.xpath('//dc:creator/text()', namespaces=xml.nsmap), ['Writer'])
                    self.assertEqual(xml.xpath('//dc:title/text()', namespaces=xml.nsmap), ['A book'])

    def test_parser_metadata_is_lowest_priority_and_hook_edits_win(self):
        observed = []

        @parser('extract')
        def extract(ctx):
            tree = parse_markdown('% *Document*\n% Writer\n\nBody', self.root)
            tree['meta']['info'] = {'t': 'MetaMap', 'c': {
                key: {'t': 'MetaString', 'c': 'parser'} for key in ('a', 'b', 'c', 'd', 'e')}}
            tree['meta']['abstract'] = {'t': 'MetaBlocks', 'c': tree['blocks']}
            return tree

        @hook.post_parse('review')
        def review(ctx):
            observed.append((ctx.meta['title'], ctx.meta['info'], ctx.meta['author']))
            ctx.ast['meta']['title'] = 'Edited'
            del ctx.ast['meta']['author']

        self.write('pyproject.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n')
        self.write('defaults.yml', 'info: {b: defaults, c: defaults}\n')
        self.write('main.md', '---\nparser: extract\nbuild: {profile: paper, post-parse: [review]}\n'
                   'info: {c: entry, d: entry}\nprofiles: {paper: {info: {d: profile, e: profile}}}\n---\nBody')
        engine = WorkspaceEngine(self.root, self.entry)
        engine.register(extract, review)
        parsed = engine.parse(self.entry)
        self.assertEqual(parsed['meta']['title']['c'][0]['t'], 'Emph')
        tree = engine.render(self.entry, overrides={'info': {'e': 'runtime'}})
        self.assertEqual(observed, [('Document', dict(a='parser', b='defaults', c='entry', d='profile',
                                                     e='runtime'), ['Writer'])])
        self.assertEqual(tree['meta']['title'], {'t': 'MetaString', 'c': 'Edited'})
        self.assertNotIn('author', tree['meta'])
        self.assertEqual(tree['meta']['abstract']['t'], 'MetaBlocks')
        self.write('main.md', '---\ntitle: Document\n---\nBody')
        self.assertEqual(engine.render(self.entry)['meta']['title']['t'], 'MetaString')

    def test_parser_child_metadata_stays_local(self):
        seen = []

        @parser('extract')
        def extract(ctx):
            return parse_markdown('% *Child*\n\nBody', self.root)

        @renderer.transform('.note', name='note', when='leave')
        def note(ctx):
            seen.append(ctx.meta['title'])
            return None

        self.write('main.md', '---\ntitle: Parent\n---\n[leaf](leaf.md){.compose}')
        self.write('leaf.md', '---\nparser: extract\nclasses: [note]\n---\nBody')
        tree = RenderEngine(extract, note).render(self.entry)
        self.assertEqual(seen, ['Child'])
        self.assertEqual(tree['meta']['title']['c'], 'Parent')

    def test_invalid_ast_is_attributed_to_the_callback_before_the_next_consumer(self):
        for stage, decorator in [('post-parse', hook.post_parse), ('pre-render', hook.pre_render)]:
            for kind, value, field in [
                    ('blocks', ['bad'], 'blocks[0]'), ('blocks', None, 'blocks'),
                    ('blocks', [{'t': 'Invalid'}], 'blocks[0].t'),
                    ('blocks', [{'t': 'Div', 'c': [[], []]}], 'blocks[0].c[0]'),
                    ('blocks', [{'t': 'Para', 'c': [{'t': 'Image', 'c': []}]}], 'blocks[0].c[0].c'),
                    ('meta', [], 'meta'), ('pandoc-api-version', [True, 23], 'pandoc-api-version')]:
                with self.subTest(stage=stage, field=field):
                    @decorator('broken')
                    def broken(ctx):
                        if value is None:
                            del ctx.ast[kind]
                        else:
                            ctx.ast[kind] = value

                    self.write('main.md', f'---\nbuild: {{{stage}: [broken]}}\n---\nBody')
                    engine = WorkspaceEngine(self.root, self.entry)
                    engine.register(broken)
                    with self.assertRaises(DiagnosticError) as caught:
                        if stage == 'post-parse':
                            engine._parse_document(engine.entry)
                        else:
                            engine.render(self.entry)
                    error = caught.exception
                    self.assertEqual((error.code, error.stage, error.extension, error.field),
                                     ('invalid_ast', stage, 'broken', field))
                    self.assertEqual(error.path, str(self.entry))
                    self.assertEqual(engine.trace.hooks[stage][0]['broken']['status'], 'failed')
                    self.assertFalse(engine.trace.rules)

    def test_parser_result_and_structural_configuration_are_checked_at_source(self):
        @parser('broken')
        def broken(ctx):
            doc = {'blocks': [], 'meta': {}, 'pandoc-api-version': [1, 23]}
            change(ctx, doc)
            return doc

        self.write('main.md', '---\nparser: broken\n---\nText')
        for change, code, field in [
                (lambda ctx, d: d.pop('meta'), 'invalid_parser_result', 'meta'),
                (lambda ctx, d: d.update(meta=1), 'invalid_parser_result', 'meta'),
                (lambda ctx, d: d.update(meta={'title': 42}), 'invalid_parser_result', 'meta.title'),
                (lambda ctx, d: d.update(meta={'build': {'t': 'MetaMap', 'c': {}}}),
                 'frozen_entry_config', 'meta.build'),
                (lambda ctx, d: d.update(meta={'classes': {'t': 'MetaList', 'c': []}}), 'frozen_entry_config', 'meta.classes'),
                (lambda ctx, d: setattr(ctx.template, 'parser', 'oops'), 'frozen_entry_config', 'parser')]:
            with self.subTest(field=field):
                with self.assertRaises(DiagnosticError) as caught:
                    RenderEngine(broken).parse(self.entry)
                error = caught.exception
                self.assertEqual((error.code, error.field, error.stage, error.extension),
                                 (code, field, 'parser', 'broken'))

    def test_cli_parse_and_inspect_return_the_same_diagnostic(self):
        self.write('pyproject.toml', '[tool.typeast]\nplugins=[{factory="local::Plugin",path="src"}]\n')
        self.write('src/local/__init__.py', '''from typeast import hook

@hook.post_parse("broken")
def broken(ctx):
    ctx.ast["blocks"] = ["bad"]

class Plugin:
    def __init__(self, root, options):
        pass
    def install(self, engine):
        engine.register(broken)
''')
        self.write('main.md', '---\nbuild: {post-parse: [broken]}\n---\nBody')
        failure = self.query_error('parse', str(self.entry))
        self.assertEqual(self.query_error('inspect', 'pipeline', str(self.entry)), failure)
        self.assertEqual(failure['path'], str(self.entry))
        self.assertEqual(failure['field'], 'blocks[0]')
        self.assertEqual(failure['stage'], 'post-parse')
        self.assertEqual(failure['extension'], 'broken')
        self.assertEqual(failure['code'], 'invalid_ast')
        self.assertTrue(failure['hint'])

    def test_nested_callback_errors_keep_the_innermost_source_and_cause(self):
        @parser('outer')
        def outer(ctx):
            return ctx.parse(ctx.load_template('leaf.md'))

        @parser('inner')
        def inner(ctx):
            raise KeyError('label')

        self.write('main.md', '---\nparser: outer\n---\nBody')
        leaf = self.write('leaf.md', '---\nparser: inner\n---\nBody')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(outer, inner).render(self.entry)
        error = caught.exception
        self.assertIsInstance(error.__cause__, KeyError)
        self.assertEqual((error.stage, error.extension, error.path), ('parser', 'inner', str(leaf)))
        self.assertIn('inner', str(error))

    def test_transform_result_has_a_precise_block_path(self):
        @renderer.transform('.broken', name='broken', when='leave')
        def broken(ctx):
            return [{'t': 'BlockQuote', 'c': [None]}]

        self.write('main.md', '---\nclasses: [broken]\n---\nBody')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(broken).render(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.extension, error.code, error.field),
                         ('transform', 'transform::broken', 'invalid_transform_result', 'blocks[0].c[0]'))

    def test_explicit_namespaces_require_an_owner_before_callbacks_but_presets_can_be_shared(self):
        @hook.pre_parse('observe')
        def observe(ctx):
            seen.append(ctx.template.path)
            return ctx.template

        seen = []
        self.write('main.md', '---\nparams:\n  transform: {not-installed: {label: test}}\n---\nText')
        parse(self.entry)
        engine = RenderEngine(observe)
        for kind in ('parser', 'transform', 'write', 'layout', 'hook'):
            field = f'params.{kind}.not-installed'
            with self.subTest(kind=kind):
                options = {'params': {kind: {'not-installed': {'label': 'a'}}}}
                for command in (parse, inspect_pipeline):
                    with self.assertRaises(DiagnosticError) as caught:
                        command(self.entry, overrides=options)
                    self.assertEqual((caught.exception.code, caught.exception.field), (f'unknown_{kind}', field))
                diagnostic = self.query_error('parse', str(self.entry), '--set', f'{field}.label=a')
                self.assertEqual((diagnostic['code'], diagnostic['field']), (f'unknown_{kind}', field))
                with self.assertRaises(DiagnosticError):
                    engine.render(self.entry, overrides={**options, 'build': {'pre-parse': ['observe']}})
        self.assertEqual(seen, [])
        parse(self.entry, overrides={'params': {'layout': {'page-layout': {'header': {'text': 'Example'}}}}})

    def test_composed_yaml_metadata_does_not_cross_template_boundaries(self):
        seen = []

        @renderer.transform('.chapter', name='chapter', when='leave')
        def chapter(ctx):
            seen.append((ctx.meta['lang'], ctx.meta['title']))
            return None

        self.write('main.md', '% *Book*\n  title\n% Writer\n\nIntro\n\n---\nlang: en\n---\n\n'
                   '[A](a.md){.compose}\n\n[B](a.md){.compose}\n\n[ref]: https://example.org\n')
        self.write('a.md', '---\nclasses: [chapter]\n---\n% Local\n\n[ref]\n\n---\nlang: fr\n---\n')
        tree = RenderEngine(chapter).render(self.entry)
        self.assertEqual(seen, [('fr', 'Local'), ('fr', 'Local')])
        self.assertEqual(tree['meta']['lang']['c'][0]['c'], 'en')
        self.assertEqual(tree['meta']['title']['c'][0]['t'], 'Emph')
        self.assertEqual([link[2][0] for link in nodes(tree['blocks'], 'Link')], ['https://example.org'] * 2)

    def test_explicit_values_win_even_when_false_empty_or_same_plain_text(self):
        @parser('extract')
        def extract(ctx):
            text = {'t': 'MetaInlines', 'c': [{'t': 'Emph', 'c': [{'t': 'Str', 'c': 'Title'}]}]}
            fields = {key: text for key in ('title', 'subtitle', 'enabled', 'count', 'other')}
            fields['author'] = {'t': 'MetaList', 'c': [text]}
            fields['info'] = {'t': 'MetaMap', 'c': {'caption': text, 'omit': text}}
            return {'pandoc-api-version': [1, 23], 'meta': fields, 'blocks': []}

        self.write('main.md', '---\nparser: extract\ntitle: Title\nsubtitle: null\nauthor: []\n'
                   'enabled: false\ncount: 0\nother: ""\ninfo: {omit: null}\n---\n')
        meta = RenderEngine(extract).render(self.entry)['meta']
        self.assertEqual(meta['title'], {'t': 'MetaString', 'c': 'Title'})
        self.assertEqual(meta['subtitle']['c'], '')
        self.assertEqual(meta['author']['c'], [])
        self.assertEqual(meta['enabled'], {'t': 'MetaBool', 'c': False})
        self.assertEqual(meta['count']['c'], '0')
        self.assertEqual(meta['other']['c'], '')
        self.assertEqual(meta['info']['c']['omit']['c'], '')
        self.assertEqual(meta['info']['c']['caption']['c'][0]['t'], 'Emph')

    def test_invalid_nested_blocks_do_not_reach_pandoc(self):
        @hook.post_parse('break-table')
        def break_table(ctx):
            table, = nodes(ctx.ast['blocks'], 'Table')
            table[4][0][3][0][1][0][4].append('oops')

        self.write('main.md', '---\nbuild: {post-parse: [break-table]}\n---\n'
                   '| A | B |\n|---|---|\n| X | Y |\n')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(break_table).render(self.entry)
        self.assertEqual(caught.exception.field, 'blocks[0].c[4][0][3][0][1][0][4][1]')
        self.assertEqual(caught.exception.extension, 'break-table')

    def test_ast_hooks_edit_the_document_in_place(self):
        @hook.post_parse('replace')
        def replace(ctx):
            ctx.ast = {}

        @hook.post_parse('return')
        def return_ast(ctx):
            return ctx.ast

        for name in ('replace', 'return'):
            self.write('main.md', f'---\nbuild: {{post-parse: [{name}]}}\n---\nText')
            with self.subTest(name=name):
                with self.assertRaises(DiagnosticError) as caught:
                    RenderEngine(replace, return_ast).render(self.entry)
                self.assertEqual((caught.exception.code, caught.exception.extension), ('invalid_ast', name))

    def test_selected_explicit_profile_targets_are_validated(self):
        options = {'profiles': {'paper': {'params': {'layout': {'undefined': {'number': 1}}}}}}
        parse(self.entry, overrides=options)
        with self.assertRaises(DiagnosticError) as caught:
            parse(self.entry, profile='paper', overrides=options)
        self.assertEqual(caught.exception.field, 'params.layout.undefined')
        options['profiles']['paper']['params'] = None
        options['params'] = {'layout': {'page-layout': {}}}
        with self.assertRaises(DiagnosticError) as caught:
            parse(self.entry, profile='paper', overrides=options)
        self.assertEqual(caught.exception.code, 'invalid_params')

    def test_configuration_errors_belong_to_the_writer(self):
        @hook.pre_parse('start')
        def start(ctx):
            if stage == 'pre-parse':
                ctx.template.params['params'] = {'layout': {'bad': None}}
            return ctx.template

        @parser('extract')
        def extract(ctx):
            if stage == 'parser':
                ctx.template.params['params'] = {'layout': {'bad': None}}
            return parse_markdown(ctx.template.body, self.root)

        self.write('main.md', '---\nparser: extract\nbuild: {pre-parse: [start]}\n---\nBody')
        for stage, name in [('pre-parse', 'start'), ('parser', 'extract')]:
            engine = RenderEngine(start, extract)
            with self.assertRaises(DiagnosticError) as caught:
                engine.render(self.entry)
            error = caught.exception
            self.assertEqual((error.stage, error.extension, error.field), (stage, name, 'params.layout.bad'))
            record = engine.trace.parsers if stage == 'parser' else engine.trace.hooks[stage]
            self.assertEqual(record[0][name]['status'], 'failed')

    def test_callback_exceptions_have_a_cause_and_an_owner(self):
        @hook.post_parse('broken')
        def broken(ctx):
            raise cause

        self.write('main.md', '---\nbuild: {post-parse: [broken]}\n---\nText')
        for cause, code in [(FileNotFoundError('sample'), 'io_error'), (ZeroDivisionError(), 'extension_failed')]:
            with self.assertRaises(DiagnosticError) as caught:
                RenderEngine(broken).render(self.entry)
            error = caught.exception
            self.assertEqual((error.code, error.stage, error.extension), (code, 'post-parse', 'broken'))
            self.assertIs(error.__cause__, cause)

    def test_unused_binding_warnings_wait_for_pre_render_and_reset_between_runs(self):
        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            return None

        @hook.pre_render('add-layout')
        def add_layout(ctx):
            ctx.ast['blocks'] = [dict(t='Div', c=[['', ['page-layout'], []], ctx.ast['blocks']])]

        messages = []
        engine = RenderEngine(card, add_layout, progress=messages.append)
        overrides = {'params': {'transform': {'card': {'label': 'A'}},
                                'layout': {'page-layout': {'header': {'text': 'Example'}}}}}
        self.write('main.md', '---\nbuild: {pre-render: [add-layout]}\n---\nText')
        engine.render(self.entry, overrides=overrides)
        self.assertEqual(len([s for s in messages if 'params.transform.card' in s]), 1)
        self.assertFalse(any('params.layout.page-layout' in s for s in messages))
        messages.clear()
        self.write('main.md', '---\nparams: {transform: {card: {label: preset}}}\n---\nText')
        engine.render(self.entry)
        self.assertFalse(any('params.transform.card' in s for s in messages))
        engine.render(self.entry, overrides=overrides)
        self.assertEqual(len([s for s in messages if 'params.layout.page-layout' in s]), 1)

    def test_entry_title_uses_joint_notes_and_relative_link_definitions(self):
        self.write('main.md', '% [Book][guide][^n]\n% Writer\n\n[part](chapters/part.md){.compose}')
        for extra in ('', '---\ntitle: Chapter\n---\n\n'):
            with self.subTest(extra=extra):
                self.write('chapters/part.md', '% Child\n\nText\n\n' + extra +
                           '[guide]: guide.pdf\n\n[^n]: Note text\n')
                tree = RenderEngine().render(self.entry)
                title = tree['meta']['title']
                link, = nodes(title, 'Link')
                self.assertEqual(link[2][0], 'chapters/guide.pdf')
                note, = nodes(title, 'Note')
                self.assertIn('Note', list(nodes(note, 'Str')))

    def test_child_yaml_cannot_replace_an_entry_title_or_schedule_a_build(self):
        self.write('main.md', '% *Book*\n\n[part](part.md){.compose}')
        self.write('part.md', 'Chapter\n\n---\ntitle: Chapter\nlocal: only\n---\n\nText')
        tree = RenderEngine().parse(self.entry)
        self.assertEqual(tree['meta']['title']['c'][0]['t'], 'Emph')
        self.assertNotIn('local', tree['meta'])
        leaf = self.write('part.md', 'Chapter\n\n---\nbuild: {post-parse: [other]}\n---\n\nText')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine().parse(self.entry)
        self.assertEqual(caught.exception.code, 'frozen_entry_config')
        self.assertEqual(caught.exception.path, str(leaf))

    def test_defer_rejects_wrapped_coroutines_generators_and_async_generators(self):
        async def later():
            self.fail('Must not schedule the coroutine')

        async def astream():
            yield 1

        def stream():
            yield 1

        @renderer.transform('Para', name='late')
        def late(ctx):
            ctx.defer(lambda: task())
            ctx.defer(lambda: self.fail('Must stop at the first invalid result'))

        for task in (later, stream, astream):
            with self.subTest(callback=task.__name__), warnings.catch_warnings(record=True) as seen:
                warnings.simplefilter('always', RuntimeWarning)
                engine = RenderEngine(late)
                with self.assertRaisesRegex(DiagnosticError, 'synchronously') as error:
                    engine.render(self.entry)
                failure = error.exception
                self.assertEqual((failure.stage, failure.extension, failure.origin['node']),
                                 ('defer', 'transform::late', 'Para'))
                self.assertEqual(engine.trace.rules[0]['deferred']['status'], 'failed')
                self.assertFalse([w for w in seen if issubclass(w.category, RuntimeWarning)])

    def test_synchronous_callbacks_can_still_consume_iterables_and_return_counts(self):
        calls = []

        @renderer.transform('Para')
        def transform(ctx):
            ctx.defer(lambda: 3)

        @renderer.layout(':root', writes=lambda options: (name for name in ['header.style']),
                         style_keys=lambda options: iter(()))
        def apply(ctx):
            calls.append(ctx.targets)

        engine = RenderEngine(transform, apply)
        engine.register_parameter_check(lambda *args: True)
        render_docx(self.entry, engine=engine)
        self.assertIn('header.style', calls[0])

    def test_layout_validator_must_run_synchronously(self):
        async def validate(options):
            self.fail('Must not schedule the validator')

        @renderer.layout(':root', name='invalid-layout', validate=validate)
        def apply(ctx):
            self.fail('Must not reach layout')

        with self.assertRaisesRegex(DiagnosticError, 'synchronously') as error:
            RenderEngine(apply).render(self.entry)
        self.assertEqual((error.exception.stage, error.exception.extension),
                         ('layout', 'layout::invalid-layout'))

    def test_defer_failure_has_its_transform_child_path_and_failed_trace(self):
        @renderer.transform('.resolve', name='resolve', when='leave')
        def resolve(ctx):
            ctx.defer(lambda: {}['undefined'])
            ctx.defer(lambda: self.fail('callbacks after failure must not run'))
            return None

        child = self.write('part/chapter.md', '---\nclasses: [resolve]\n---\nText')
        self.write('main.md', '[Chapter](part/chapter.md){.compose}')
        engine = RenderEngine(resolve)
        with self.assertRaises(DiagnosticError) as caught:
            engine.render(self.entry)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension, error.path),
                         ('extension_failed', 'defer', 'transform::resolve', str(child)))
        self.assertIsInstance(error.__cause__, KeyError)
        record = engine.trace.rules[0]
        self.assertEqual(error.origin, dict(identifier='transform::resolve',
                                            stage='transform', name='resolve', plugin='python',
                                            selector='.resolve', node='Div', index=record['index'], id=''))
        self.assertEqual(record['status'], 'failed')
        self.assertEqual(record['deferred']['status'], 'failed')
        self.assertIn('undefined', record['deferred']['error'])
        self.write('main.md', 'Second run')
        engine.render(self.entry)
        self.assertNotIn('deferred', engine.trace.rules[0])

    def test_defer_revalidates_the_final_tree_before_json_or_docx(self):
        @renderer.transform('.broken', name='broken', when='leave')
        def broken(ctx):
            ctx.defer(lambda: ctx.node['c'][1][0].clear())
            return None

        self.write('main.md', '---\nclasses: [broken]\n---\nBody')
        engine = RenderEngine(broken)
        for action in (engine.render, lambda source: render_docx(source, engine=engine)):
            with self.subTest(action=action):
                with self.assertRaises(DiagnosticError) as caught:
                    action(self.entry)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension, error.field),
                                 ('invalid_ast', 'defer', 'transform::broken', 'blocks[0].c[1][0].t'))
                self.assertEqual((error.origin['stage'], error.origin['name']), ('transform', 'broken'))
                self.assertEqual(error.origin['index'], engine.trace.rules[0]['index'])
                self.assertEqual(engine.trace.rules[0]['status'], 'failed')

    def test_defer_runs_in_registration_order_and_validates_only_after_the_queue(self):
        calls = []

        @renderer.transform('.child', name='child', when='leave')
        def child(ctx):
            node = ctx.node['c'][1][0]
            ctx.defer(lambda: calls.append('child'))
            ctx.defer(lambda: node.clear())
            return None

        @renderer.transform('.parent', name='parent', when='leave')
        def parent(ctx):
            def finish():
                calls.append('parent')
                ctx.node['c'][1][0].update(t='Para', c=[dict(t='Str', c='resolved')])
            ctx.defer(finish)
            return None

        self.write('main.md', '---\nclasses: [parent]\n---\n::: {.child}\nBody\n:::')
        engine = RenderEngine(child, parent)
        tree = engine.render(self.entry)
        self.assertEqual(list(nodes(tree, 'Str')), ['resolved'])
        self.assertEqual(calls, ['child', 'parent'])
        record = engine.trace.rules[1]
        self.assertEqual(record['deferred']['status'], 'completed')
        self.assertEqual(engine.trace.rules[0]['deferred']['count'], 2)

    def test_defer_cannot_schedule_more_callbacks_while_draining(self):
        @renderer.transform('.recursive', name='recursive', when='leave')
        def recursive(ctx):
            ctx.defer(lambda: ctx.defer(lambda: None))
            return None

        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(recursive).render(self.entry, overrides={'classes': ['recursive']})
        self.assertEqual((caught.exception.stage, caught.exception.extension), ('defer', 'transform::recursive'))

    def test_bare_pipeline_needs_only_a_parser_and_uses_explicit_selectors(self):
        @parser('source')
        def source(ctx):
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @renderer.transform('.prose', name='prose', when='leave')
        def prose(ctx):
            return None

        @renderer.transform('.aside', name='aside', when='leave')
        def aside(ctx):
            return None

        @renderer.layout('.frame', name='frame')
        def frame(ctx):
            pass

        self.write('main.md', '::: {.frame}\nLead\n\nBody\n\nEnd\n:::')
        engine = RenderPipeline(source, prose, frame)
        self.assertEqual([*nodes(engine.render(self.entry), 'Str')], ['Lead', 'Body', 'End'])
        self.assertEqual(engine.trace.rules, [])
        self.assertNotIn('renderer', engine.parse(self.entry)['meta'])
        self.assertTrue(render_docx(self.entry, engine=engine).startswith(b'PK'))

        engine = RenderPipeline(source, aside, prose, frame, default_parser='source')
        engine.render(self.entry, overrides={'classes': ['aside', 'prose']})
        self.assertEqual([r['name'] for r in engine.trace.rules], ['aside', 'prose'])
        self.assertEqual(engine.parse(self.entry, overrides={'classes': ['aside']})['blocks'][0]['c'][0][1], ['aside'])
        with self.assertRaises(TypeError):
            RenderPipeline(source, default_renderer='prose')

    def test_image_contract_does_not_depend_on_transform_name(self):
        @parser('text')
        def text(ctx):
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        for name in ('markdown', 'ordinary'):
            with self.subTest(name=name):
                @renderer.transform('Image', name=name)
                def show(ctx):
                    target, = nodes(ctx.node, 'Image')
                    self.assertEqual(target[2][0], toolkit.image_target(self.root / 'my fig.png') + '?v=1#detail')
                    return None

                @renderer.transform('Image', name=name)
                def broken(ctx):
                    image, = nodes(ctx.node, 'Image')
                    image[2][0] = 'unresolved.png'
                    return None

                self.write('main.md', 'Text ![Alt](my%20fig.png?v=1#detail)')
                engine = RenderPipeline(text, show)
                self.assertEqual(next(nodes(engine.parse(self.entry), 'Image'))[2][0], 'my%20fig.png?v=1#detail')
                engine.render(self.entry)
                with self.assertRaisesRegex(DiagnosticError, 'relative image') as caught:
                    RenderPipeline(text, broken).render(self.entry)
                self.assertEqual(caught.exception.extension, f'transform::{name}')
                self.assertIn('toolkit.image_target(toolkit.resource_path(', caught.exception.hint)

    def test_layout_declaration_errors_identify_the_layout_even_during_a_hook(self):
        def fail(params):
            raise ZeroDivisionError('bad setting')

        @hook.post_parse('attach')
        def attach(ctx):
            ctx.ast['blocks'] = [dict(t='Div', c=[['', ['frame'], []], ctx.ast['blocks']])]

        for option in ('writes', 'validate', 'style_keys'):
            @renderer.layout('.frame', name='frame', **{option: fail})
            def frame(ctx):
                pass

            for params in ('classes: [frame]', 'build: {post-parse: [attach]}'):
                self.write('main.md', f'---\n{params}\n---\nBody')
                with self.subTest(option=option, params=params):
                    with self.assertRaises(DiagnosticError) as caught:
                        RenderEngine(frame, attach).render(self.entry)
                    error = caught.exception
                    self.assertEqual((error.code, error.stage, error.extension, error.path),
                                     ('extension_failed', 'layout', 'layout::frame', str(self.entry)))
                    self.assertIsInstance(error.__cause__, ZeroDivisionError)

    def test_nodes_yields_one_value_per_tag_including_nodes_without_content(self):
        tree = parse_markdown('One two three\nline\n\n---\n', self.root)
        self.assertEqual(list(nodes(tree, 'Space')), [None, None])
        self.assertEqual(list(nodes(tree, 'SoftBreak')), [None])
        self.assertEqual(list(nodes(tree, 'HorizontalRule')), [None])
        self.assertEqual(list(nodes(tree, 'Str')), ['One', 'two', 'three', 'line'])
        self.assertEqual(list(nodes(tree, 'Image')), [])

    def test_docx_embeds_composed_image_with_unicode_spaces_and_fragment_character(self):
        from docx import Document
        from PIL import Image

        child = self.write('章节 1/part.md', '![Title](fig%20%231.png)\n')
        image = child.parent / 'fig #1.png'
        Image.new('RGB', (10, 10), 'red').save(image)
        self.write('main.md', '[Chapter](章节%201/part.md){.compose}\n')
        target, = nodes(RenderEngine().render(self.entry), 'Image')
        self.assertEqual(target[2][0], toolkit.image_target(image))
        doc = Document(BytesIO(render_docx(self.entry)))
        self.assertEqual(len(doc.inline_shapes), 1)

    def test_layout_dynamic_error_is_named_in_inspection_json(self):
        self.write('pyproject.toml', '[tool.typeast]\nplugins = [{factory = "sample::plugin", path = "src"}]\n')
        self.write('src/sample/__init__.py', '''from typeast import renderer

@renderer.layout(".frame", name="frame", writes=lambda params: 1/0)
def frame(ctx): pass

class plugin:
    def __init__(self, root, options): pass
    def install(self, engine): engine.register(frame)
''')
        self.write('main.md', '---\nclasses: [frame]\n---\nText')
        self.assertEqual(parse(self.entry)['blocks'][0]['c'][0][1], ['frame'])
        error = self.query_error('inspect', 'pipeline', str(self.entry))
        self.assertEqual((error['stage'], error['extension'], error['code'], error['path']),
                         ('layout', 'layout::frame', 'extension_failed', str(self.entry)))

    def test_matches_do_not_depend_on_the_registration_batch(self):
        @parser('source')
        def source(ctx):
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @renderer.transform('.first', name='first', when='leave')
        def first(ctx):
            return None

        @renderer.transform('.second', name='second', when='leave')
        def second(ctx):
            return None

        self.write('main.md', '---\nclasses: [second]\n---\nText')
        for a, b in ((first, second), (second, first)):
            engine = RenderPipeline(source, a)
            engine.render(self.entry)
            self.assertEqual(len(engine.trace.rules), int(a is second))
            engine.register(b)
            engine.render(self.entry)
            self.assertEqual([r['name'] for r in engine.trace.rules], ['second'])

    def test_multiple_deferred_writers_do_not_blame_the_last_transform_for_a_bad_shared_node(self):
        @renderer.transform('.damage', name='damage', when='leave')
        def damage(ctx):
            ctx.defer(lambda: ctx.node['c'][1][0].clear())
            return None

        @renderer.transform('.observer', name='observer', when='leave')
        def observer(ctx):
            ctx.defer(lambda: None)
            return None

        self.write('main.md', '---\nclasses: [observer]\n---\n::: {.damage}\nBody\n:::')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(damage, observer).render(self.entry)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension, error.path),
                         ('invalid_ast', 'defer', None, str(self.entry)))
        self.assertNotIn('origin', error.as_dict())
        self.assertNotIn('None', str(error))

    def test_fresh_template_and_composed_layout_share_the_pipeline_defaults(self):
        from typeast.builtins import composable_markdown

        @hook.pre_parse('replace')
        def replace_source(ctx):
            return Template(ctx.template.path, ctx.template.params, '[Part](part.md){.compose}')

        @renderer.transform('.body', name='body', when='leave')
        def body(ctx):
            return None

        @renderer.layout('.frame', name='frame')
        def frame(ctx):
            pass

        self.write('main.md', '---\nbuild: {pre-parse: [replace]}\n---\nPlaceholder')
        self.write('part.md', 'Intro\n\n::: {.frame}\nInside\n:::\n\n[End](chapter.md){.compose}')
        self.write('chapter.md', 'End')
        @renderer.transform('.frame')
        def mark_frame(ctx):
            ctx.section.mark()

        engine = RenderPipeline(composable_markdown, body, frame, mark_frame, replace_source)
        tree = engine.render(self.entry)
        self.assertEqual(list(nodes(tree['blocks'], 'Str')), ['Intro', 'Inside', 'End'])
        self.assertEqual([part['classes'] for part in engine.parts], [[], [], []])
        self.assertEqual([r['name'] for r in engine.trace.rules], ['mark_frame'])
        ordinary = self.write('default.md', 'Text')
        self.assertEqual(inspect_pipeline(ordinary)['classes'], [])

    def test_deferred_image_target_uses_the_same_rule_as_transform_output(self):
        @renderer.transform('.delayed', name='delayed', when='leave')
        def delayed(ctx):
            image, = nodes(ctx.node, 'Image')
            def edit():
                image[2][0] = 'new.png'
            ctx.defer(edit)
            return None

        self.write('main.md', '---\nclasses: [delayed]\n---\nAn image ![Alt](original.png)')
        with self.assertRaisesRegex(DiagnosticError, 'new.png') as caught:
            RenderEngine(delayed).render(self.entry)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('invalid_ast', 'defer', 'transform::delayed'))
