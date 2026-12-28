"""Footnotes resolve embedded pictures against their own DOCX relationships."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx.oxml.ns import qn
from lxml import etree as ET
from PIL import Image

from typeast import DiagnosticError, render_docx
from typeast.engine.docx_writer import _normalize_pictures
from typeast.workspace import init_workspace, publish


NOTES = 'word/footnotes.xml'
LOCAL = 'word/_rels/footnotes.xml.rels'
MAIN = 'word/_rels/document.xml.rels'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'


def relationships(*items):
    root = ET.Element(f'{{{REL}}}Relationships', nsmap={None: REL})
    for attrs in items:
        ET.SubElement(root, f'{{{REL}}}Relationship', attrs)
    return ET.tostring(root)


def package(parts):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return stream.getvalue()


class FootnotePictureTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.entry = self.root / 'main.md'
        self.photo = self.root / 'photo.png'
        Image.new('RGB', (40, 20), 'red').save(self.photo)

    def test_multiple_pictures_share_media_and_keep_the_link(self):
        other = self.root / 'other.png'
        Image.new('RGB', (40, 20), 'blue').save(other)
        self.entry.write_text('---\ndocx: {margin-cm: 2}\n---\n'
                              'Body ![Blue](other.png).[^1]\n\n'
                              '[^1]: ![A](photo.png) ![B](other.png) ![C](photo.png) [site](https://example.org)\n',
                              encoding='utf-8')
        with ZipFile(BytesIO(render_docx(self.entry))) as archive:
            notes = ET.fromstring(archive.read(NOTES))
            ids = [node.get(qn('r:embed')) for node in notes.iter(qn('a:blip'))]
            rels = ET.fromstring(archive.read(LOCAL))
            targets = {r.get('Id'): r.get('Target') for r in rels}
            self.assertEqual(len(targets), len(rels))
            self.assertEqual([archive.read('word/' + targets[rid]) for rid in ids],
                             [self.photo.read_bytes(), other.read_bytes(), self.photo.read_bytes()])
            link = next(notes.iter(qn('w:hyperlink')))
            self.assertEqual(targets[link.get(qn('r:id'))], 'https://example.org')

    def test_native_svg_only_in_a_footnote(self):
        svg = self.root / 'chart.svg'
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20">'
                       '<rect width="40" height="20" fill="red"/></svg>', encoding='utf-8')
        self.entry.write_text('Text.^[See ![Chart](chart.svg)]', encoding='utf-8')
        with ZipFile(BytesIO(render_docx(self.entry))) as archive:
            notes = ET.fromstring(archive.read(NOTES))
            svg_blip = next(notes.iter('{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip'))
            targets = {r.get('Id'): r.get('Target') for r in ET.fromstring(archive.read(LOCAL))}
            self.assertEqual(archive.read('word/' + targets[svg_blip.get(qn('r:embed'))]), svg.read_bytes())
            self.assertNotIn(b'chart.svg', archive.read(NOTES))

    def fixture(self):
        # No source description or Image AST is required to check the relationship.
        image = dict(Id='rId7', Type=OFFICE + 'image', Target='media/one.png')
        notes = ET.Element(qn('w:footnotes'))
        for _ in range(2):
            ET.SubElement(notes, qn('a:blip'), {qn('r:embed'): image['Id']})
        parts = {
            NOTES: ET.tostring(notes),
            MAIN: relationships(image),
            '[Content_Types].xml': b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                   b'<Default Extension="png" ContentType="image/png"/></Types>',
            'word/media/one.png': self.photo.read_bytes(),
        }
        return parts, image

    def test_create_missing_part_once_and_preserve_other_parts(self):
        parts, image = self.fixture()
        repaired = _normalize_pictures(package(parts), {})
        with ZipFile(BytesIO(repaired)) as archive:
            self.assertEqual([dict(r.attrib) for r in ET.fromstring(archive.read(LOCAL))], [image])
            for name, blob in parts.items():
                self.assertEqual(archive.read(name), blob)
        self.assertIs(_normalize_pictures(repaired, {}), repaired)

    def test_existing_footnote_binding_takes_precedence_over_same_id_in_body(self):
        parts, image = self.fixture()
        parts[LOCAL] = relationships(dict(image, Target='/word/media/local.png'))
        parts['word/media/local.png'] = parts.pop('word/media/one.png')
        data = package(parts)
        self.assertIs(_normalize_pictures(data, {}), data)

    def test_linked_images_are_not_converted_to_embedded_images(self):
        parts, _ = self.fixture()
        notes = ET.fromstring(parts[NOTES])
        for blip in notes.iter(qn('a:blip')):
            blip.set(qn('r:link'), blip.attrib.pop(qn('r:embed')))
        parts[NOTES] = ET.tostring(notes)
        data = package(parts)
        self.assertIs(_normalize_pictures(data, {}), data)

    def test_unsafe_relationships_stop_the_writer_with_source_part_and_id(self):
        parts, image = self.fixture()
        self.entry.write_text('Test.', encoding='utf-8')
        for change, field in (
            ({MAIN: relationships()}, LOCAL),
            ({MAIN: relationships(image, image)}, MAIN),
            ({MAIN: relationships(dict(image, Type=OFFICE + 'hyperlink'))}, MAIN),
            ({MAIN: relationships(dict(image, TargetMode='External'))}, MAIN),
            ({MAIN: relationships(dict(image, Target='https://example.org/photo.png'))}, MAIN),
            ({MAIN: relationships(dict(image, Target='media/../document.xml'))}, MAIN),
            ({MAIN: relationships(dict(image, Target='media/%2e%2e/document.xml'))}, MAIN),
            ({LOCAL: relationships(image, image)}, LOCAL),
            ({MAIN: relationships(dict(image, Target='media/missing.png'))}, MAIN),
            ({LOCAL: relationships(dict(image, Type=OFFICE + 'hyperlink'))}, LOCAL),
            ({LOCAL: relationships(dict(image, Target='media/missing.png'))}, LOCAL),
            ({'[Content_Types].xml': parts['[Content_Types].xml'].replace(b'image/png', b'text/plain')},
             '[Content_Types].xml'),
        ):
            with (self.subTest(change=change),
                  patch('typeast.engine.docx_writer.pandoc_docx', return_value=package(parts | change)),
                  self.assertRaises(DiagnosticError) as caught):
                render_docx(self.entry)
            detail = caught.exception.as_dict()
            self.assertEqual((detail['code'], detail['path'], detail['field']),
                             ('invalid_docx', str(self.entry), field))
            self.assertIn('rId7', detail['message'])
            self.assertTrue(detail['hint'])

    def test_malformed_footnote_relationships_preserve_previous_publication(self):
        (self.root / 'work').mkdir()
        init_workspace('.', output_dir=self.root / 'work')
        entry = self.root / 'work' / 'manuscript' / 'main.md'
        output = publish(entry)
        report = output.with_suffix('.build.json')
        previous = output.read_bytes(), report.read_bytes()
        parts, _ = self.fixture()
        parts[LOCAL] = b'<broken>'
        with (patch('typeast.engine.docx_writer.pandoc_docx', return_value=package(parts)),
              self.assertRaises(DiagnosticError) as caught):
            publish(entry)
        self.assertEqual((caught.exception.code, caught.exception.field), ('invalid_docx', LOCAL))
        self.assertEqual((output.read_bytes(), report.read_bytes()), previous)
