"""Behavior checks for template equality, configuration and citation policy."""
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from typeast import RenderEngine, StyleSet, StyleSpec, render_docx, renderer
from typeast.workspace import parse, configure_pandoc, inspect_pipeline, publish, render, render_bytes, WorkspaceEngine
from typeast.workspace.config import find_root


class ConfigurableWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "manuscripts"\noutput-dir = "results"\n')

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_document_api_requires_a_template_even_with_config(self):
        config = self.write('custom.toml', '[tool.typeast]\nentry = "pages/draft.md"\n')
        self.write('pages/draft.md', 'Draft\n')
        for command in (parse, inspect_pipeline, render_bytes, render, publish):
            with self.subTest(command=command.__name__), self.assertRaisesRegex(TypeError, 'source'):
                command(config=config)
        self.assertFalse((self.root / 'output').exists())

    def test_removed_entry_is_rejected_with_an_explicit_source(self):
        from typeast import DiagnosticError

        config = self.write('pyproject.toml', '[tool.typeast]\nentry = "other.md"\n')
        entry = self.write('draft.md', 'Text')
        with self.assertRaises(DiagnosticError) as caught:
            parse(entry, config=config)
        error = caught.exception
        self.assertEqual((error.code, error.field, error.path), ('invalid_workspace', 'entry', str(config)))
        self.assertIn('source', error.hint)

    def test_explicit_template_uses_selected_project_even_inside_another_workspace(self):
        config = self.write('custom.toml', '[tool.typeast]\nsource-root = "pages"\noutput-dir = "results"\n')
        self.write('pages/pyproject.toml', '[tool.typeast]\nsource-root = "different"\n')
        entry = self.write('pages/draft.md', 'Draft\n')
        self.assertEqual(parse(entry, config=config)['blocks'][0]['c'], [{'t': 'Str', 'c': 'Draft'}])
        self.assertEqual(inspect_pipeline(entry, config=config)['source'], str(entry))
        self.assertEqual(Document(BytesIO(render_bytes(entry, config=config))).paragraphs[0].text, 'Draft')
        self.assertEqual(render(entry, config=config), self.root / 'results/intermediate/draft.docx')
        self.assertEqual(publish(entry, config=config), self.root / 'results/draft.docx')

    def test_custom_directories_build_without_plugin_or_identity_files(self):
        entry = self.write('manuscripts/nested/anything.md', '# Portable document\n')
        with patch('typeast.workspace.config.import_module', side_effect=AssertionError('No plugins configured')):
            output = publish(entry)
        self.assertEqual(find_root(entry), self.root)
        self.assertEqual(output, self.root / 'results/nested/anything.docx')
        with ZipFile(output) as z:
            self.assertIn(b'Portable document', z.read('word/document.xml'))
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertNotIn('profile', report)

    def test_paper_setup_sizes_images_before_pandoc_and_writes_word_defaults(self):
        from PIL import Image
        entry = self.write('manuscripts/page.md', """---
docx:
  page-size: A4
  margin-cm: 3
  header-distance-cm: 2.2
  initial-header-style: Header
  compress-images: false
  defaults: {reset: true, font-latin: Arial, font-east-asian: 宋体, language: en-US, language-east-asian: zh-CN}
  grid: {type: lines, line-pitch-pt: 15.6}
  styles:
    Normal: {kerning-pt: 1, widow-control: false}
    Header: {type: paragraph, built-in: true, snap-to-grid: false, border-bottom-pt: 0.5, border-bottom-space-pt: 1}
    Example: {type: paragraph, inherit: false}
---

![](wide.png){width=16cm}
""")
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        doc = Document(publish(entry, skip_hooks={'git-review'}))
        section = doc.sections[0]
        self.assertEqual((section.page_width.twips, section.page_height.twips), (11906, 16838))
        self.assertAlmostEqual(section.header_distance.cm, 2.2, places=2)
        self.assertEqual(section._sectPr.xpath('w:docGrid/@w:linePitch'), ['312'])
        self.assertEqual(section.header.paragraphs[0].style.name, 'Header')
        self.assertTrue(doc.styles['Header'].builtin)
        self.assertIsNone(doc.styles['Example'].base_style)
        self.assertFalse(doc.styles['Normal'].paragraph_format.widow_control)
        self.assertEqual(doc.styles['Normal'].element.xpath('w:rPr/w:kern/@w:val'), ['2'])
        self.assertEqual(doc.styles['Header'].element.xpath('w:pPr/w:snapToGrid/@w:val'), ['0'])
        self.assertEqual(doc.styles['Header'].element.xpath('w:pPr/w:pBdr/w:bottom/@w:space'), ['1'])
        base = doc.styles.element.xpath('w:docDefaults/w:rPrDefault/w:rPr')[0]
        self.assertEqual(base.xpath('w:rFonts/@w:eastAsia'), ['宋体'])
        self.assertEqual(base.xpath('w:rFonts/@w:ascii'), ['Arial'])
        self.assertEqual(base.xpath('w:lang/@w:eastAsia'), ['zh-CN'])
        self.assertEqual(doc.settings.element.xpath('w:doNotAutoCompressPictures/@w:val'), ['1'])
        self.assertAlmostEqual(doc.inline_shapes[0].width.pt, 425, places=1)

    def test_custom_reference_geometry_applies_before_pandoc_and_preserves_template(self):
        from docx.shared import Cm
        from PIL import Image

        reference = Document()
        section = reference.sections[0]
        section.page_width = Cm(23)
        section.left_margin = section.right_margin = Cm(1)
        reference.styles['Normal'].font.name = 'Trebuchet MS'
        entry = self.write('manuscripts/paper.md', '')
        ref = entry.with_name('letter #1%20.docx')
        reference.save(ref)
        initial = ref.read_bytes()
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        for page, width in (('  page-size: A4\n', 11), ('', 13)):
            with self.subTest(page=page):
                entry.write_text("---\ndocx:\n  reference-doc: 'letter #1%20.docx'\n" + page
                                 + "  margin-cm: 5\n---\n\n![](wide.png){width=20cm}\n", encoding='utf8')
                doc = Document(BytesIO(render_bytes(entry)))
                self.assertAlmostEqual(doc.inline_shapes[0].width.cm, width, delta=0.04)
                self.assertEqual(doc.styles['Normal'].font.name, 'Trebuchet MS')
                self.assertEqual(initial, ref.read_bytes())

    def test_physical_and_facing_margins_survive_word_sections(self):
        from PIL import Image

        entry = self.write('manuscripts/paper.md', '')
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        for sides, mirror in (('left: 3, right: 1.5', '0'), ('inside: 3, outside: 1.5', '1')):
            with self.subTest(sides=sides):
                entry.write_text('---\ndocx:\n  page-size: A4\n  margin-cm: {top: 1, bottom: 2, ' + sides
                                 + '}\n---\n\n![](wide.png){width=20cm}\n\n::: section\n\nNext\n\n:::\n',
                                 encoding='utf8')
                doc = Document(BytesIO(render_bytes(entry)))
                self.assertEqual(len(doc.sections), 2)
                self.assertAlmostEqual(doc.inline_shapes[0].width.cm, 16.5, delta=0.04)
                self.assertEqual(doc.settings.element.xpath('w:mirrorMargins/@w:val'), [mirror])
                for section in doc.sections:
                    self.assertEqual([round(x.cm, 2) for x in (section.top_margin, section.bottom_margin,
                                                             section.left_margin, section.right_margin)],
                                     [1, 2, 3, 1.5])

    def test_partial_paper_settings_fit_pictures_and_layout_to_the_same_width(self):
        from docx.shared import Cm, Twips
        from PIL import Image

        entry = self.write('manuscripts/paper.md', '')
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        edge = Cm(5).twips
        for option, size, margins in (
            ('margin-cm: 5', (12240, 15840), (edge,) * 4),
            ('page-size: A4', (11906, 16838), (1440, 1440, 1800, 1800)),
        ):
            with self.subTest(option=option):
                entry.write_text('---\nclasses: [page-layout]\nheader: {left: A, right: B}\n'
                                 f'docx:\n  {option}\n  page-numbering: {{start: 1}}\n'
                                 '  page-number-position: {relative-to: bottom-margin}\n'
                                 '---\n\n![](wide.png){width=25cm}\n\n::: section\n\nNext\n\n:::\n', encoding='utf8')
                doc = Document(BytesIO(render_bytes(entry)))
                width = size[0] - sum(margins[2:])
                self.assertAlmostEqual(doc.inline_shapes[0].width.cm, Twips(width).cm, delta=0.04)
                self.assertEqual(len(doc.sections), 2)
                for section in doc.sections:
                    self.assertEqual((section.page_width.twips, section.page_height.twips), size)
                    self.assertEqual((section.top_margin.twips, section.bottom_margin.twips,
                                      section.left_margin.twips, section.right_margin.twips), margins)
                    self.assertEqual(section.header._element.xpath('.//w:tab[@w:val="right"]/@w:pos'), [str(width)])
                    self.assertEqual(section.footer._element.xpath('.//w:framePr/@w:w'), [str(width)])

    def test_only_missing_reference_dimensions_are_filled_before_conversion(self):
        from docx.enum.section import WD_ORIENT
        from docx.shared import Twips
        from PIL import Image

        entry = self.write('manuscripts/paper.md', '---\ndocx: {reference-doc: base.docx}\n---\n\n'
                           '![](wide.png){width=30cm}\n')
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        ref = entry.with_name('base.docx')
        for landscape, gutter, width, height in (
            (False, 0, None, 13800),
            (True, 500, None, 13800),
            (True, 0, 15500, None),
            (True, 500, 15840, 12240),
        ):
            with self.subTest(landscape=landscape, width=width, height=height):
                reference = Document()
                source = reference.sections[0]
                if landscape:
                    source.orientation = WD_ORIENT.LANDSCAPE
                source.page_width = Twips(width) if width is not None else None
                source.page_height = Twips(height) if height is not None else None
                source.right_margin = source.bottom_margin = None
                source.top_margin = Twips(-1000)
                source.left_margin, source.gutter = Twips(0), Twips(gutter)
                reference.save(ref)
                original = ref.read_bytes()
                doc = Document(BytesIO(render_bytes(entry)))
                self.assertEqual(ref.read_bytes(), original)
                section = doc.sections[0]
                paper_width = width if width is not None else 12240
                self.assertEqual((section.page_width.twips, section.page_height.twips),
                                 (paper_width, height if height is not None else 15840))
                self.assertEqual(section.orientation, source.orientation)
                self.assertEqual((section.left_margin.twips, section.right_margin.twips), (0, 1800))
                self.assertEqual((section.top_margin.twips, section.bottom_margin.twips), (-1000, 1440))
                self.assertEqual(section.gutter.twips, gutter)
                self.assertAlmostEqual(doc.inline_shapes[0].width.cm, Twips(paper_width - 1800 - gutter).cm, delta=0.04)

    def test_layout_without_paper_options_uses_the_same_width_as_pandoc(self):
        from docx.shared import Twips
        from PIL import Image

        @renderer.layout(':root')
        def add_table(ctx):
            ctx.document.add_table(rows=1, cols=1)

        entry = self.write('manuscripts/layout.md', '![](wide.png){width=25cm}\n')
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(add_table))))
        width = Twips(12240 - 2 * 1800)
        self.assertEqual(doc.tables[0].columns[0].width, width)
        self.assertAlmostEqual(doc.inline_shapes[0].width.cm, width.cm, delta=0.04)

    def test_partial_geometry_checks_defaults_without_changing_unconfigured_documents(self):
        from typeast import DiagnosticError

        entry = self.write('manuscripts/paper.md', '---\ndocx: {margin-cm: 11}\n---\nText.')
        with patch('typeast.engine.docx_writer.pandoc_docx', side_effect=AssertionError('late validation')), \
                self.assertRaises(DiagnosticError) as caught:
            render_bytes(entry)
        self.assertEqual((caught.exception.code, caught.exception.field, caught.exception.stage),
                         ('invalid_docx_option', 'docx.margin-cm', 'writer'))
        entry.write_text('Plain.', encoding='utf8')
        with patch('typeast.engine.docx_writer._paper_reference', side_effect=AssertionError('unused reference')):
            self.assertEqual(Document(BytesIO(render_bytes(entry))).paragraphs[0].text, 'Plain.')

    def test_reference_gutter_is_counted_once_for_pictures_headers_and_page_numbers(self):
        from docx.oxml import OxmlElement
        from docx.shared import Cm
        from PIL import Image

        entry = self.write('manuscripts/paper.md', '')
        ref = entry.with_name('reference.docx')
        Image.new('RGB', (640, 200), 'black').save(entry.with_name('wide.png'))
        for setting, override, side in (
            (None, '', True),
            ('off', '  page-size: A4\n', True),
            ('0', '  margin-cm: {top: 2, bottom: 2, inside: 3, outside: 1}\n', True),
            ('', '  margin-cm: 2\n', False),
            ('true', '  page-size: A4\n  margin-cm: 2\n', False),
        ):
            with self.subTest(setting=setting, override=override):
                reference = Document()
                original = reference.sections[0]
                original.page_width, original.page_height = Cm(21), Cm(29.7)
                original.left_margin = original.right_margin = original.gutter = Cm(2)
                if setting is not None:
                    flag = OxmlElement('w:gutterAtTop')
                    if setting:
                        flag.set(qn('w:val'), setting)
                    reference.settings.element.append(flag)
                reference.save(ref)
                initial = ref.read_bytes()
                entry.write_text('---\nclasses: [page-layout]\nheader: {left: A, right: B}\n'
                                 'docx:\n  reference-doc: reference.docx\n' + override
                                 + '  page-numbering: {start: 1}\n'
                                 '  page-number-position: {relative-to: bottom-margin}\n'
                                 '---\n\n![](wide.png){width=20cm}\n\n::: section\n\nNext\n\n:::\n', encoding='utf8')
                doc = Document(BytesIO(render_bytes(entry)))
                self.assertEqual(ref.read_bytes(), initial)
                self.assertEqual(len(doc.sections), 2)
                self.assertAlmostEqual(doc.inline_shapes[0].width.cm, 15 if side else 17, delta=0.04)
                for section in doc.sections:
                    self.assertEqual((section.page_width.twips, section.page_height.twips),
                                     (Cm(21).twips, Cm(29.7).twips))
                    self.assertEqual(section.gutter.twips, Cm(2).twips)
                    expected = (3, 1) if 'inside' in override else (2, 2)
                    self.assertEqual((section.left_margin.twips, section.right_margin.twips),
                                     tuple(Cm(x).twips for x in expected))
                    width = section.page_width - section.left_margin - section.right_margin
                    twips = str(round((width - (section.gutter if side else 0)) / 635))
                    self.assertEqual(section.header._element.xpath('.//w:tab[@w:val="right"]/@w:pos'), [twips])
                    self.assertEqual(section.footer._element.xpath('.//w:framePr/@w:w'), [twips])

    def test_inherited_dimensions_are_validated_before_pandoc_or_output_replacement(self):
        from docx.oxml import OxmlElement
        from docx.shared import Cm
        from typeast import DiagnosticError

        entry = self.write('manuscripts/paper.md', '')
        ref = entry.with_name('reference.docx')
        target = self.write('results/paper.docx', 'Previous document')
        report = self.write('results/paper.build.json', 'Previous report')
        for margin, top, gutter, at_top, override in (
            (10.5, 2, 0, False, '  page-size: A4\n'),
            (11, 2, 0, False, '  page-size: A4\n'),
            (2, 15, 0, False, '  page-size: A4\n'),
            (10, 2, 2, False, '  page-size: A4\n'),
            (2, 14, 2, True, '  page-size: A4\n'),
            (2, 2, 2, False, '  page-size: A4\n  margin-cm: 10\n'),
            (14, 2, 2, False, ''),
        ):
            with self.subTest(margin=margin, top=top, gutter=gutter, override=override):
                reference = Document()
                section = reference.sections[0]
                section.page_width, section.page_height = Cm(29.7), Cm(42)
                section.left_margin = section.right_margin = Cm(margin)
                section.top_margin = section.bottom_margin = Cm(top)
                section.gutter = Cm(gutter)
                if at_top:
                    reference.settings.element.append(OxmlElement('w:gutterAtTop'))
                reference.save(ref)
                entry.write_text('---\ndocx:\n  reference-doc: reference.docx\n' + override + '---\n\nText.',
                                 encoding='utf8')
                with patch('typeast.engine.docx_writer.pandoc_docx', side_effect=AssertionError('late check')), \
                        self.assertRaises(DiagnosticError) as caught:
                    publish(entry)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.path),
                                 ('invalid_docx_option', 'writer', str(entry)))
                self.assertEqual(error.field, 'docx.margin-cm' if 'margin-cm' in override else 'docx.reference-doc')
                self.assertEqual(target.read_bytes(), b'Previous document')
                self.assertEqual(report.read_bytes(), b'Previous report')

    def test_unusable_page_geometry_and_damaged_reference_produce_writer_diagnostics(self):
        from typeast import DiagnosticError
        entry = self.write('manuscripts/paper.md', '')
        entry.with_name('bad.docx').write_bytes(b'bad')
        for option, code, field in (('margin-cm: 11', 'invalid_docx_option', 'docx.margin-cm'),
                                    ('reference-doc: bad.docx', 'invalid_resource', 'docx.reference-doc')):
            with self.subTest(option=option):
                entry.write_text(f'---\ndocx:\n  page-size: A4\n  {option}\n---\n\nText.', encoding='utf8')
                with self.assertRaises(DiagnosticError) as caught:
                    render_bytes(entry)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.path, error.field),
                                 (code, 'writer', str(entry), field))

    def test_page_setup_rejects_invalid_values(self):
        for option in ('page-size: invalid', 'grid: {line-pitch-pt: 0}', 'grid: {type: wrong}',
                       'defaults: {reset: "true"}', 'compress-images: 1', 'header-distance-cm: -1',
                       'styles: {Normal: {built-in: 1}}', 'styles: {Normal: {inherit: 1}}'):
            with self.subTest(option=option):
                entry = self.write('manuscripts/doc.md', f'---\ndocx:\n  {option}\n---\nExample')
                with self.assertRaisesRegex(ValueError, 'docx'):
                    publish(entry, skip_hooks={'git-review'})

    def test_font_color_overrides_reference_theme_without_plugin(self):
        reference = Document()
        theme = {'val': '4472C4', 'themeColor': 'accent1', 'themeShade': 'BF', 'themeTint': '99'}
        for name in ('Heading 1', 'Heading 2'):
            color = reference.styles[name].element.get_or_add_rPr().get_or_add_color()
            for key, value in theme.items():
                color.set(qn(f'w:{key}'), value)
        entry = self.write('manuscripts/colors.md',
            "---\ndocx:\n  reference-doc: reference.docx\n  styles:\n"
            "    Heading 1: {font-color: '#aBc012'}\n"
            "    Highlighted: {type: character, font-color: '123456'}\n---\n# Title\n")
        reference.save(entry.with_name('reference.docx'))
        doc = Document(publish(entry))
        heading = doc.styles['Heading 1']
        self.assertEqual(str(heading.font.color.rgb), 'ABC012')
        self.assertEqual(dict(heading.element.get_or_add_rPr().color.attrib), {qn('w:val'): 'ABC012'})
        unchanged = doc.styles['Heading 2'].element.get_or_add_rPr().color
        self.assertEqual(dict(unchanged.attrib), {qn(f'w:{key}'): value for key, value in theme.items()})
        self.assertEqual(str(doc.styles['Highlighted'].font.color.rgb), '123456')

    def test_invalid_font_color_reports_config_path(self):
        entry = self.write('manuscripts/colors.md',
            "---\ndocx:\n  styles:\n    Normal: {font-color: 'blue'}\n---\nText\n")
        with self.assertRaisesRegex(ValueError, r'docx\.styles\.Normal\.font-color: expected'):
            publish(entry)

    def test_explicit_configuration_does_not_require_conventional_workspace_name(self):
        (self.root / 'pyproject.toml').unlink()
        config = self.write('custom.toml', '[tool.typeast]\nsource-root = "manuscripts"\noutput-dir = "exported"\n')
        entry = self.write('manuscripts/source.md', '# Explicit config\n')
        self.assertEqual(publish(entry, config=config), self.root / 'exported/source.docx')

    def test_word_update_obeys_setting_for_any_filename_and_body(self):
        for filename in ('layout.md', 'layout-review.md', 'arbitrary.md'):
            for body in ('# Document', '[Child](child.md){.compose}'):
                for enabled in (True, False):
                    with self.subTest(filename=filename, body=body, enabled=enabled):
                        self.write('manuscripts/child.md', '# Child\n')
                        queue = '[word-update]' if enabled else '[]'
                        entry = self.write('manuscripts/' + filename,
                            f'---\nbuild:\n  pre-publish: {queue}\n---\n{body}\n')
                        def update(data, **kwargs):
                            return data, {'status': 'passed'}
                        with patch('typeast.workspace.word.update_with_word', side_effect=update) as word:
                            publish(entry)
                            self.assertEqual(word.call_count, int(enabled))

    def test_defaults_includes_and_local_false_are_respected(self):
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "manuscripts"\ndefaults = "config/style.yml"\n')
        self.write('config/base.yml', 'build:\n  pre-publish: [word-update]\ndocx: {styles: {Normal: {bold: true}}}\n')
        self.write('config/style.yml', 'include: base.yml\n')
        entry = self.write('manuscripts/entry.md', '---\nbuild:\n  pre-publish: []\n---\n# Entry\n')
        engine = WorkspaceEngine(self.root, entry)
        tree = engine.render(entry)
        self.assertEqual(engine.pre_publish, ())
        self.assertTrue(tree['meta']['docx']['c']['styles']['c']['Normal']['c']['bold']['c'])

    def test_registered_styles_resolve_before_parts_and_merge_all_override_layers(self):
        style = StyleSpec('Plugin Body', 'paragraph', display_name='插件正文', options={
            'line-spacing-pt': 20, 'font-latin': 'Times New Roman', 'font-east-asian': '宋体',
        })

        @renderer.transform('.style-reader', name='style-reader', when='leave')
        def reader(ctx):
            definition = ctx.styles[style.key]
            self.assertEqual(ctx.styles.display_name(style), '测试正文')
            self.assertNotIn('line-spacing-pt', definition)
            return None

        @renderer.transform('.style-writer', name='style-writer', when='leave',
                            styles=(StyleSet('plugin.body', (style,)),))
        def writer(ctx):
            return [style.wrap(ctx.node['c'][1])]

        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     'output-dir = "results"\n'
                                     'defaults = "defaults.yml"\n')
        self.write('defaults.yml', 'docx: {styles: {Plugin Body: {line-spacing-pt: 22}}}\n')
        self.write('manuscripts/override.yml', 'docx: {styles: {Plugin Body: {font: Arial}}}\n')
        read = self.write('manuscripts/reader.md', '---\nclasses: [style-reader]\n---\n\nEarlier.\n')
        self.write('manuscripts/writer.md', '---\nclasses: [style-writer]\n---\n\nWritten.\n')
        source = self.write('manuscripts/entry.md', '---\ninclude: override.yml\n'
                            'docx: {styles: {Plugin Body: {line-spacing: 1.25, display-name: 测试正文}}}\n---\n\n'
                            '[Read](reader.md){.compose}\n\n[Write](writer.md){.compose}\n')
        engine = WorkspaceEngine(self.root, source)
        engine.register(reader, writer)
        self.assertNotIn('docx', engine.parse(read)['meta'])
        doc = Document(BytesIO(render_docx(source, engine=engine)))
        paragraph = next(p for p in doc.paragraphs if p.text == 'Written.')
        self.assertEqual(paragraph.style.name, '测试正文')
        self.assertEqual(paragraph.style.font.name, 'Arial')
        self.assertEqual(paragraph.style.paragraph_format.line_spacing, 1.25)

    def test_display_name_preserves_style_id_and_applied_paragraph(self):
        path = self.write('manuscripts/entry.md', '::: {custom-style="My Body"}\nExample.\n:::\n')
        original = Document(publish(path)).paragraphs[0].style
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     'output-dir = "results"\n'
                                     'defaults = "format.yml"\n')
        self.write('format.yml', 'docx:\n  styles:\n    My Body:\n      display-name: 报告正文\n')
        renamed = Document(publish(path)).paragraphs[0].style
        self.assertEqual(renamed.name, '报告正文')
        self.assertEqual(renamed.style_id, original.style_id)
        self.assertFalse(renamed.element.xpath('w:aliases'))

    def test_docx_hook_needs_no_transform_hooks(self):
        from io import BytesIO
        from types import SimpleNamespace
        from docx import Document
        entry = self.write('manuscripts/report.md', '---\nbuild: {post-render: [sample]}\n---\n# Custom processing\n')
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     'plugins = [{ factory = "custom::processor" }]\n')
        from typeast import hook

        @hook.post_render('sample')
        def finish(ctx):
            document = Document(BytesIO(ctx.data))
            document.core_properties.subject = 'processed by application'
            output = BytesIO()
            document.save(output)
            ctx.report['custom_processor'] = 'passed'
            return output.getvalue()
        factory = lambda root, options: SimpleNamespace(install=lambda engine: engine.register(finish))
        with patch('typeast.workspace.pipeline.load_callable', return_value=factory):
            output = publish(entry)
        self.assertEqual(Document(output).core_properties.subject, 'processed by application')
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(report['hooks']['post-render'][0]['sample']['report']['custom_processor'], 'passed')

    def test_transform_only_plugin_needs_no_postprocessing_hooks(self):
        from docx import Document
        self.write('src/custom/__init__.py', """from typeast import renderer

@renderer.transform(".custom", name="custom", when="leave")
def replace_text(ctx):
    return [{"t": "Para", "c": [{"t": "Str", "c": "Custom transform output"}]}]

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(replace_text)
""")
        entry = self.write('manuscripts/report.md', '---\nclasses: [custom]\n---\nInput\n')
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     '[[tool.typeast.plugins]]\n'
                                     'path = "src"\nfactory = "custom::Plugin"\n')
        output = publish(entry)
        self.assertIn('Custom transform output', [p.text for p in Document(output).paragraphs])
