"""Renderer aliases and ordered Markdown preprocessing regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast.builtins import assemble
from typeast import (RenderEngine, RendererContext, Template, edit_bindings, expanded_markdown, plain, post_parse,
                     parser, pre_parse, renderer, template_alias)
from typeast.workspace import WorkspaceEngine, configure_pandoc


class RendererPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
        return path

    def test_repeated_dynamic_template_ignores_local_build_without_mutating_original(self):
        params = {'build': {'post-parse': ['suffix']}}
        child = Template(Path('cached.md'), params, 'Body', 'markdown')

        @parser('repeat')
        def repeat(ctx):
            return assemble(ctx, [child, child])

        @post_parse('suffix')
        def suffix(ctx):
            with edit_bindings(ctx) as bindings:
                for _, _, blocks in bindings:
                    blocks[0]['c'].append({'t': 'Str', 'c': '!'})

        root = self.write('root.md', '---\nparser: repeat\n---\nUnused.')
        engine = RenderEngine(repeat, suffix)
        for _ in range(2):
            self.assertEqual([plain(b) for b in engine.render(root)['blocks']], ['Body', 'Body'])
        self.assertEqual(child.params, {'build': {'post-parse': ['suffix']}})

    def test_metadata_cannot_suppress_composition_or_the_entry_queue(self):
        self.write('defaults.yml', 'build: {post-parse: [blank-compact]}\n')
        self.write('leaf.md', '示 例')
        root = self.write('root.md', '---\ntypeast: {expanded: {profile: other}}\n---\n'
                          '[A](leaf.md){.compose}\n')
        engine = WorkspaceEngine(self.root, root, {'defaults': 'defaults.yml'})
        self.assertEqual(plain(engine.render(root)['blocks']), '示例')
        self.assertIsNone(engine.effective_profile)

    def test_exported_markdown_uses_current_workspace_defaults(self):
        root = self.write('root.md', '[A](leaf.md){.compose}\n')
        self.write('leaf.md', '示 例')
        target = self.root / 'copy.md'
        target.write_bytes(expanded_markdown(root, self.root))
        self.write('defaults.yml', 'build: {post-parse: [blank-compact]}\n')
        engine = WorkspaceEngine(self.root, target, {'defaults': 'defaults.yml'})
        self.assertEqual(plain(engine.render(target)['blocks']), '示例')
        self.assertEqual([*engine.trace.hooks], ['post-parse'])

    def test_export_preserves_pending_queue_and_accepts_a_workspace_profile(self):
        self.write('defaults.yml', 'profiles: {book: {build: {post-parse: [blank-compact], '
                   'output-subdir: test}}}\n')
        source = self.write('book.md', '[Leaf](leaf.md){.compose}\n')
        self.write('leaf.md', '示 例\n')

        def configured(path):
            engine = WorkspaceEngine(self.root, path, {'defaults': 'defaults.yml'})
            engine.build_profile = 'book'
            return engine

        copy_path = self.root / 'expanded.md'
        copy_path.write_bytes(expanded_markdown(source, self.root, engine=configured(source)))
        engine = configured(copy_path)
        self.assertEqual(plain(engine.render(copy_path)['blocks']), '示例')
        self.assertEqual(engine.output_subdir, Path('test'))
        self.assertEqual(len(engine.trace.hooks['post-parse']), 1)

    def test_each_renderer_receives_its_own_context(self):
        calls = []

        @renderer('node', section=True)
        def node(ctx: RendererContext):
            calls.append(ctx)
            return ctx.blocks

        @renderer('child')
        def child(ctx: RendererContext):
            calls.append(ctx)
            return ctx.blocks

        entry = self.write('nested.md', '---\nrenderer: node\n---\n::: {renderer="child"}\nBody\n:::\n')
        tree = RenderEngine(node, child).render(entry)
        self.assertEqual(plain(tree['blocks']), 'Body')
        self.assertEqual([type(ctx) for ctx in calls], [RendererContext, RendererContext])
        self.assertIsNot(calls[0], calls[1])
        self.assertIs(calls[0].state, calls[1].state)
        self.assertFalse(hasattr(calls[0], 'index'))
        self.assertFalse(hasattr(calls[0], 'context'))

    def test_nested_compose_expands_once_and_processes_whole_parts_in_order(self):
        events = []

        @renderer('leaf')
        class LeafRenderer:
            def render(self, ctx):
                events.append(('render', plain(ctx.meta['name']), hasattr(ctx, 'layout_groups')))
                return ctx.blocks

        def recorder(name):
            @pre_parse(name)
            def append(ctx):
                events.append((name, ctx.template.path.name))
                self.assertIn('[Nested](nested/inner.md)', ctx.template.body)
                return ctx.template
            return append

        steps = ['leaf-step', 'inner-step', 'outer-first', 'outer-last']
        root = self.write('root.md', """---
build:
  pre-parse: [outer-first, outer-last]
---

