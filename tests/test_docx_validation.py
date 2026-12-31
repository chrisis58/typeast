"""Check the package envelope before a rendered document can be consumed or saved."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

from typeast import DiagnosticError, render_docx
from typeast.engine.docx_validation import validate_docx


class DocumentPackageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        output = BytesIO()
        Document().save(output)
        cls.good = output.getvalue()
        with ZipFile(BytesIO(cls.good)) as package:
            cls.parts = {name: package.read(name) for name in package.namelist()}

    def pack(self, updates):
        output = BytesIO()
        with ZipFile(output, 'w') as package:
            for name, data in {**self.parts, **updates}.items():
                if data is not None:
                    package.writestr(name, data)
        return output.getvalue()

    def test_requires_valid_manifest_relationships_and_document(self):
        validate_docx(self.good)
        manifest = '[Content_Types].xml'
        rels = '_rels/.rels'
        document = 'word/document.xml'
        body = self.parts[document]
        types = self.parts[manifest]
        links = self.parts[rels]
        for part, data in (
            (manifest, None), (manifest, b'<broken>'),
            (manifest, types.replace(b'/word/document.xml', b'/word/other.xml')),
            (manifest, types.replace(b'document.main+xml', b'template.main+xml')),
            (manifest, types.replace(b'package.relationships+xml', b'package.invalid+xml')),
            (rels, None), (rels, b'<broken>'),
            (rels, links.replace(b'/officeDocument"', b'/other"')),
            (rels, links.replace(b'Target="word/document.xml"', b'TargetMode="External" Target="word/document.xml"')),
            (rels, links.replace(b'word/document.xml', b'word/other.xml')),
            (document, None), (document, b'<broken>'), (document, b'<document><body/></document>'),
            (document, body.replace(b'w:body', b'w:notBody')),
        ):
            with self.subTest(part=part, data=str(data)[:20]):
                with self.assertRaises(DiagnosticError) as failure:
                    validate_docx(self.pack({part: data}))
                self.assertEqual((failure.exception.code, failure.exception.field), ('invalid_docx', part))
        validate_docx(self.pack({rels: links.replace(b'word/document.xml', b'/word/document.xml')}))

    def test_truncated_duplicate_or_bad_crc_is_rejected_even_outside_the_main_document(self):
        name = 'word/media/test.dat'
        data = self.pack({name: b'checksum sentinel'})
        damaged = data.replace(b'checksum sentinel', b'checksum sEntinel')
        duplicate = BytesIO(self.good)
        with self.assertWarns(UserWarning), ZipFile(duplicate, 'a') as archive:
            archive.writestr('word/document.xml', self.parts['word/document.xml'])
        for item in (self.good[:-64], damaged, duplicate.getvalue(), b'', None):
            with self.subTest(size=len(item or b'')):
                with self.assertRaises(DiagnosticError) as caught:
                    validate_docx(item)
                self.assertEqual(caught.exception.code, 'invalid_docx')

    def test_citation_properties_are_optional_but_must_be_readable_when_present(self):
        part = 'docProps/custom.xml'
        with TemporaryDirectory() as temp:
            entry = Path(temp).resolve() / 'body.md'
            entry.write_text('---\nbibliography: refs.bib\n---\nBody', encoding='utf8')
            with patch('typeast.engine.docx_writer.pandoc_docx', return_value=self.good):
                self.assertIs(render_docx(entry), self.good)
            for xml in (b'<broken>', b'<!DOCTYPE Properties><Properties/>'):
                with self.subTest(xml=xml):
                    docx = self.pack({part: xml})
                    with (patch('typeast.engine.docx_writer.pandoc_docx', return_value=docx),
                          self.assertRaises(DiagnosticError) as caught):
                        render_docx(entry)
                    error = caught.exception
                    self.assertEqual((error.code, error.field, error.path), ('invalid_docx', part, str(entry)))

    def test_standalone_docx_writer_checks_its_own_output(self):
        with TemporaryDirectory() as temp:
            entry = Path(temp).resolve() / 'body.md'
            entry.write_text('Body', encoding='utf-8')
            with patch('typeast.engine.docx_writer.pandoc_docx', return_value=b'corrupt'):
                with self.assertRaises(DiagnosticError) as caught:
                    render_docx(entry)
            self.assertEqual((caught.exception.code, caught.exception.path), ('invalid_docx', str(entry)))
