"""Selector rules and ordered Markdown preprocessing regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast.builtins import assemble
from typeast import RenderEngine, Template, TransformContext, hook, parser, renderer, select, toolkit
from typeast.workspace import WorkspaceEngine, configure_pandoc


class RulePipelineTests(unittest.TestCase):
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
        child = Template(Path('cached.md'), params, 'Body')

        @parser('repeat')
        def repeat(ctx):
            return assemble(ctx, [child, child])

        @hook.post_parse('suffix')
        def suffix(ctx):
            for paragraph in ctx.select('Para'):
                paragraph['c'].append({'t': 'Str', 'c': '!'})

        root = self.write('root.md', '---\nparser: repeat\n---\nUnused.')
        engine = RenderEngine(repeat, suffix)
        for _ in range(2):
            self.assertEqual([toolkit.plain(b) for b in engine.render(root)['blocks']], ['Body', 'Body'])
        self.assertEqual(child.params, {'build': {'post-parse': ['suffix']}})

    def test_metadata_cannot_suppress_composition_or_the_entry_queue(self):
        self.write('defaults.yml', 'build: {post-parse: [blank-compact]}\n')
        self.write('leaf.md', '示 例')
        root = self.write('root.md', '---\ntypeast: {expanded: {profile: other}}\n---\n'
                          '[A](leaf.md){.compose}\n')
        engine = WorkspaceEngine(self.root, root, {'defaults': 'defaults.yml'})
        self.assertEqual(toolkit.plain(engine.render(root)['blocks']), '示例')
        self.assertIsNone(engine.effective_profile)

    def test_composed_markdown_uses_current_workspace_defaults(self):
        root = self.write('root.md', '[A](leaf.md){.compose}\n')
        self.write('leaf.md', '示 例')
        self.write('defaults.yml', 'build: {post-parse: [blank-compact]}\n')
        engine = WorkspaceEngine(self.root, root, {'defaults': 'defaults.yml'})
        self.assertEqual(toolkit.plain(engine.render(root)['blocks']), '示例')
        self.assertEqual([*engine.trace.hooks], ['post-parse'])

    def test_parse_preserves_pending_queue_and_accepts_a_workspace_profile(self):
        self.write('defaults.yml', 'profiles: {book: {build: {post-parse: [blank-compact], '
                   'output-subdir: test}}}\n')
        source = self.write('book.md', '[Leaf](leaf.md){.compose}\n')
        self.write('leaf.md', '示 例\n')

        engine = WorkspaceEngine(self.root, source, {'defaults': 'defaults.yml'})
        engine.build_profile = 'book'
        parsed = engine.parse(source)
        self.assertIn('post-parse', parsed['meta']['build']['c'])
        self.assertEqual(toolkit.plain(engine.render(source)['blocks']), '示例')
        self.assertEqual(engine.output_subdir, Path('test'))
        self.assertEqual(len(engine.trace.hooks['post-parse']), 1)

    def test_each_rule_receives_its_own_context(self):
        calls = []

        @renderer.transform('.node')
        def node(ctx: TransformContext):
            calls.append(ctx)
            return None

        @renderer.transform('.child', name='child')
        def child(ctx: TransformContext):
            calls.append(ctx)
            return None

        entry = self.write('nested.md', '---\nclasses: [node]\n---\n::: {.child}\nBody\n:::\n')
        tree = RenderEngine(node, child).render(entry)
        self.assertEqual(toolkit.plain(tree['blocks']), 'Body')
        self.assertEqual([type(ctx) for ctx in calls], [TransformContext, TransformContext])
        self.assertIsNot(calls[0], calls[1])
        self.assertIs(calls[0].state, calls[1].state)
        self.assertFalse(hasattr(calls[0], 'index'))
        self.assertFalse(hasattr(calls[0], 'context'))

    def test_nested_compose_expands_once_and_processes_whole_parts_in_order(self):
        events = []

        @renderer.transform('.leaf')
        def leaf(ctx):
            events.append(('transform', toolkit.plain(ctx.meta['name']), hasattr(ctx, 'layout_groups')))

        def recorder(name):
            @hook.pre_parse(name)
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

::: {.page-layout}

[Nested](nested/inner.md){.compose}

[Other](last.md){.compose}

:::
""")
        self.write('nested/inner.md', '---\nbuild:\n  pre-parse: [inner-step]\n---\n'
                   '[A](alpha.md){.compose}\n\n[B](beta.md){.compose}\n')
        for path, label in (('nested/alpha.md', 'Alpha'), ('nested/beta.md', 'Beta'), ('last.md', 'Last')):
            self.write(path, f'---\nclasses: [leaf]\nname: {label}\nbuild: {{pre-parse: [leaf-step]}}\n---\n{label}\n')

        config = {'plugins': []}
        engine = WorkspaceEngine(self.root, root, config)
        engine.register(leaf, *(recorder(name) for name in steps))
        document = engine.render(root)
        self.assertEqual([next(iter(r)) for r in engine.trace.hooks['pre-parse']],
                         ['outer-first', 'outer-last'])
        expected = ['Alpha', 'Beta', 'Last']
        self.assertEqual(engine.trace.parsers[0]['composable-markdown']['report']['sources'], 3)
        self.assertEqual([toolkit.plain(block) for block in select(document, 'Div.leaf')], expected)
        self.assertEqual(events, [
            ('outer-first', 'root.md'),
            ('outer-last', 'root.md'),
            ('transform', 'Alpha', False), ('transform', 'Beta', False),
            ('transform', 'Last', False),
        ])
        events.clear()
        engine.parse(root)
        self.assertEqual([event[0] for event in events], ['outer-first', 'outer-last'])

    def test_custom_parser_can_assemble_generated_templates(self):
        @parser('make-child')
        def make_child(ctx):
            return assemble(ctx, [Template(Path('generated.md'), {}, 'Generated text.')])

        root = self.write('root.md', '---\nparser: make-child\n---\nUnused.')
        engine = RenderEngine(make_child)
        self.assertEqual([toolkit.plain(block) for block in engine.render(root)['blocks']], ['Generated text.'])

    def test_bare_pipeline_does_not_assign_semantics_to_expand(self):
        from typeast import RenderPipeline

        @hook.pre_parse('expand')
        def replace_source(ctx):
            self.assertFalse(hasattr(ctx, 'expand'))
            self.assertFalse(hasattr(ctx, 'parts'))
            ctx.template.body = 'Local content.'
            return ctx.template

        source = self.write('custom.md', '---\nbuild: {pre-parse: [expand]}\n---\n[Absent](absent.md){.compose}')
        from typeast.builtins import composable_markdown as parse_source
        document = RenderPipeline(parse_source, replace_source).render(source)
        self.assertEqual(toolkit.plain(document['blocks']), 'Local content.')

    def test_source_hooks_feed_the_parser_in_order(self):
        from dataclasses import replace
        from typeast.builtins import parse_markdown
        seen = []

        @hook.pre_parse('select')
        def select(ctx):
            public = {key for key in vars(ctx) if not key.startswith('_')}
            self.assertEqual(public, {'template', 'resources', 'log', 'report', 'meta'})
            self.assertTrue(callable(ctx.warn))
            self.assertFalse(hasattr(ctx, 'params') or hasattr(ctx, 'inject'))
            return replace(ctx.template, body='Changed', parser='custom')

        @hook.pre_parse('rewrite')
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
        self.assertEqual(toolkit.plain(tree['blocks']), 'Changed twice')

    def test_invalid_parser_diagnoses_the_source_boundary(self):
        from typeast import DiagnosticError

        @parser('custom')
        def invalid(ctx):
            return {'blocks': None}

        root = self.write('source.md', '---\nparser: custom\n---\nOriginal')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(invalid).render(root)
        self.assertEqual(caught.exception.code, 'invalid_parser_result')
        self.assertEqual(Path(caught.exception.path), root.resolve())

    def test_bound_rule_keeps_its_plugin_instance(self):
        class Plugin:
            def __init__(self, prefix):
                self.prefix = prefix

            @renderer.transform('.bound', name='bound')
            def render_note(self, ctx):
                ctx.node['c'][1][0]['c'][0]['c'] = self.prefix + toolkit.plain(ctx.node['c'][1][0])
                return None

        source = self.write('note.md', '---\nclasses: [bound]\n---\nText')
        engines = [RenderEngine(Plugin(prefix).render_note) for prefix in ('A', 'B')]
        self.assertEqual([toolkit.plain(engine.render(source)['blocks']) for engine in engines], ['AText', 'BText'])

    def test_workspace_loads_declared_plugin_only(self):
        self.write('rules.py', 'raise AssertionError("Do not scan unrelated scripts")')
        self.write('src/example/__init__.py', """from typeast import hook, parser, renderer
from typeast.builtins import parse_markdown

@renderer.transform('.file-rule')
def punctuate(ctx):
    ctx.node['c'][1][0]['c'].append({'t': 'Str', 'c': '.'})

@hook.pre_parse('external')
def prepare(ctx):
    ctx.template.body = 'Configured extension'
    return ctx.template

@parser('custom')
def parse(ctx):
    return parse_markdown(ctx.template.body, ctx.template.path.parent)

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(prepare, parse, punctuate)
""")
        self.write('pyproject.toml', '[[tool.typeast.plugins]]\npath = "src"\nfactory = "example::Plugin"\n')
        root = self.write('manuscript/external.md', '---\nparser: custom\nclasses: [file-rule]\nbuild: {pre-parse: [external]}\n---\nUnused')
        engine = WorkspaceEngine(self.root, root)
        self.assertEqual([toolkit.plain(block) for block in engine.render(root)['blocks']], ['Configured extension.'])

    def test_resolves_profile_classes_after_merging_and_preserves_child_class(self):
        @renderer.transform('.uppercase', name='uppercase')
        def uppercase(ctx):
            ctx.node['c'][1][0]['c'][0]['c'] = toolkit.plain(ctx.node['c'][1][0]['c'][0]).upper()
            return None

        root = self.write('root.md', '---\ninclude: base.yml\n---\n[Child](child.md){.compose}\n')
        self.write('base.yml', 'classes: [draft]\nprofiles: {selected: {classes: [assembled]}}\n')
        self.write('child.md', '---\nclasses: [uppercase]\n---\nChild')
        engine = WorkspaceEngine(self.root, root, {})
        engine.register(uppercase)
        engine.build_profile = 'selected'
        effective = engine._load(root)
        self.assertEqual(effective.params['classes'], ['assembled'])
        self.assertEqual(effective.parser, 'composable-markdown')
        self.assertEqual([toolkit.plain(block) for block in engine.render(root)['blocks']], ['CHILD'])

    def test_composed_class_profile_selects_the_same_rule_as_a_standalone_file(self):
        @renderer.transform('Div.preview > Para')
        def mark(ctx):
            ctx.node['c'].append({'t': 'Str', 'c': '!'})

        child = self.write('part.md', '---\nclasses: [published]\nprofiles:\n  draft: {classes: [preview]}\n---\nBody')
        entry = self.write('book.md', '---\nprofiles: {draft: {}}\n---\n[Part](part.md){.compose}')
        engine = RenderEngine(mark)
        for source in (entry, child):
            self.assertEqual(toolkit.plain(engine.render(source, profile='draft')['blocks']), 'Body!')
            self.assertEqual(toolkit.plain(engine.render(source)['blocks']), 'Body')

    def test_removed_entry_points_fail_instead_of_redirecting(self):
        import typeast
        from typeast import engine

        self.assertFalse(callable(typeast.renderer))
        self.assertFalse(hasattr(engine, 'renderer'))
        for name in ('Renderer', 'RendererContext', 'template_alias', 'edit_bindings'):
            self.assertFalse(hasattr(typeast, name))
            self.assertFalse(hasattr(engine, name))
        engine = RenderEngine()
        for name in ('bindings', 'renderers', 'default_renderer', 'aliases', 'load_extensions'):
            self.assertFalse(hasattr(engine, name))
        for fields in ('renderer: markdown', 'layout: page-layout', 'params: {renderer: {x: {}}}'):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                engine.render(self.write('obsolete.md', f'---\n{fields}\n---\nBody'))

    def test_nested_compose_reports_full_cycle(self):
        root = self.write('outer.md', '[Inner](sub/inner.md){.compose}\n')
        self.write('sub/inner.md', '[Outer](../outer.md){.compose}\n')
        with self.assertRaisesRegex(ValueError, r'Circular template reference: .*outer[.]md -> .*inner[.]md -> .*outer[.]md'):
            RenderEngine().parse(root)

    def test_parse_preserves_dash_placeholders_in_tables_and_paragraphs(self):
        path = self.write('dash.md', '—\n\n| a | b |\n|---|---|\n|—|—|\n')
        tree = RenderEngine().parse(path)
        self.assertEqual([block['t'] for block in tree['blocks']], ['Para', 'Table'])
        self.assertEqual(toolkit.plain(tree['blocks']).count('—'), 3)

    def test_parse_omits_consumed_source_queue(self):
        @hook.pre_parse('append-tail')
        def append_tail(ctx):
            ctx.template.body = ctx.template.body.rstrip() + ' tail'
            return ctx.template

        root = self.write('standalone.md', '---\nbuild:\n  pre-parse: [append-tail]\n---\nStandalone')
        engine = RenderEngine(append_tail)
        tree = engine.parse(root)
        self.assertNotIn('pre-parse', tree['meta'].get('build', {}).get('c', {}))
        self.assertEqual([toolkit.plain(block) for block in tree['blocks']], ['Standalone tail'])

    def test_malformed_preprocessing_reports_template_path(self):
        for value, error in (('bad', r'build[.]pre-parse must be a list'), ('[missing]', r"build[.]pre-parse: Unknown preprocessor: 'missing'")):
            with self.subTest(value=value):
                root = self.write('invalid.md', f'---\nbuild:\n  pre-parse: {value}\n---\nContent')
                with self.assertRaisesRegex(ValueError, 'invalid[.]md: ' + error):
                    RenderEngine().render(root)
