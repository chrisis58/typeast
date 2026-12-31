"""Core metadata include behavior, exercised through real Pandoc and DOCX output."""
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from lxml import etree as ET
from typeast import RenderEngine, Template, nodes, render_docx, toolkit
from typeast.workspace import configure_pandoc


class MetadataIncludeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_alias_locations_cover_defaults_frontmatter_and_included_yaml(self):
        from typeast import DiagnosticError, ParameterLoader

        raw = 'a: &item one\nb: *item\n'
        source = self.write('chapter.md', '\n  \n---\n' + raw + '---\nChapter')
        defaults = self.write('defaults.yml', raw)
        plain = self.write('plain.md', 'Document')
        included = self.write('included.md', '---\ninclude: defaults.yml\n---\nBody')
        for path, settings, owner, line in [(plain, defaults, defaults, 2), (source, None, source, 5),
                                             (included, None, defaults, 2)]:
            with self.subTest(path=path), self.assertRaises(DiagnosticError) as caught:
                ParameterLoader(defaults=settings).load(path)
            error = caught.exception
            self.assertEqual((error.code, error.path), ('invalid_template', str(owner.resolve())))
            self.assertEqual((error.line, error.column, error.field), (line, 4, 'b'))
            self.assertIn('include', error.hint)

    def load(self, header):
        path = self.write('entry.md', '---\n' + header + '\n---\nBody text\n')
        return Template.load(path)

    def test_literal_text_is_not_interpreted_as_markdown(self):
        template = self.load('description: |\n  1. Alpha\n  2. **Beta**')
        self.assertEqual(template.params['description'], '1. Alpha\n2. **Beta**\n')

    def test_local_values_override_deeply_without_losing_siblings(self):
        self.write('style.yml', 'docx:\n  styles:\n    Normal:\n      size-pt: 9\n      bold: true\n  margin-cm: 3\nenabled: true\nitems: [one, two]\n')
        template = self.load('include: style.yml\ndocx:\n  styles:\n    Normal:\n      size-pt: 14\nenabled: false\nitems: []')
        docx = template.params['docx']
        self.assertEqual(toolkit.plain(docx['styles']['Normal']['size-pt']), '14')
        self.assertTrue(docx['styles']['Normal']['bold'])
        self.assertEqual(toolkit.plain(docx['margin-cm']), '3')
        self.assertEqual(template.params['enabled'], False)
        self.assertEqual(template.params['items'], [])
        self.assertNotIn('include', template.params)

    def test_multiple_files_and_nested_relative_includes(self):
        self.write('config/base.yaml', 'include: nested/colors.yml\ntitle: Base\n')
        self.write('config/nested/colors.yml', 'theme: {color: blue, size: large}\nitems: [base]\n')
        self.write('last.YML', 'title: Last\ntheme: {color: red}\nitems: [last]\n')
        template = self.load('include: [config/base.yaml, last.YML]')
        self.assertEqual(toolkit.plain(template.params['title']), 'Last')
        theme = template.params['theme']
        self.assertEqual(toolkit.plain(theme['color']), 'red')
        self.assertEqual(toolkit.plain(theme['size']), 'large')
        self.assertEqual([toolkit.plain(x) for x in template.params['items']], ['last'])

    def test_shared_dependency_is_allowed_without_false_cycle(self):
        self.write('shared.yml', 'shared: true')
        self.write('a.yml', 'include: shared.yml\na: true')
        self.write('b.yml', 'include: shared.yml\nb: true')
        self.assertTrue(self.load('include: [a.yml, b.yml]').params['shared'])

    def test_cycle_reports_the_reference_chain(self):
        self.write('a.yml', 'include: nested/b.yaml')
        self.write('nested/b.yaml', 'include: ../a.yml')
        with self.assertRaisesRegex(ValueError, r'Circular YAML include: .*a.yml.*b.yaml.*a.yml'):
            self.load('include: a.yml')

    def test_missing_file_and_invalid_suffix(self):
        with self.assertRaisesRegex(ValueError, 'does not exist: .*missing.yml'):
            self.load('include: missing.yml')
        self.write('config.txt', 'title: Wrong extension')
        with self.assertRaisesRegex(ValueError, r'\.yaml or \.yml'):
            self.load('include: config.txt')

    def test_include_type_and_empty_path_are_rejected(self):
        for value in ('true', '12', '{}', '[true]', '[""]', 'null'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'include must be'):
                self.load('include: ' + value)

    def test_nonmapping_and_invalid_yaml_are_rejected(self):
        for content, message in (('- one\n- two', 'must be a mapping'),
                                 ('value: [unclosed', 'invalid YAML'),
                                 ('1: value', 'names must be strings')):
            self.write('bad.yml', content)
            with self.subTest(content=content), self.assertRaisesRegex(ValueError, message):
                self.load('include: bad.yml')

    def test_bom_document_markers_empty_file_and_literal_filename(self):
        self.write('配置 _[a].yaml', '\ufeff---\ntitle: "*Example*"\n...\n')
        self.write('empty.yml', '')
        template = self.load('include: ["配置 _[a].yaml", empty.yml]')
        self.assertEqual(template.params['title'], '*Example*')

    def test_included_class_is_used_before_expansion(self):
        self.write('assembly.yml', 'classes: [article]\ntitle: Assembly')
        self.write('chapter.md', '# Included chapter\n\nBody')
        source = self.write('entry.md', '---\ninclude: assembly.yml\n---\n\n[Chapter](chapter.md){.compose}\n')
        tree = RenderEngine().render(source)
        self.assertIn('Included chapter', [toolkit.plain(header[2]) for header in nodes(tree['blocks'], 'Header')])
        self.assertEqual(toolkit.plain(tree['meta']['title']), 'Assembly')

    def test_parse_resolves_includes_and_preserves_typed_metadata(self):
        self.write('style.yml', 'title: "001"\nitems: []\nflag: false\n')
        source = self.write('entry.md', '---\ninclude: style.yml\n---\n\n# Body\n')
        tree = RenderEngine().parse(source)
        self.assertEqual(toolkit.plain(tree['meta']['title']), '001')
        self.assertEqual(tree['meta']['flag'], {'t': 'MetaBool', 'c': False})
        self.assertEqual(tree['meta']['items'], {'t': 'MetaList', 'c': []})
        self.assertNotIn('include', tree['meta'])

    def test_included_styles_reach_actual_docx(self):
        self.write('style.yaml', 'docx:\n  styles:\n    Normal:\n      size-pt: 9\n      bold: true\n')
        source = self.write('entry.md', '---\ninclude: style.yaml\ndocx:\n  styles:\n    Normal:\n      size-pt: 14\n---\n\nExample text\n')
        data = render_docx(source)
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with ZipFile(BytesIO(data)) as z:
            styles = ET.fromstring(z.read('word/styles.xml'))
        self.assertEqual(styles.xpath('.//w:style[w:name/@w:val="Normal"]/w:rPr/w:sz/@w:val', namespaces=ns), ['28'])
        self.assertTrue(styles.xpath('.//w:style[w:name/@w:val="Normal"]/w:rPr/w:b', namespaces=ns))