::: {layout="page-layout"}

[Nested](nested/inner.md){.compose}

[Other](last.md){.compose}

:::
""")
        self.write('nested/inner.md', '---\nbuild:\n  pre-parse: [inner-step]\n---\n'
                   '[A](alpha.md){.compose}\n\n[B](beta.md){.compose}\n')
        for path, label in (('nested/alpha.md', 'Alpha'), ('nested/beta.md', 'Beta'), ('last.md', 'Last')):
            self.write(path, f'---\nrenderer: leaf\nname: {label}\nbuild: {{pre-parse: [leaf-step]}}\n---\n{label}\n')

        config = {'plugins': []}
        engine = WorkspaceEngine(self.root, root, config)
        engine.register(LeafRenderer, *(recorder(name) for name in steps))
        document = engine.render(root)
        self.assertEqual([next(iter(r)) for r in engine.trace.hooks['pre-parse']],
                         ['outer-first', 'outer-last'])
        expected = ['Alpha', 'Beta', 'Last']
        self.assertEqual(engine.trace.parsers[0]['markdown']['report']['sources'], 3)
        self.assertEqual([plain(block) for block in document['blocks']], expected)
        self.assertEqual(events, [
            ('outer-first', 'root.md'),
            ('outer-last', 'root.md'),
            ('render', 'Alpha', False), ('render', 'Beta', False),
            ('render', 'Last', False),
        ])
        events.clear()
        copy_path = self.root / 'exported.md'
        copy_path.write_bytes(expanded_markdown(root, self.root, engine=engine))
        self.assertEqual([event[0] for event in events].count('outer-first'), 1)
        events.clear()
        direct = RenderEngine(LeafRenderer, *(recorder(name) for name in steps))
        self.assertEqual([plain(block) for block in direct.render(copy_path)['blocks']], expected)
        self.assertEqual([event[0] for event in events], ['render', 'render', 'render'])

    def test_custom_parser_can_assemble_generated_templates(self):
        @parser('make-child')
        def make_child(ctx):
            return assemble(ctx, [Template(Path('generated.md'), {}, 'Generated text.', 'markdown')])

        root = self.write('root.md', '---\nrenderer: book\n---\nUnused.')
        engine = RenderEngine(template_alias('book', parser='make-child'),
                              make_child)
        self.assertEqual([plain(block) for block in engine.render(root)['blocks']], ['Generated text.'])

    def test_bare_pipeline_does_not_assign_semantics_to_expand(self):
        from typeast.engine import RenderPipeline

        @renderer('markdown')
        def markdown(ctx):
            return ctx.blocks

        @pre_parse('expand')
        def replace_source(ctx):
            self.assertFalse(hasattr(ctx, 'expand'))
            self.assertFalse(hasattr(ctx, 'parts'))
            ctx.template.body = 'Local content.'
            return ctx.template

        source = self.write('custom.md', '---\nbuild: {pre-parse: [expand]}\n---\n[Absent](absent.md){.compose}')
        from typeast.builtins import markdown as parse_source
        document = RenderPipeline(parse_source, markdown, replace_source).render(source)
        self.assertEqual(plain(document['blocks']), 'Local content.')

    def test_source_hooks_feed_the_parser_in_order(self):
        from dataclasses import replace
        from typeast.engine import parse_markdown
        seen = []

        @pre_parse('select')
        def select(ctx):
            self.assertEqual(set(vars(ctx)), {'template', 'log', 'report', 'meta'})
            self.assertFalse(hasattr(ctx, 'params') or hasattr(ctx, 'inject'))
            return replace(ctx.template, body='Changed', parser='custom')

        @pre_parse('rewrite')
        def rewrite(ctx):
            ctx.template.body += ' twice'
            return ctx.template

        @parser('custom')
        def custom(ctx):
            seen.append(ctx.template.body)
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        root = self.write('source.md', '---\nbuild: {pre-parse: [select, rewrite]}\n---\nOriginal')
        tree = RenderEngine(select, rewrite, custom).render(root)
        self.assertEqual(seen, ['Changed twice'])
        self.assertEqual(plain(tree['blocks']), 'Changed twice')

    def test_invalid_parser_diagnoses_the_source_boundary(self):
        from typeast.engine.diagnostics import DiagnosticError

        @parser('custom')
        def invalid(ctx):
            return {'blocks': None}

        root = self.write('source.md', '---\nparser: custom\n---\nOriginal')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(invalid).render(root)
        self.assertEqual(caught.exception.code, 'invalid_parser_result')
        self.assertEqual(Path(caught.exception.path), root.resolve())

    def test_bound_renderer_keeps_its_plugin_instance(self):
        class Plugin:
            def __init__(self, prefix):
                self.prefix = prefix

            @renderer('bound')
            def render_note(self, ctx):
                ctx.blocks[0]['c'][0]['c'] = self.prefix + plain(ctx.blocks[0])
                return ctx.blocks

        source = self.write('note.md', '---\nrenderer: bound\n---\nText')
        engines = [RenderEngine(Plugin(prefix).render_note) for prefix in ('A', 'B')]
        self.assertEqual([plain(engine.render(source)['blocks']) for engine in engines], ['AText', 'BText'])

    def test_extension_file_registers_renderer_and_preprocessor(self):
        extension = self.write('extension.py', """from typeast import parser, pre_parse, renderer, template_alias
