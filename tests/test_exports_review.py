"""Synthetic regressions for renderer ownership and layout consumers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, expanded_markdown, layout, render_docx, renderer
from typeast.workspace import configure_pandoc


class ExportsReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.entry = Path(folder.name) / 'example.md'

    def test_unowned_entry_cannot_export_to_its_children(self):
        seen = []

        @renderer('entry')
        def entry(ctx):
            self.assertIsNone(ctx.section)
            return ctx.blocks

        @renderer('child', section=True)
        def child(ctx):
            ctx.section.export({'label': 'child'})
            return ctx.blocks

        @layout('probe')
        def probe(ctx):
            seen.append(ctx.exports.get('label'))

        engine = RenderEngine(entry, child, probe)
        for prefix, expected in (('', ['child']), ('Introduction\n\n', [None, 'child'])):
            with self.subTest(prefix=prefix):
                seen.clear()
                self.entry.write_text('---\nrenderer: entry\nlayout: probe\n---\n' + prefix +
                                      '::: {renderer="child"}\nBody\n:::', encoding='utf8')
                render_docx(self.entry, engine=engine)
                self.assertEqual(seen, expected)
                root = engine.trace.renderers[0]['entry']
                self.assertEqual(root['exports'], {})
                self.assertEqual(root['children'][0]['child']['exports'], {'label': 'child'})

    def test_layout_in_renderer_parameter_block_survives_compose_and_replay(self):
        seen = []

        @layout('probe')
        def probe(ctx):
            seen.append(ctx.exports['header-title'])

        engine = RenderEngine(probe)
        child = self.entry.with_name('child.md')
        child.write_text('::: {renderer="markdown"}\n\n```{.yaml .typeast-params}\n'
                         'layout: probe\n```\n\n# Title\n:::', encoding='utf8')
        self.entry.write_text('---\nparser: composable-markdown\n---\n- [Part](child.md)', encoding='utf8')
        replay = self.entry.with_name('replay.md')
        for path in (child, self.entry, replay):
            with self.subTest(source=path.name):
                seen.clear()
                if path == replay:
                    replay.write_bytes(expanded_markdown(self.entry, replay.parent, engine=engine))
                render_docx(path, engine=engine)
                self.assertEqual(seen, ['Title'])
