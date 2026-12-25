"""Renderer-owned section boundaries, pagination and one-way data flow."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.enum.section import WD_SECTION
from typeast import RenderEngine, expanded_markdown, layout, render_docx, renderer
from typeast.workspace import configure_pandoc


def div(name, text='Body', attrs=''):
    return f'::: {{renderer="{name}"{attrs}}}\n\n{text}\n\n:::'


class SectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, text, name='entry.md'):
        path = self.root / name
        path.write_text(text, encoding='utf8')
        return path

    def doc(self, text, *handlers):
        return Document(BytesIO(render_docx(self.write(text), engine=RenderEngine(*handlers))))

    def test_invalid_declarations(self):
        for options in (dict(section=1), dict(page_break=False), dict(page_break='both')):
            with self.subTest(options=options), self.assertRaises(ValueError):
                renderer('example', **options)
        with self.assertRaises(TypeError):
            renderer('removed', expands=True)
        with self.assertRaises(TypeError):
            layout('removed', per_part=True)

    def test_section_sides_and_edge_deduplication(self):
        new, same = WD_SECTION.NEW_PAGE, WD_SECTION.CONTINUOUS
        for mode, expected in ((None, [new, new]), ('all', [new, new]), ('none', [same, same]),
                               ('before', [new, same]), ('after', [same, new])):
            @renderer('sheet', section=True, page_break=mode)
            def sheet(ctx):
                return ctx.blocks

            with self.subTest(mode=mode):
                doc = self.doc('Before\n\n' + div('sheet') + '\n\nAfter', sheet)
                self.assertEqual([s.start_type for s in doc.sections][1:], expected)
                doc = self.doc(div('sheet') + '\n\n' + div('sheet'), sheet)
                self.assertEqual(len(doc.sections), 2)
                self.assertEqual(doc.sections[1].start_type, new if new in expected else same)
                self.assertFalse(doc._element.xpath('.//w:br[@w:type="page"]'))

    def test_pagination_merges_into_leaf_boundaries_or_breaks_inside_one_section(self):
        @renderer('page', page_break='all')
        def page(ctx):
            return ctx.blocks

        @renderer('next', section=True, page_break='none')
        def next_sheet(ctx):
            return ctx.blocks

        body = '\n\n'.join([div('page', 'A'), div('page', 'B')])
        doc = self.doc(body + '\n\n' + div('next', 'C'), page, next_sheet)
        self.assertEqual([s.start_type for s in doc.sections], [WD_SECTION.NEW_PAGE] * 3)
        self.assertFalse(any(p.paragraph_format.page_break_before for p in doc.paragraphs))
        self.assertFalse(doc._element.xpath('.//w:br[@w:type="page"]'))
        prefix = '---\nrenderer: next\n---\n'
        doc = self.doc(prefix + body, page, next_sheet)
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual([p.text for p in doc.paragraphs if p.paragraph_format.page_break_before], ['B'])
        doc = self.doc(prefix + div('page') + '\n\n| A | B |\n|---|---|\n| 1 | 2 |', page, next_sheet)
        self.assertEqual(len(doc._element.xpath('.//w:br[@w:type="page"]')), 1)

    def test_nested_isolation_error_and_instance_only_opt_out(self):
        @renderer('sheet', section=True)
        def sheet(ctx):
            self.assertNotIn('render-disable-section', ctx.params)
            return ctx.blocks

        engine = RenderEngine(sheet)
        body = ':::: {renderer="sheet"}\n\n%s\n\n::::\n\n' + div('sheet')
        for attr in ('', ' render-disable-section="false"', ' render-disable-section="1"'):
            with self.assertRaises(ValueError):
                engine.expand(self.write(body % div('sheet', attrs=attr)))
        for child in (div('sheet', attrs=' render-disable-section=true'),
                      div('sheet', '```{.yaml .typeast-params}\nrender-disable-section: true\n```\n\nBody')):
            path = self.write(body % child)
            replay = self.write(expanded_markdown(path, self.root, engine=engine).decode(), 'replay.md')
            for entry in (path, replay):
                doc = Document(BytesIO(render_docx(entry, engine=engine)))
                self.assertEqual(len(doc.sections), 2)
                self.assertEqual([b['section'] for b in engine.bindings], [True, False, True])
                self.assertFalse(any(p.paragraph_format.page_break_before for p in doc.paragraphs))

    def test_nested_compose_and_inline_document_renderer_survive_replay(self):
        @renderer('sheet', section=True)
        def sheet(ctx):
            return ctx.blocks

        book = '---\nparser: composable-markdown\n---\n'
        self.write('Lead\n\n' + div('sheet') + '\n\nTail', 'leaf.md')
        self.write(book + '- [Leaf](leaf.md)', 'group.md')
        self.write('---\nrenderer: sheet\n---\nOwn', 'own.md')
        entry = self.write(book + '- [Group](group.md)\n- [Own](own.md)')
        engine = RenderEngine(sheet)
        replay = self.write(expanded_markdown(entry, self.root, engine=engine).decode(), 'copy.md')
        for path in (entry, replay):
            doc = Document(BytesIO(render_docx(path, engine=engine)))
            self.assertEqual(len(doc.sections), 4)

    def test_section_data_is_merged_read_only_and_cannot_be_written_late(self):
        seen, writers = [], []

        @renderer('contribute')
        def contribute(ctx):
            self.assertFalse(hasattr(ctx.section, 'exports'))
            writers.append(ctx.section)
            value = [1]
            ctx.section.export(ctx.params['key'], value)
            value.append(2)
            return ctx.blocks

        @layout('show')
        def show(ctx):
            seen.append(dict(ctx.exports))
            self.assertFalse(hasattr(ctx, 'export'))
            with self.assertRaises(TypeError):
                ctx.exports['a'] = 3

        @renderer('group', section=True)
        def group(ctx):
            return ctx.blocks

        entry = ':::: {layout="show" renderer="group"}\n\n' + div('contribute', attrs=' key="a"') + '\n\n'
        doc = self.doc(entry + div('contribute', attrs=' key="b"') + '\n\n::::', contribute, show, group)
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual(seen, [{'a': (1,), 'b': (1,)}])
        with self.assertRaises(ValueError):
            writers[0].export('late', 0)
        with self.assertRaisesRegex(ValueError, 'written by') as failure:
            self.doc(entry + div('contribute', attrs=' key="a"') + '\n\n::::', contribute, show, group)
        self.assertEqual(failure.exception.code, 'duplicate_section_export')

    def test_invalid_or_failed_contribution_is_not_committed(self):
        cyclic = []
        cyclic.append(cyclic)
        for bad in (cyclic, {1: 'invalid'}, float('inf'), object()):
            @renderer('fail')
            def fail(ctx):
                ctx.section.export('ok', 1)
                ctx.section.export('bad', bad)
                return ctx.blocks

            engine = RenderEngine(fail)
            with self.assertRaises(ValueError) as failure:
                engine.render(self.write('---\nrenderer: fail\n---\nBody'))
            self.assertEqual(failure.exception.code, 'invalid_section_export')
            self.assertEqual(engine.trace.renderers[0]['fail']['exports'], {})

    def test_intermediate_nodes_and_leaves_across_branches(self):
        calls, readouts = [], []

        @renderer('box')
        def box(ctx):
            calls.append(('box', ctx.section is None))
            return ctx.blocks

        @renderer('leaf')
        def leaf(ctx):
            calls.append(('leaf', ctx.section is None))
            ctx.section.export('name', ctx.params['value'])
            return ctx.blocks

        @renderer('chapter', section=True)
        def chapter(ctx):
            calls.append(('chapter', ctx.section is None))
            ctx.section.export('title', 'Heading')
            return ctx.blocks

        @layout('show')
        def show(ctx):
            readouts.append(dict(ctx.exports))

        body = ('---\nlayout: show\n---\n'
                ':::::: {renderer="box"}\n\n'
                '::::: {renderer="chapter"}\n\n'
                ':::: {renderer="box"}\n\n' + div('leaf', attrs=' value=A') +
                '\n\n::::\n\n:::::\n\n'
                ':::: {renderer="box"}\n\n' + div('leaf', attrs=' value=B') +
                '\n\n' + div('leaf', attrs=' value=C') + '\n\n::::\n\n::::::')
        engine = RenderEngine(box, leaf, chapter, show)
        path = self.write(body)
        engine.expand(path)
        self.assertEqual(calls, [])
        self.assertEqual([(b['section_role'], b['section_id']) for b in engine.bindings], [
            ('container', None), ('explicit', 0), ('inherited', 0), ('inherited', 0),
            ('container', None), ('leaf', 1), ('leaf', 2)])
        doc = Document(BytesIO(render_docx(path, engine=engine)))
        self.assertEqual(calls, [('leaf', False), ('box', False), ('chapter', False),
                                 ('leaf', False), ('leaf', False), ('box', True), ('box', True)])
        self.assertEqual(readouts, [{'name': 'A', 'title': 'Heading'}, {'name': 'B'}, {'name': 'C'}])
        summary, = engine.trace.layouts
        self.assertEqual(summary['show']['sections'], [0, 1, 2])
        self.assertNotIn('section_ids', summary['show'])
        self.assertEqual([s.start_type for s in doc.sections],
                         [WD_SECTION.NEW_PAGE, WD_SECTION.NEW_PAGE, WD_SECTION.CONTINUOUS])

    def test_unowned_container_export_fails_with_source(self):
        @renderer('box')
        def box(ctx):
            ctx.section.export('bad', True)
            return ctx.blocks

        engine = RenderEngine(box)
        source = self.write('---\nrenderer: box\n---\n' + div('markdown'))
        for run in (lambda: engine.render(source), lambda: render_docx(source, engine=engine)):
            with self.assertRaisesRegex(ValueError, 'box.*no section') as failed:
                run()
            self.assertEqual(failed.exception.code, 'missing_section')

    def test_duplicate_parent_and_descendant_export_fails_in_ast_and_docx(self):
        @renderer('owner', section=True)
        def owner(ctx):
            ctx.section.export('same', 0)
            return ctx.blocks

        @renderer('inner')
        def inner(ctx):
            ctx.section.export('same', 0)
            return ctx.blocks

        engine = RenderEngine(owner, inner)
        source = self.write('---\nrenderer: owner\n---\n' + div('inner'))
        for run in (lambda: engine.render(source), lambda: render_docx(source, engine=engine)):
            with self.assertRaisesRegex(ValueError, 'same.*inner.*owner') as failed:
                run()
            self.assertEqual(failed.exception.code, 'duplicate_section_export')
            self.assertEqual(engine.trace.renderers[0]['owner']['exports'], {})

    def test_disabled_uncovered_node_reverts_to_leaf(self):
        @renderer('chapter', section=True)
        def chapter(ctx):
            ctx.section.export('name', 'same')
            return ctx.blocks

        block = div('chapter', attrs=' render-disable-section="true"')
        engine = RenderEngine(chapter)
        doc = Document(BytesIO(render_docx(self.write(block + '\n\n' + block), engine=engine)))
        self.assertEqual([b['section_role'] for b in engine.bindings], ['leaf', 'leaf'])
        self.assertEqual([s.start_type for s in doc.sections], [WD_SECTION.NEW_PAGE, WD_SECTION.CONTINUOUS])

    def test_container_must_preserve_child_boundaries_once(self):
        @renderer('repeat')
        def repeat(ctx):
            return ctx.blocks * 2

        with self.assertRaisesRegex(ValueError, 'duplicated a section'):
            self.doc('---\nrenderer: repeat\n---\n' + div('markdown'), repeat)
