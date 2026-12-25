"""Named style sets, scoped registration, and workspace discovery."""
from dataclasses import FrozenInstanceError
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.shared import Pt

from typeast import (RenderEngine, StyleSet, StyleSpec, expanded_markdown, plain, pre_render,
                     render_docx, renderer, template_alias)
from typeast.workspace import configure_pandoc


class StyleSetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.note = StyleSpec('Note', 'paragraph', options={'size-pt': 10})
        self.group = StyleSet('demo.note', styles=(self.note,))

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf8')
        return path

    def test_declarations_are_immutable_and_require_objects(self):
        source = [self.note]
        group = StyleSet('demo.alt-name', source)
        source.clear()
        self.assertEqual(group.styles, (self.note,))
        with self.assertRaises(FrozenInstanceError):
            group.styles = ()
        for invalid in ('', 'demo..alt', 'with spaces', 'bad/path'):
            with self.assertRaises(ValueError):
                StyleSet(invalid, (self.note,))
        with self.assertRaises(ValueError):
            StyleSet('repeat', (self.note, self.note))
        with self.assertRaises(TypeError):
            StyleSet('invalid', ('note',))
        for invalid in ('demo.note', ('demo.note',), (self.note,)):
            with self.assertRaisesRegex(TypeError, 'StyleSet'):
                renderer('bad', styles=invalid)

    def test_shared_reference_nested_div_alias_replay_and_reuse(self):
        calls = []

        @renderer('note', styles=(self.group, self.group))
        def note(ctx):
            calls.append('note')
            return [self.note.wrap(ctx.blocks)]

        @renderer('box', styles=(self.group,))
        class Box:
            def render(inner, ctx):
                calls.append('box')
                return ctx.blocks

        engine = RenderEngine(note)
        engine.register(Box, template_alias('panel', renderer='box'))
        doc = self.write('nested.md', '---\ndocx: {styles: {Note: {size-pt: 13}}}\n---\n'
                         ':::: {renderer="box"}\n\n::: {renderer="note"}\nNested\n:::\n\n::::\n')
        replay = self.root / 'expanded.md'
        replay.write_bytes(expanded_markdown(doc, self.root, engine=engine))
        for path in (doc, replay):
            result = Document(BytesIO(render_docx(path, engine=engine)))
            self.assertEqual(result.paragraphs[0].style.name, 'Note')
            self.assertEqual(result.styles['Note'].font.size.pt, 13)
            self.assertEqual(engine.active_style_sets, ['demo.note'])
        self.assertEqual(calls, ['note', 'box'] * 2)
        for name in ('note', 'panel'):
            engine.render(self.write('leaf.md', f'---\nrenderer: {name}\n---\nTest'))
            self.assertEqual(engine.active_style_sets, ['demo.note'])
        self.assertNotIn('docx', engine.render(self.write('plain.md', 'Plain'))['meta'])
        self.assertEqual(engine.active_style_sets, [])

    def test_replay_does_not_activate_unrelated_sets_via_materialized_defaults(self):
        spaced = StyleSpec('Note  Title', 'paragraph')
        group = StyleSet('alpha.style', (self.note, spaced))
        other = StyleSet('other', (self.note, spaced, StyleSpec('Normal', 'paragraph', options={'size-pt': 38})))

        @renderer('alpha', styles=(group,))
        def alpha(ctx):
            return ctx.blocks

        @renderer('beta', styles=(other,))
        def beta(ctx):
            return ctx.blocks

        engine = RenderEngine(alpha, beta)
        source = self.write('source.md', '---\nrenderer: alpha\n---\nHello')
        for name in ('source.md', 'expanded.md', 'again.md'):
            path = self.root / name
            if path != source:
                path.write_bytes(expanded_markdown(source, self.root, engine=engine))
            doc = Document(BytesIO(render_docx(path, engine=engine)))
            self.assertEqual(engine.active_style_sets, ['alpha.style'])
            self.assertIn('Note  Title', doc.styles)
            self.assertNotEqual(doc.styles['Normal'].font.size, Pt(38))
            self.assertEqual(doc.styles['Note'].font.size.pt, 10)
            source = path

        # An explicit override of a shared key still selects both owners.
        explicit = self.write('explicit.md', '---\ndocx: {styles: {Note: {size-pt: 12}}}\n---\nText')
        doc = Document(BytesIO(render_docx(explicit, engine=engine)))
        self.assertEqual(engine.active_style_sets, ['alpha.style', 'other'])
        self.assertEqual(doc.styles['Normal'].font.size.pt, 38)
        self.assertEqual(doc.styles['Note'].font.size.pt, 12)

    def test_replay_preserves_leaf_styles_across_nested_assemblies(self):
        @renderer('note', styles=(self.group,))
        def note(ctx):
            return ctx.blocks

        engine = RenderEngine(note)
        self.write('leaf.md', '---\nrenderer: note\n---\nHello')
        source = self.write('bundle.md', '---\nparser: composable-markdown\n---\n- [Leaf](leaf.md)')
        for name in ('bundle.md', 'replay.md', 'again.md'):
            path = self.root / name
            if path != source:
                path.write_bytes(expanded_markdown(source, self.root, engine=engine))
                self.assertNotIn('part-expanders', path.read_text('utf8'))
            parent = self.write('parent.md', f'---\nparser: composable-markdown\n---\n- [Entry]({name})\n')
            doc = Document(BytesIO(render_docx(parent, engine=engine)))
            self.assertEqual(engine.active_style_sets, ['demo.note'])
            self.assertEqual(doc.styles['Note'].font.size.pt, 10)
            if name == 'replay.md':
                source = parent

    def test_auto_registration_is_atomic_for_set_and_key_collisions(self):
        engine = RenderEngine(self.group)
        for other in (StyleSet('demo.note', (StyleSpec('Other'),)),
                      StyleSet('demo.other', (StyleSpec('Note', 'character'),))):
            @renderer('bad', styles=(other,))
            def bad(ctx):
                return ctx.blocks

            with self.assertRaisesRegex(ValueError, 'Duplicate style'):
                engine.register(StyleSet('temporary', (StyleSpec('Temporary'),)), bad)
            self.assertNotIn('bad', engine.renderers)
            self.assertEqual(engine.active_style_sets, ['demo.note'])
        engine.register(StyleSet('demo.other', (self.note,)), self.group)
        self.assertEqual(engine.active_style_sets, ['demo.note', 'demo.other'])

    def test_global_registration_wins_in_both_orders(self):
        @renderer('note', styles=(self.group,))
        def note(ctx):
            return ctx.blocks

        source = self.write('plain.md', 'Plain')
        for first, second in ((note, self.group), (self.group, note)):
            engine = RenderEngine(first)
            engine.register(second)
            engine.register_styles(StyleSpec('Legacy', 'paragraph'))
            styles = engine.render(source)['meta']['docx']['c']['styles']['c']
            self.assertEqual(set(styles), {'Note', 'Legacy'})
            self.assertEqual(engine.active_style_sets, ['demo.note'])

    def test_composition_resolves_later_dependencies_before_first_part(self):
        @renderer('reader')
        def reader(ctx):
            options = ctx.styles['Note']
            self.assertEqual(plain(options['size-pt']), '10')
            return ctx.blocks

        @renderer('writer', styles=(self.group,))
        def writer(ctx):
            return ctx.blocks

        self.write('first.md', '---\nrenderer: reader\n---\nFirst')
        self.write('last.md', '---\nrenderer: writer\n---\nLast')
        entry = self.write('doc.md', '---\nparser: composable-markdown\n---\n- [A](first.md)\n- [B](last.md)\n')
        engine = RenderEngine(reader, writer)
        engine.render(entry)
        self.assertEqual(engine.active_style_sets, ['demo.note'])

    def test_file_extension_and_pre_render_created_binding(self):
        self.write('sample.py', """from typeast import StyleSet, StyleSpec, renderer
GROUP = StyleSet('file.style', (StyleSpec('File', 'paragraph'),))
@renderer('file', styles=(GROUP,))
def render(ctx):
    return ctx.blocks
""")
        @pre_render('bind')
        def bind(ctx):
            ctx.ast['blocks'] = [{'t': 'Div', 'c': [['', [], [['renderer', 'file']]], ctx.ast['blocks']]}]

        engine = RenderEngine(bind)
        engine.load_extensions(self.root / 'sample.py')
        self.assertNotIn('docx', engine.render(self.write('no.md', 'Text'))['meta'])
        source = self.write('doc.md', '---\nbuild: {pre-render: [bind]}\n---\nText')
        self.assertIn('File', engine.render(source)['meta']['docx']['c']['styles']['c'])