from typeast.engine import parse_markdown

alias = template_alias('from-file', renderer='file-renderer', parser='custom')

@renderer('file-renderer')
def render(ctx):
    return ctx.blocks

@pre_parse('external')
def prepare(ctx):
    ctx.template.body = 'Configured extension.'
    return ctx.template

@parser('custom')
def parse(ctx):
    return parse_markdown(ctx.template.body, ctx.template.path.parent)
""")
        root = self.write('external.md', '---\nrenderer: from-file\nbuild: {pre-parse: [external]}\n---\nUnused')
        engine = RenderEngine()
        engine.load_extensions(extension)
        self.assertEqual([plain(block) for block in engine.render(root)['blocks']], ['Configured extension.'])

    def test_resolves_profile_alias_after_merging_and_preserves_child_renderer(self):
        @renderer('uppercase')
        def uppercase(ctx):
            ctx.blocks[0]['c'][0]['c'] = plain(ctx.blocks[0]['c'][0]).upper()
            return ctx.blocks

        root = self.write('root.md', '---\ninclude: base.yml\n---\n[Child](child.md){.compose}\n')
        self.write('base.yml', 'renderer: markdown\nprofiles: {selected: {renderer: assembled}}\n')
        self.write('child.md', '---\nrenderer: uppercase\n---\nChild')
        engine = WorkspaceEngine(self.root, root, {})
        engine.register(template_alias('assembled', parser='markdown'), uppercase)
        engine.build_profile = 'selected'
        effective = engine._load(root)
        self.assertEqual(effective.renderer, 'markdown')
        self.assertEqual(effective.parser, 'markdown')
        self.assertEqual([plain(block) for block in engine.render(root)['blocks']], ['CHILD'])

    def test_alias_registration_validates_renderer_and_parser_before_load(self):
        @post_parse('late')
        def late(ctx):
            self.fail('INIT must not run a hook')

        missing_file = self.root / 'unread.md'
        for alias, expected in (
            (template_alias('broken', renderer='missing-renderer'), 'targets unregistered renderer'),
            (template_alias('broken', parser='late'), 'targets unregistered parser'),
        ):
            with self.subTest(alias=alias):
                engine = RenderEngine(alias, late)
                with self.assertRaisesRegex(ValueError, expected):
                    engine.render(missing_file)
        engine = RenderEngine()
        with self.assertRaisesRegex(ValueError, 'duplicate renderer or alias'):
            engine.register(template_alias('markdown', renderer='markdown'))

    def test_nested_compose_reports_full_cycle(self):
        root = self.write('outer.md', '[Inner](sub/inner.md){.compose}\n')
        self.write('sub/inner.md', '[Outer](../outer.md){.compose}\n')
        with self.assertRaisesRegex(ValueError, r'Circular template reference: .*outer[.]md -> .*inner[.]md -> .*outer[.]md'):
            RenderEngine().expand(root)

    def test_export_preserves_dash_placeholders_in_tables_and_paragraphs(self):
        path = self.write('dash.md', '—\n\n| a | b |\n|---|---|\n|—|—|\n')
        copy_path = self.write('expanded.md', expanded_markdown(path, self.root).decode())
        tree = RenderEngine().render(copy_path)
        self.assertEqual([block['t'] for block in tree['blocks']], ['Para', 'Table'])
        self.assertEqual(plain(tree['blocks']).count('—'), 3)

    def test_export_omits_consumed_source_queue(self):
        @pre_parse('append-tail')
        def append_tail(ctx):
            ctx.template.body = ctx.template.body.rstrip() + ' tail'
            return ctx.template

        root = self.write('standalone.md', '---\nbuild:\n  pre-parse: [append-tail]\n---\nStandalone')
        engine = RenderEngine(append_tail)
        copy_path = self.root / 'standalone-exported.md'
        copy_path.write_bytes(expanded_markdown(root, self.root, engine=engine))
        self.assertEqual([plain(block) for block in RenderEngine().render(copy_path)['blocks']], ['Standalone tail'])

    def test_malformed_preprocessing_reports_template_path(self):
        for value, error in (('bad', r'build[.]pre-parse must be a list'), ('[missing]', r"build[.]pre-parse: Unknown preprocessor: 'missing'")):
            with self.subTest(value=value):
                root = self.write('invalid.md', f'---\nbuild:\n  pre-parse: {value}\n---\nContent')
                with self.assertRaisesRegex(ValueError, 'invalid[.]md: ' + error):
                    RenderEngine().render(root)
