"""Regression cases for section ownership at mixed document boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, expanded_markdown, layout, render_docx, renderer
from typeast.workspace import configure_pandoc


@renderer('box')
def box(ctx):
    return ctx.blocks


@renderer('leaf')
def leaf(ctx):
    ctx.section.export('label', 'child')
    return ctx.blocks


@renderer('page', page_break='all')
def page(ctx):
    return ctx.blocks


class SectionTreeReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.calls = []

        @layout('show')
        def show(ctx):
            self.calls.append((ctx.section_index, ctx.is_first, dict(ctx.exports)))

        self.engine = RenderEngine(show, box, leaf, page)

    def write(self, text, name='entry.md'):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def sources(self, source):
        yield source
        replay = self.root / 'replay.md'
        replay.write_bytes(expanded_markdown(source, self.root, engine=self.engine))
        yield replay

    def test_container_layout_covers_own_prose_on_both_sides_of_a_leaf(self):
        source = self.write('Outside\n\n:::: {renderer="box" layout="show"}\n\n'
                            'Lead\n\n::: {renderer="leaf"}\n\nChild\n\n:::\n\nTail\n\n::::\n\nOutside')
        for path in self.sources(source):
            with self.subTest(source=path.name):
                self.calls.clear()
                render_docx(path, engine=self.engine)
                self.assertEqual(self.calls, [(1, True, {}), (2, False, {'label': 'child'}), (3, False, {})])

    def test_planned_and_reported_indices_match_with_implicit_markdown(self):
        source = self.write('---\nlayout: show\n---\nLead\n\n::: {renderer="leaf"}\n\nChild\n\n:::\n\nTail')
        for path in self.sources(source):
            with self.subTest(source=path.name):
                self.engine.expand(path)
                planned, = [b for b in self.engine.bindings if b['renderer'] == 'leaf']
                render_docx(path, engine=self.engine)
                children = self.engine.trace.renderers[0]['markdown']['children']
                actual, = [child['leaf'] for child in children if 'leaf' in child]
                for key in ('section_id', 'section_role'):
                    self.assertEqual(planned[key], actual[key], key)

    def test_preflight_rejects_page_requests_inside_footnotes_and_cells(self):
        note = 'Text [^a]\n\n[^a]: Note\n\n    ::: {renderer="page"}\n\n    Body\n\n    :::'
        cell = ('+-----------------------+\n'
                '| ::: {renderer="page"} |\n'
                '|                       |\n'
                '| Body                  |\n'
                '|                       |\n'
                '| :::                   |\n'
                '+-----------------------+')
        for name, text in [('note', note), ('cell', cell)]:
            with self.subTest(location=name):
                with self.assertRaises(ValueError) as error:
                    self.engine.expand(self.write(text))
                self.assertEqual(error.exception.code, 'invalid_page_boundary')

    def test_markdown_titles_survive_nested_compose_and_replay(self):
        child = self.write('---\nlayout: show\n---\n# Lead\n\n::: {renderer="leaf"}\n\n'
                           'Child\n\n:::\n\n# Tail', 'child.md')
        self.write('---\nparser: composable-markdown\n---\n- [Child](child.md)', 'group.md')
        source = self.write('---\nparser: composable-markdown\n---\n- [Group](group.md)')
        for path in (child, *self.sources(source)):
            with self.subTest(source=path.name):
                self.calls.clear()
                render_docx(path, engine=self.engine)
                self.assertEqual(self.calls, [(0, True, {'header-title': 'Lead'}),
                                              (1, False, {'label': 'child'}),
                                              (2, False, {'header-title': 'Tail'})])

    def test_custom_root_does_not_export_implicit_titles_around_child(self):
        source = self.write('---\nrenderer: box\nlayout: show\n---\nLead\n\n'
                            '::: {renderer="leaf"}\n\nChild\n\n:::\n\nTail')
        for path in self.sources(source):
            with self.subTest(source=path.name):
                self.calls.clear()
                render_docx(path, engine=self.engine)
                self.assertEqual(self.calls, [(0, True, {}), (1, False, {'label': 'child'}), (2, False, {})])
