"""Named style sets, scoped registration, and workspace discovery."""
from dataclasses import FrozenInstanceError
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.shared import Pt

from typeast import RenderEngine, StyleSet, StyleSpec, hook, render_docx, renderer, toolkit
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

    def test_write_rule_can_change_direct_formatting_or_the_shared_style(self):
        entry = self.write('parts.md', '''---
docx:
  styles:
    Parts: {type: paragraph, size-pt: 10}
---

::: {.part-number}

AX-2048 **Rev B**

:::

::: {custom-style="Parts"}

Other part

:::

Body text.
''')

        @renderer.write('Div.part-number > Para', name='format-part')
        def format_part(ctx):
            paragraph = ctx.native
            paragraph.style = 'Parts'
            paragraph.runs[0].font.italic = True
            paragraph.paragraph_format.keep_together = True
            paragraph.style.font.no_proof = True

        doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(format_part))))
        first, other, body = doc.paragraphs
        self.assertEqual(first.style.name, 'Parts')
        self.assertNotEqual(body.style.name, 'Parts')
        self.assertTrue(first.runs[0].font.italic)
        self.assertIsNone(first.runs[-1].font.italic)
        self.assertTrue(first.paragraph_format.keep_together)
        self.assertIsNone(other.paragraph_format.keep_together)
        self.assertTrue(other.style.font.no_proof)
        self.assertIsNone(other.runs[0].font.no_proof)
        self.assertIsNone(body.style.font.no_proof)

    def test_letter_spacing_caps_and_tab_stops_become_named_word_styles(self):
        source = self.write('type.md', """---
docx:
  styles:
    Label:
      type: character
      small-caps: true
      letter-spacing-pt: 1.75
      kerning-pt: 12
    Ledger:
      type: paragraph
      small-caps: false
      letter-spacing-pt: -0.25
      tab-stops:
        - {position-pt: 120, alignment: decimal}
        - {position-pt: 40.25, alignment: right, leader: dots}
        - {position-pt: 150, alignment: clear}
---
Example
""")
        styles = Document(BytesIO(render_docx(source))).styles
        self.assertTrue(styles['Label'].font.small_caps)
        self.assertFalse(styles['Label'].font.all_caps)
        self.assertFalse(styles['Ledger'].font.small_caps)
        for name, expected in [('Label', '35'), ('Ledger', '-5')]:
            self.assertEqual(styles[name].element.xpath('w:rPr/w:spacing/@w:val'), [expected])
        self.assertEqual(styles['Label'].element.xpath('w:rPr/w:kern/@w:val'), ['24'])
        tabs = styles['Ledger'].element
        self.assertEqual(tabs.xpath('w:pPr/w:tabs/w:tab/@w:pos'), ['805', '2400', '3000'])
        self.assertEqual(tabs.xpath('w:pPr/w:tabs/w:tab/@w:val'), ['right', 'decimal', 'clear'])
        self.assertEqual(tabs.xpath('w:pPr/w:tabs/w:tab[1]/@w:leader'), ['dot'])

    def test_typography_replaces_style_tabs_and_allows_explicit_zero(self):
        from typeast.engine.docx_writer import style_document

        doc = Document()
        normal = doc.styles['Normal']
        normal.paragraph_format.tab_stops.add_tab_stop(Pt(20))
        def apply(spacing, stops):
            styles = {'Normal': {'letter-spacing-pt': spacing, 'tab-stops': stops}}
            style_document(doc, {'styles': toolkit.to_meta(styles)})

        apply(2, [{'position-pt': 30, 'leader': 'middle-dot'}])
        self.assertEqual(normal.element.xpath('w:pPr/w:tabs/w:tab/@w:pos'), ['600'])
        self.assertEqual(normal.element.xpath('w:pPr/w:tabs/w:tab/@w:leader'), ['middleDot'])
        apply(0, [])
        self.assertEqual(normal.element.xpath('w:rPr/w:spacing/@w:val'), ['0'])
        self.assertFalse(normal.element.xpath('w:pPr/w:tabs'))

    def test_explicit_size_replaces_both_word_script_sizes(self):
        source = self.write('guide.md', '---\ndocx:\n  styles:\n'
                            '    Heading 1: {size-pt: 17}\n    Heading 2: {size-pt: 13.5}\n'
                            '    Local: {type: character, size-pt: 9.5}\n---\n# Top\n\n## Sub\n')
        styles = Document(BytesIO(render_docx(source))).styles
        for name, value in [('Heading 1', '34'), ('Heading 2', '27'), ('Local', '19')]:
            props = styles[name].element
            for attr in ('sz', 'szCs'):
                self.assertEqual(props.xpath(f'w:rPr/w:{attr}/@w:val'), [value], name)

    def test_minimum_row_height_uses_final_style_and_respects_native_rows(self):
        from docx.enum.table import WD_ROW_HEIGHT_RULE
        from docx.oxml import OxmlElement

        group = StyleSet('demo.grid', (StyleSpec('DemoGrid', 'table', 'Demo Grid', {
            'table': {'body-row-min-height-cm': 0.7},
        }),))

        @renderer.write('Table', styles=(group,))
        def grid(ctx):
            table = ctx.native
            table.style = 'DemoGrid'
            table.rows[1]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
            table.rows[2].height = Pt(12)
            table.rows[2].height_rule = WD_ROW_HEIGHT_RULE.EXACTLY

        path = self.write('grid.md', '| A |\n|---|\n| B |\n| C |\n| D |\n')
        doc = Document(BytesIO(render_docx(path, engine=RenderEngine(grid))))
        table, = doc.tables
        self.assertEqual(table.style.name, 'Demo Grid')
        first, second, fixed, data = table.rows
        self.assertIsNone(first.height)
        self.assertIsNone(second.height)
        self.assertEqual(fixed.height.pt, 12)
        self.assertEqual(fixed.height_rule, WD_ROW_HEIGHT_RULE.EXACTLY)
        self.assertEqual(data.height_rule, WD_ROW_HEIGHT_RULE.AT_LEAST)
        self.assertAlmostEqual(data.height.cm, 0.7, places=2)

    def test_minimum_height_follows_the_style_id_through_layout_edits(self):
        group = StyleSet('demo.grid', (
            StyleSpec('Data Grid', 'table', options={'table': {'body-row-min-height-cm': 0.9}}),
            StyleSpec('Other Grid', 'table'),
        ))

        @renderer.write('Table', styles=(group,))
        def grid(ctx):
            ctx.native.style = 'Data Grid'

        @renderer.layout(':root')
        def arrange(ctx):
            doc = ctx.document
            original, other = doc.styles['Data Grid'], doc.styles['Other Grid']
            if action == 'delete':
                original.delete()
            else:
                original.name = 'Final Grid'
            if action == 'reuse':
                other.name = 'Data Grid'
                doc.add_table(rows=1, cols=1).style = other

        path = self.write('grid.md', '| A |\n|---|\n| B |\n')
        for action in ('rename', 'reuse', 'delete'):
            with self.subTest(action=action):
                doc = Document(BytesIO(render_docx(path, engine=RenderEngine(grid, arrange))))
                first = doc.tables[0]
                if action == 'delete':
                    self.assertIsNone(first.rows[1].height)
                    continue
                self.assertEqual(first.style.name, 'Final Grid')
                self.assertAlmostEqual(first.rows[1].height.cm, 0.9, places=2)
                if action == 'reuse':
                    self.assertEqual(doc.tables[1].style.name, 'Data Grid')
                    self.assertIsNone(doc.tables[1].rows[0].height)

    def test_layout_can_switch_to_a_renamed_style_and_add_rows(self):
        path = self.write('grid.md', '---\ndocx:\n  styles:\n'
                          '    Original Grid: {type: table, table: {body-row-min-height-cm: 0.5}}\n'
                          '    Final Grid: {type: table, table: {body-row-min-height-cm: 0.8}}\n'
                          '---\n| A |\n|---|\n| B |\n')

        @renderer.write('Table')
        def grid(ctx):
            ctx.native.style = 'Final Grid'
            ctx.native.style.name = 'Renamed Grid'
            ctx.native.style = 'Original Grid'

        @renderer.layout(':root')
        def arrange(ctx):
            doc = ctx.document
            table, = doc.tables
            table.style = 'Renamed Grid'
            doc.styles['Original Grid'].delete()
            table.add_row()

        doc = Document(BytesIO(render_docx(path, engine=RenderEngine(grid, arrange))))
        header, data, added = doc.tables[0].rows
        self.assertIsNone(header.height)
        for row in (data, added):
            self.assertAlmostEqual(row.height.cm, 0.8, places=2)

    def test_cleared_row_heights_inherit_defaults_without_overriding_explicit_settings(self):
        from docx.enum.table import WD_ROW_HEIGHT_RULE

        group = StyleSet('demo.grid', (StyleSpec('DemoGrid', 'table', options={
            'table': {'body-row-min-height-cm': 0.7},
        }),))

        @renderer.write('Table', styles=(group,))
        def grid(ctx):
            table = ctx.native
            table.style = 'DemoGrid'
            _, cleared, reset, auto, fixed, minimum, value, partial = table.rows
            cleared.height = Pt(21)
            cleared.height = None
            reset.height = Pt(21)
            reset.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
            auto.height_rule = WD_ROW_HEIGHT_RULE.AUTO
            fixed.height, fixed.height_rule = Pt(12), WD_ROW_HEIGHT_RULE.EXACTLY
            minimum.height, minimum.height_rule = Pt(15), WD_ROW_HEIGHT_RULE.AT_LEAST
            value.height = Pt(18)
            partial.height = Pt(21)
            partial.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
            partial.height = None

        @renderer.layout(':root')
        def reset_height(ctx):
            row = ctx.document.tables[0].rows[2]
            row.height = None
            row.height_rule = None

        path = self.write('grid.md', '| A |\n|---|\n| B |\n| C |\n| D |\n| E |\n| F |\n| G |\n| H |\n')
        doc = Document(BytesIO(render_docx(path, engine=RenderEngine(grid, reset_height))))
        header, cleared, reset, auto, fixed, minimum, value, partial = doc.tables[0].rows
        self.assertIsNone(header.height)
        for row in (cleared, reset, partial):
            self.assertEqual(len(row._tr.xpath('./w:trPr/w:trHeight')), 1)
            self.assertEqual(row.height_rule, WD_ROW_HEIGHT_RULE.AT_LEAST)
            self.assertAlmostEqual(row.height.cm, 0.7, places=2)
        self.assertEqual((auto.height, auto.height_rule), (None, WD_ROW_HEIGHT_RULE.AUTO))
        self.assertEqual((fixed.height.pt, fixed.height_rule), (12, WD_ROW_HEIGHT_RULE.EXACTLY))
        self.assertEqual((minimum.height.pt, minimum.height_rule), (15, WD_ROW_HEIGHT_RULE.AT_LEAST))
        self.assertEqual(value.height.pt, 18)

    def test_layout_can_override_the_row_height_before_defaults_are_applied(self):
        group = StyleSet('demo.grid', (StyleSpec('ReportGrid', 'table', options={
            'table': {'body-row-min-height-cm': 0.8},
        }),))

        @renderer.write('Table', styles=(group,))
        def grid(ctx):
            ctx.native.style = 'ReportGrid'

        @renderer.layout(':root')
        def adjust(ctx):
            table, = ctx.document.tables
            self.assertIsNone(table.rows[1].height)
            table.rows[1].height = Pt(25)

        path = self.write('grid.md', '| A |\n|---|\n| B |\n| C |\n')
        doc = Document(BytesIO(render_docx(path, engine=RenderEngine(grid, adjust))))
        _, adjusted, default = doc.tables[0].rows
        self.assertEqual(adjusted.height.pt, 25)
        self.assertAlmostEqual(default.height.cm, 0.8, places=2)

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
                renderer.transform('.bad', name='bad', styles=invalid)(lambda ctx: None)

    def test_shared_reference_nested_div_multiple_selectors_and_reuse(self):
        calls = []

        @renderer.transform('.note', name='note', when='leave', styles=(self.group, self.group))
        def note(ctx):
            calls.append('note')
            return [self.note.wrap(ctx.node['c'][1])]

        @renderer.transform('.box, .panel', name='box', when='leave', styles=(self.group,))
        def box(ctx):
            calls.append('box')

        engine = RenderEngine(note, box)
        doc = self.write('nested.md', '---\ndocx: {styles: {Note: {size-pt: 13}}}\n---\n'
                         ':::: {.box}\n\n::: {.note}\nNested\n:::\n\n::::\n')
        result = Document(BytesIO(render_docx(doc, engine=engine)))
        self.assertEqual(result.paragraphs[0].style.name, 'Note')
        self.assertEqual(result.styles['Note'].font.size.pt, 13)
        self.assertEqual(engine.active_style_sets, ['demo.note'])
        self.assertEqual(calls, ['note', 'box'])
        for name in ('note', 'panel'):
            engine.render(self.write('leaf.md', f'---\nclasses: [{name}]\n---\nTest'))
            self.assertEqual(engine.active_style_sets, ['demo.note'])
        self.assertNotIn('docx', engine.render(self.write('plain.md', 'Plain'))['meta'])
        self.assertEqual(engine.active_style_sets, [])

    def test_parse_does_not_materialize_unrelated_style_defaults(self):
        spaced = StyleSpec('Note  Title', 'paragraph')
        group = StyleSet('alpha.style', (self.note, spaced))
        other = StyleSet('other', (self.note, spaced, StyleSpec('Normal', 'paragraph', options={'size-pt': 38})))

        @renderer.transform('.alpha', name='alpha', when='leave', styles=(group,))
        def alpha(ctx):
            return None

        @renderer.transform('.beta', name='beta', when='leave', styles=(other,))
        def beta(ctx):
            return None

        engine = RenderEngine(alpha, beta)
        source = self.write('source.md', '---\nclasses: [alpha]\n---\nHello')
        self.assertNotIn('docx', engine.parse(source)['meta'])
        doc = Document(BytesIO(render_docx(source, engine=engine)))
        self.assertEqual(engine.active_style_sets, ['alpha.style'])
        self.assertIn('Note  Title', doc.styles)
        self.assertNotEqual(doc.styles['Normal'].font.size, Pt(38))
        self.assertEqual(doc.styles['Note'].font.size.pt, 10)

        # An explicit override of a shared key still selects both owners.
        explicit = self.write('explicit.md', '---\ndocx: {styles: {Note: {size-pt: 12}}}\n---\nText')
        doc = Document(BytesIO(render_docx(explicit, engine=engine)))
        self.assertEqual(engine.active_style_sets, ['alpha.style', 'other'])
        self.assertEqual(doc.styles['Normal'].font.size.pt, 38)
        self.assertEqual(doc.styles['Note'].font.size.pt, 12)

    def test_composition_preserves_leaf_styles_across_nested_assemblies(self):
        @renderer.transform('.note', name='note', when='leave', styles=(self.group,))
        def note(ctx):
            return None

        engine = RenderEngine(note)
        self.write('leaf.md', '---\nclasses: [note]\n---\nHello')
        self.write('bundle.md', '[Leaf](leaf.md){.compose}')
        for name, child in [('parent.md', 'bundle.md'), ('outer.md', 'parent.md')]:
            parent = self.write(name, f'[Entry]({child}){{.compose}}\n')
            doc = Document(BytesIO(render_docx(parent, engine=engine)))
            self.assertEqual(engine.active_style_sets, ['demo.note'])
            self.assertEqual(doc.styles['Note'].font.size.pt, 10)

    def test_auto_registration_is_atomic_for_set_and_key_collisions(self):
        engine = RenderEngine(self.group)
        for other in (StyleSet('demo.note', (StyleSpec('Other'),)),
                      StyleSet('demo.other', (StyleSpec('Note', 'character'),))):
            @renderer.transform('.bad', name='bad', when='leave', styles=(other,))
            def bad(ctx):
                return None

            with self.assertRaisesRegex(ValueError, 'Duplicate style'):
                engine.register(StyleSet('temporary', (StyleSpec('Temporary'),)), bad)
            self.assertNotIn(bad, [rule.callback for rule in engine.rules])
            self.assertEqual(engine.active_style_sets, ['demo.note'])
        engine.register(StyleSet('demo.other', (self.note,)), self.group)
        self.assertEqual(engine.active_style_sets, ['demo.note', 'demo.other'])

    def test_global_registration_wins_in_both_orders(self):
        @renderer.transform('.note', name='note', when='leave', styles=(self.group,))
        def note(ctx):
            return None

        source = self.write('plain.md', 'Plain')
        for first, second in ((note, self.group), (self.group, note)):
            engine = RenderEngine(first)
            engine.register(second)
            engine.register_styles(StyleSpec('Legacy', 'paragraph'))
            styles = engine.render(source)['meta']['docx']['c']['styles']['c']
            self.assertEqual(set(styles), {'Note', 'Legacy'})
            self.assertEqual(engine.active_style_sets, ['demo.note'])

    def test_composition_resolves_later_dependencies_before_first_part(self):
        @renderer.transform('.reader', name='reader', when='leave')
        def reader(ctx):
            options = ctx.styles['Note']
            self.assertEqual(toolkit.plain(options['size-pt']), '10')
            return None

        @renderer.transform('.writer', name='writer', when='leave', styles=(self.group,))
        def writer(ctx):
            return None

        self.write('first.md', '---\nclasses: [reader]\n---\nFirst')
        self.write('last.md', '---\nclasses: [writer]\n---\nLast')
        entry = self.write('doc.md', '[A](first.md){.compose}\n\n[B](last.md){.compose}\n')
        engine = RenderEngine(reader, writer)
        engine.render(entry)
        self.assertEqual(engine.active_style_sets, ['demo.note'])

    def test_style_activation_for_a_class_created_by_pre_render(self):
        group = StyleSet('file.style', (StyleSpec('File', 'paragraph'),))

        @renderer.transform('.file', name='file', when='leave', styles=(group,))
        def file_style(ctx):
            pass

        @hook.pre_render('bind')
        def bind(ctx):
            ctx.ast['blocks'] = [{'t': 'Div', 'c': [['', ['file'], []], ctx.ast['blocks']]}]

        engine = RenderEngine(bind, file_style)
        self.assertNotIn('docx', engine.render(self.write('no.md', 'Text'))['meta'])
        source = self.write('doc.md', '---\nbuild: {pre-render: [bind]}\n---\nText')
        self.assertIn('File', engine.render(source)['meta']['docx']['c']['styles']['c'])
