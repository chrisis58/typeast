"""Keep citeproc file resolution separate from the paths stored in Word properties."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree

from typeast import pandoc, render_docx


CUSTOM = 'docProps/custom.xml'


def properties(package):
    root = etree.fromstring(package.read(CUSTOM))
    return {prop.get('name'): prop[0].text for prop in root}


class CitationPropertyTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix='typeast-citations-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.entry = self.root / 'pages/main.md'
        self.entry.parent.mkdir()
        self.book = self.root / 'readings & 论文%20A.bib'
        self.book.write_text('@book{item,title={Selected},author={Writer},year={2025}}', encoding='utf8')
        self.style = self.entry.with_name('house #1.csl')
        self.style.write_bytes(pandoc(['--print-default-data-file=default.csl'], self.root))
        self.abbr = self.root / 'short names.json'
        self.abbr.write_text('{"default":{"container-title":{}}}', encoding='utf8')

    def test_citeproc_uses_resolved_files_but_properties_keep_the_exact_relative_spelling(self):
        self.book.with_name(self.book.name.replace('%20', ' ')).write_text('bad input', encoding='utf8')
        fields = {'bibliography': '../' + self.book.name, 'csl': './house #1.csl',
                  'citation-abbreviations': 'file:../short%20names.json', 'edition': 'Research & notes'}
        for layout in ('', 'docx: {margin-cm: 2}\n'):
            with self.subTest(layout=bool(layout)):
                header = ''.join(f'{key}: "{value}"\n' for key, value in fields.items())
                self.entry.write_text(f'---\n{header}{layout}---\nSee [@item].', encoding='utf8')
                with ZipFile(BytesIO(render_docx(self.entry))) as package:
                    self.assertIn(b'Selected', package.read('word/document.xml'))
                    self.assertEqual(properties(package), fields)
                    self.assertNotIn(self.root.name.encode(), package.read(CUSTOM))

    def test_empty_map_placeholders_are_not_exported_as_word_properties(self):
        self.entry.write_text('---\nbuild: {read-only: false}\nextra: {kind: sample}\n'
                              'edition: Draft\nempty: ""\n---\nText', encoding='utf8')
        with ZipFile(BytesIO(render_docx(self.entry))) as package:
            self.assertEqual(properties(package), {'edition': 'Draft', 'empty': None})

    def test_preserve_nonempty_property_even_if_a_map_has_the_same_name(self):
        self.entry.write_text('---\nextra: retained\n---\nText', encoding='utf8')
        data = render_docx(self.entry)
        self.entry.write_text('---\nextra: {kind: sample}\n---\nText', encoding='utf8')
        with patch('typeast.engine.docx_writer.pandoc_docx', return_value=data):
            self.assertIs(render_docx(self.entry), data)

    def test_property_name_and_pandoc_value_must_both_match(self):
        # Simulate a template with a different bibliography property and an unrelated
        # field whose text happens to match the resolved filename.
        other = self.entry.with_name('other.bib')
        self.entry.write_text(f"---\nbibliography: '../{self.book.name}'\nedition: '{other}'\n---\n[@item]",
                              encoding='utf8')
        data = render_docx(self.entry)
        self.entry.write_text('---\nbibliography: other.bib\n---\nText', encoding='utf8')
        with patch('typeast.engine.docx_writer.pandoc_docx', return_value=data):
            self.assertIs(render_docx(self.entry), data)

    def test_explicit_absolute_paths_and_file_uris_are_used_but_not_published_as_properties(self):
        self.entry.write_text(f"---\nbibliography: '{self.book}'\ncsl: '{self.style.as_uri()}'\n"
                              f"citation-abbreviations: '{self.abbr.as_posix()}'\nedition: Draft\n---\n[@item]",
                              encoding='utf8')
        with ZipFile(BytesIO(render_docx(self.entry))) as package:
            self.assertIn(b'Selected', package.read('word/document.xml'))
            self.assertEqual(properties(package), {'edition': 'Draft'})
