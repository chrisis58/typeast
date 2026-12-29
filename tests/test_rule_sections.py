"""Selector-driven section boundaries, pagination and one-way data flow."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.enum.section import WD_SECTION
from typeast import RenderEngine, render_docx, renderer
from typeast.workspace import configure_pandoc


def div(name, text='Body', attrs=''):
    return f'::: {{.{name}{attrs}}}\n\n{text}\n\n:::'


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
        for options in (dict(section=True), dict(section=False), dict(page_break='all'), dict(page_break=None)):
            with self.subTest(options=options), self.assertRaises(TypeError):
                renderer.layout('.example', **options)
        with self.assertRaises(TypeError):
            renderer.transform('.removed', expands=True)
        with self.assertRaises(TypeError):
            renderer.layout('removed', per_part=True)

    def test_section_sides_and_edge_deduplication(self):
        new, same = WD_SECTION.NEW_PAGE, WD_SECTION.CONTINUOUS
        for mode, expected in (('all', [new, new]), ('none', [same, same]),
                               ('before', [new, same]), ('after', [same, new])):
            @renderer.transform('.sheet')
            def sheet(ctx):
                ctx.section.mark(page_break=mode)

            with self.subTest(mode=mode):
                doc = self.doc('Before\n\n' + div('sheet') + '\n\nAfter', sheet)
                self.assertEqual([s.start_type for s in doc.sections][1:], expected)
                doc = self.doc(div('sheet') + '\n\n' + div('sheet'), sheet)
                self.assertEqual(len(doc.sections), 2)
                self.assertEqual(doc.sections[1].start_type, new if new in expected else same)
                self.assertFalse(doc._element.xpath('.//w:br[@w:type="page"]'))

    def test_unselected_groups_preserve_a_single_section(self):
        @renderer.transform('.sheet')
        def sheet(ctx):
            self.fail('unmatched rule')

        doc = self.doc(div('chapter', 'A') + '\n\n' + div('chapter', 'B'), sheet)
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual([p.text for p in doc.paragraphs], ['A', 'B'])

    def test_pagination_is_per_occurrence_and_child_classes_can_opt_in(self):
        seen = []

        @renderer.transform('.sheet[split=yes]')
        def mark(ctx):
            ctx.section.mark()

        @renderer.layout('.sheet[split=yes]')
        def separate(ctx):
            seen.append(ctx.section_index)

        doc = self.doc('Lead\n\n' + div('sheet', 'A', ' split="yes"') +
                       '\n\n' + div('sheet', 'B') + '\n\nTail', mark, separate)
        self.assertEqual(len(doc.sections), 3)
        self.assertEqual(seen, [1])

    def test_nested_compose_and_inline_classes_keep_sections(self):
        @renderer.transform('Div.chapter')
        def chapter(ctx):
            ctx.section.mark()

        self.write('---\nclasses: [chapter]\n---\nA', 'leaf.md')
        self.write('[A](leaf.md){.compose}', 'part.md')
        text = '[Part](part.md){.compose}\n\n' + div('chapter', 'B') + '\n\n[Part](part.md){.compose}'
        doc = self.doc(text, chapter)
        self.assertEqual(len(doc.sections), 3)
        self.assertEqual([p.text for p in doc.paragraphs if p.text], ['A', 'B', 'A'])

    def test_section_data_is_merged_read_only_and_cannot_be_written_late(self):
        seen, writers = [], []

        @renderer.transform('.contribute')
        def contribute(ctx):
            self.assertFalse(hasattr(ctx.section, 'exports'))
            writers.append(ctx.section)
            value = [1]
            ctx.section.export(ctx.meta['key'], value)
            value.append(2)
            return None

        @renderer.layout('.show')
        def show(ctx):
            seen.append(dict(ctx.exports))
            self.assertFalse(hasattr(ctx, 'export'))
            with self.assertRaises(TypeError):
                ctx.exports['a'] = 3

        @renderer.transform('.group')
        def group(ctx):
            ctx.section.mark()

        entry = ':::: {.show .group}\n\n' + div('contribute', attrs=' key="a"') + '\n\n'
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
            @renderer.transform('.fail')
            def fail(ctx):
                ctx.section.export('ok', 1)
                ctx.section.export('bad', bad)
                return None

            engine = RenderEngine(fail)
            with self.assertRaises(ValueError) as failure:
                engine.render(self.write('---\nclasses: [fail]\n---\nBody'))
            self.assertEqual(failure.exception.code, 'invalid_section_export')
            self.assertNotIn('exports', engine.trace.rules[0])

    def test_exit_restores_parent_and_scopes_layout_per_physical_section(self):
        calls = []

        @renderer.layout('.outer')
        def outer(ctx):
            calls.append(('outer', ctx.section_index, ctx.is_first, ctx.exports.get('name')))

        @renderer.transform('.inner')
        def mark(ctx):
            ctx.section.mark(page_break='all')

        @renderer.layout('.inner')
        def inner(ctx):
            calls.append(('inner', ctx.section_index, ctx.is_first, ctx.exports.get('name')))

        @renderer.transform('Div[name]')
        def names(ctx):
            ctx.section.export('name', ctx.meta['name'])

        text = ':::: {.outer name="A"}\nLead\n\n' + div('inner', attrs=' name="B"') + '\n\nTail\n::::'
        self.doc(text, inner, outer, names, mark)
        self.assertEqual(calls, [('outer', 0, True, 'A'), ('outer', 1, False, 'B'),
                                 ('inner', 1, True, 'B'), ('outer', 2, False, 'A')])

    def test_duplicate_parent_and_descendant_export_fails_in_ast_and_docx(self):
        @renderer.transform('Div')
        def contribute(ctx):
            ctx.section.export('same', 1)

        path = self.write(':::: outer\n\n' + div('inner') + '\n\n::::')
        engine = RenderEngine(contribute)
        for action in (engine.render, lambda source: render_docx(source, engine=engine)):
            with self.assertRaisesRegex(ValueError, 'written by') as failure:
                action(path)
            self.assertEqual(failure.exception.code, 'duplicate_section_export')
            self.assertEqual(Path(failure.exception.path), path)

    def test_removed_node_does_not_leak_exports_to_following_sibling(self):
        seen = []

        @renderer.transform('.omit')
        def omit(ctx):
            ctx.section.export('removed', 1)
            return []

        @renderer.layout(':root')
        def observe(ctx):
            seen.append(dict(ctx.exports))

        doc = self.doc(div('omit') + '\n\nKeep', omit, observe)
        self.assertEqual([p.text for p in doc.paragraphs], ['Keep'])
        self.assertEqual(seen, [{}])

    def test_duplicate_object_cannot_be_silently_reused_as_two_sections(self):
        @renderer.transform('.repeat', when='leave')
        def repeat(ctx):
            return ctx.node['c'][1] * 2

        with self.assertRaisesRegex(ValueError, 'occurs twice'):
            self.doc('---\nclasses: [repeat]\n---\n' + div('chapter'), repeat)

    def test_nested_layout_is_not_implicit_in_a_transform(self):
        @renderer.transform('.chapter')
        def chapter(ctx):
            ctx.state['count'] = ctx.state.get('count', 0) + 1

        doc = self.doc(div('chapter', 'A') + '\n\n' + div('chapter', 'B'), chapter)
        self.assertEqual(len(doc.sections), 1)

    def test_identical_selectors_in_distinct_layout_rules_share_one_boundary(self):
        calls = []

        @renderer.transform('Div.note')
        def mark(ctx):
            ctx.section.mark()

        @renderer.layout('Div.note')
        def notes(ctx):
            calls.append(ctx.section_index)

        @renderer.layout('.note')
        def second(ctx):
            calls.append(ctx.section_index)

        doc = self.doc('A\n\n' + div('note') + '\n\nB', mark, notes, second)
        self.assertEqual(len(doc.sections), 3)
        self.assertEqual(calls, [1, 1])
