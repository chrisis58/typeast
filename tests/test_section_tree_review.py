"""Regression cases for section ownership at mixed document boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, render_docx, renderer
from typeast.workspace import configure_pandoc


@renderer.transform('.box', name='box', when='leave')
def box(ctx):
    ctx.section.mark()


@renderer.transform('.leaf', name='leaf', when='leave')
def leaf(ctx):
    ctx.section.mark(page_break='all')
    ctx.section.export('label', 'child')
    return None


@renderer.transform('.page', name='page', when='leave')
def page(ctx):
    ctx.section.mark(page_break='all')


class SectionTreeReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.calls = []

        @renderer.layout('.show', name='show')
        def show(ctx):
            self.calls.append((ctx.section_index, ctx.is_first, dict(ctx.exports)))

        self.engine = RenderEngine(show, box, leaf, page)

    def write(self, text, name='entry.md'):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_container_layout_covers_own_prose_on_both_sides_of_a_leaf(self):
        source = self.write('Outside\n\n:::: {.box .show}\n\n'
                            'Lead\n\n::: {.leaf}\n\nChild\n\n:::\n\nTail\n\n::::\n\nOutside')
        render_docx(source, engine=self.engine)
        self.assertEqual(self.calls, [(1, True, {}), (2, False, {'label': 'child'}), (3, False, {})])

    def test_planned_and_reported_indices_match_with_implicit_markdown(self):
        source = self.write('---\nclasses: [show]\n---\nLead\n\n::: {.leaf}\n\nChild\n\n:::\n\nTail')
        self.engine._parse_document(source, run_pre_render=False)
        planned, = [frame.index for frame in self.engine.scopes.frames.values()
                    if frame.matches('Div.leaf')]
        render_docx(source, engine=self.engine)
        actual, = [row for row in self.engine.trace.rules if row['name'] == 'leaf']
        self.assertEqual(planned, actual['index'])

    def test_final_plan_rejects_page_requests_inside_footnotes_and_cells(self):
        note = 'Text [^a]\n\n[^a]: Note\n\n    ::: {.page}\n\n    Body\n\n    :::'
        cell = ('+-----------------------+\n'
                '| ::: {.page}           |\n'
                '|                       |\n'
                '| Body                  |\n'
                '|                       |\n'
                '| :::                   |\n'
                '+-----------------------+')
        for name, text in [('note', note), ('cell', cell)]:
            with self.subTest(location=name):
                self.engine._parse_document(self.write(text), run_pre_render=False)
                with self.assertRaises(ValueError) as error:
                    self.engine.render(self.write(text))
                self.assertEqual(error.exception.code, 'invalid_section_boundary')
                self.assertEqual((error.exception.stage, error.exception.extension), ('transform', 'transform::page'))

    def test_custom_heading_exports_survive_nested_compose(self):
        @renderer.transform('Header')
        def title(ctx):
            ctx.section.export(ctx.node['c'][1][0], ctx.node['c'][2][0]['c'])

        self.engine.register(title)
        child = self.write('---\nclasses: [show]\n---\n# Lead\n\n::: {.leaf}\n\n'
                           'Child\n\n:::\n\n# Tail', 'child.md')
        self.write('[Child](child.md){.compose}', 'group.md')
        source = self.write('[Group](group.md){.compose}')
        for path in (child, source):
            with self.subTest(source=path.name):
                self.calls.clear()
                render_docx(path, engine=self.engine)
                self.assertEqual(self.calls, [(0, True, {'lead': 'Lead', 'tail': 'Tail'}),
                                              (1, False, {'label': 'child'}),
                                              (2, False, {'lead': 'Lead', 'tail': 'Tail'})])

    def test_custom_root_does_not_export_implicit_titles_around_child(self):
        source = self.write('---\nclasses: [box, show]\n---\nLead\n\n'
                            '::: {.leaf}\n\nChild\n\n:::\n\nTail')
        render_docx(source, engine=self.engine)
        self.assertEqual(self.calls, [(0, True, {}), (1, False, {'label': 'child'}), (2, False, {})])
