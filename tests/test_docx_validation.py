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

    def chart_parts(self, *, story='document', external=False, cache_only=False):
        """A custom part name and a deliberately opaque worksheet payload."""
        chart = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
        rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        relationships = '{http://schemas.openxmlformats.org/package/2006/relationships}'
        override = '{http://schemas.openxmlformats.org/package/2006/content-types}Override'
        types = ET.fromstring(self.parts['[Content_Types].xml'])
        ET.SubElement(types, override, PartName='/word/plots/plot.xml',
                      ContentType='application/vnd.openxmlformats-officedocument.drawingml.chart+xml')
        if not cache_only and not external:
            ET.SubElement(types, '{http://schemas.openxmlformats.org/package/2006/content-types}Default',
                          Extension='xlsx', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        owner = f'word/{story}.xml'
        links = ET.Element(relationships + 'Relationships')
        if story == 'document':
            source = ET.fromstring(self.parts[owner])
            parent = source.find('{*}body')
            links = ET.fromstring(self.parts['word/_rels/document.xml.rels'])
        else:
            ET.SubElement(types, override, PartName='/' + owner,
                          ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml')
            source = parent = ET.Element('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hdr')
        for _ in range(2):
            ET.SubElement(parent, f'{{{chart}}}chart', {f'{{{rel}}}id': 'plot'})
        ET.SubElement(links, relationships + 'Relationship', Id='plot',
                      Type=rel + '/chart', Target='plots/plot.xml')
        root = ET.Element(f'{{{chart}}}chartSpace')
        parts = {'[Content_Types].xml': ET.tostring(types), owner: ET.tostring(source),
                 f'word/_rels/{story}.xml.rels': ET.tostring(links)}
        if not cache_only:
            ET.SubElement(root, f'{{{chart}}}externalData', {f'{{{rel}}}id': 'data'})
            data = ET.Element(relationships + 'Relationships')
            attrs = {'TargetMode': 'External', 'Target': 'https://example.invalid/sheet.xlsx'} if external else {
                'Target': '../embeddings/Report%20data.xlsx'}
            ET.SubElement(data, relationships + 'Relationship', Id='data', Type=rel + '/package', **attrs)
            parts['word/plots/_rels/plot.xml.rels'] = ET.tostring(data)
            if not external:
                parts['word/embeddings/Report data.xlsx'] = b'content belongs to the author'
        parts['word/plots/plot.xml'] = ET.tostring(root)
        return parts

    def test_chart_relationships_are_local_to_their_owner_and_read_only(self):
        for args in ({}, {'cache_only': True}, {'external': True}, {'story': 'header1'}):
            with self.subTest(options=args):
                data = self.pack(self.chart_parts(**args))
                self.assertIs(validate_docx(data), data)
        parts = self.chart_parts()
        rels = 'word/plots/_rels/plot.xml.rels'
        parts[rels] = parts[rels].replace(b'../embeddings/', b'/word/embeddings/')
        validate_docx(self.pack(parts))

    def test_embedded_data_needs_a_package_type_but_can_use_a_part_override(self):
        parts = self.chart_parts()
        manifest = '[Content_Types].xml'
        types = ET.fromstring(parts[manifest])
        default = types.find("{*}Default[@Extension='xlsx']")
        types.remove(default)
        with self.assertRaises(DiagnosticError) as caught:
            validate_docx(self.pack({**parts, manifest: ET.tostring(types)}))
        self.assertEqual((caught.exception.code, caught.exception.field), ('invalid_docx', manifest))
        self.assertIn('Report data.xlsx', caught.exception.message)

        ET.SubElement(types, '{http://schemas.openxmlformats.org/package/2006/content-types}Override',
                      PartName='/word/embeddings/Report data.xlsx', ContentType=default.get('ContentType'))
        validate_docx(self.pack({**parts, manifest: ET.tostring(types)}))

    def test_chart_diagnostics_locate_the_damaged_part(self):
        parts = self.chart_parts()
        main = 'word/_rels/document.xml.rels'
        data = 'word/plots/_rels/plot.xml.rels'
        plot = 'word/plots/plot.xml'
        manifest = '[Content_Types].xml'
        links = ET.fromstring(parts[data])
        links.append(ET.fromstring(ET.tostring(links[0])))
        for field, updates in (
            (main, {plot: None}), (main, {main: None}),
            (main, {main: parts[main].replace(b'/chart"', b'/image"')}),
            (data, {data: None}), (data, {data: ET.tostring(links)}),
            (data, {'word/embeddings/Report data.xlsx': None}),
            (data, {data: parts[data].replace(b'/package"', b'/image"')}),
            (plot, {plot: b'<broken>'}), (plot, {plot: b'<wrong/>'}),
            (manifest, {manifest: parts[manifest].replace(b'chart+xml', b'invalid+xml')}),
        ):
            with self.subTest(field=field, changes=list(updates)):
                with self.assertRaises(DiagnosticError) as caught:
                    validate_docx(self.pack({**parts, **updates}), path='entry.md')
                self.assertEqual((caught.exception.code, caught.exception.field, caught.exception.path),
                                 ('invalid_docx', field, 'entry.md'))
        with self.assertRaises(DiagnosticError) as header:
            validate_docx(self.pack({**self.chart_parts(story='header1'), plot: None}))
        self.assertEqual(header.exception.field, 'word/_rels/header1.xml.rels')
        header_only = self.chart_parts(story='header1')
        header_only[manifest] = header_only[manifest].replace(b'chart+xml', b'invalid+xml')
        with self.assertRaises(DiagnosticError) as missing_type:
            validate_docx(self.pack(header_only))
        self.assertEqual(missing_type.exception.field, manifest)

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
