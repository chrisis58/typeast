"""Synthetic regressions for transform ownership and layout consumers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, layout, render_docx, transform
from typeast.workspace import configure_pandoc


class ExportsReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.entry = Path(folder.name) / 'example.md'

    def test_entry_exports_do_not_leak_to_child_sections(self):
        seen = []

        @transform('.entry', name='entry', when='leave')
        def entry(ctx):
            ctx.section.export('label', 'entry')
            return None

        @layout('.child', name='child-section', section=True)
        def child_section(ctx):
            pass

        @transform('.child', name='child', when='leave')
        def child(ctx):
            ctx.section.export({'label': 'child'})
            return None

        @layout('.probe', name='probe')
        def probe(ctx):
            seen.append(ctx.exports.get('label'))

        engine = RenderEngine(entry, child, child_section, probe)
        for prefix, expected in (('', ['child']), ('Introduction\n\n', ['entry', 'child'])):
            with self.subTest(prefix=prefix):
                seen.clear()
                self.entry.write_text('---\nclasses: [entry, probe]\n---\n' + prefix +
                                      '::: {.child}\nBody\n:::', encoding='utf8')
                render_docx(self.entry, engine=engine)
                self.assertEqual(seen, expected)
                self.assertEqual([r['name'] for r in engine.trace.rules][:2], ['child', 'entry'])

    def test_layout_params_survive_compose(self):
        seen = []

        @layout('.probe', name='probe')
        def probe(ctx):
            seen.append(ctx.meta.param('label'))

        engine = RenderEngine(probe)
        child = self.entry.with_name('child.md')
        child.write_text('::: {.probe}\n\n```{.yaml .typeast-params}\n'
                         'label: Title\n```\n\n# Title\n:::', encoding='utf8')
        self.entry.write_text('[Part](child.md){.compose}', encoding='utf8')
        for path in (child, self.entry):
            with self.subTest(source=path.name):
                seen.clear()
                render_docx(path, engine=engine)
                self.assertEqual(seen, ['Title'])
