"""The core writer removes source descriptions without editing the image or its alt text."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from lxml import etree
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from typeast.engine import render_docx
from typeast.engine.docx_writer import _normalize_picture_descriptions


class PictureDescriptionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.image = self.root / '示意 图.png'
        info = PngInfo()
        info.add_text('Author', 'Synthetic example')
        Image.new('RGB', (40, 20), 'blue').save(self.image, pnginfo=info)

    def test_core_writer_preserves_alt_title_caption_relationships_and_media(self):
        original = self.image.read_bytes()
        source = self.root / 'main.md'
        for config in ('', '---\ndocx: {margin-cm: 2}\n---\n'):
            with self.subTest(layout=bool(config)):
                source.write_text(config + '![Figure caption](<示意 图.png> "A title"){#diagram}\n\n'
                                  'Inline ![Alt & detail](<示意 图.png>) and ![](<示意 图.png>).\n\n'
                                  'See this note.^[Inside ![Note](<示意 图.png>)]\n', encoding='utf-8')
                with ZipFile(BytesIO(render_docx(source))) as package:
                    self.assertEqual(self.image.read_bytes(), original)
                    media = [package.read(n) for n in package.namelist() if n.startswith('word/media/')]
                    self.assertTrue(media)
                    self.assertTrue(all(blob == original for blob in media))
                    for part, expected in [('document', ['Figure caption', 'Alt & detail', '']), ('footnotes', ['Note'])]:
                        xml = etree.fromstring(package.read(f'word/{part}.xml'))
                        props = list(xml.iter(qn('wp:docPr')))
                        self.assertEqual([p.get('descr', '') for p in props], expected)
                        if part == 'document':
                            self.assertEqual(props[0].get('title'), 'A title')
                            self.assertIn('Figure caption', ''.join(xml.itertext()))
                        pictures = list(xml.iter(qn('pic:cNvPr')))
                        self.assertEqual(len(pictures), len(expected))
                        self.assertTrue(all('descr' not in p.attrib for p in pictures))
                        # Pandoc may leave footnote image IDs in the main document's relationships.
                        if part == 'footnotes':
                            continue
                        rels = etree.fromstring(package.read('word/_rels/document.xml.rels'))
                        targets = {rel.get('Id'): rel.get('Target') for rel in rels}
                        for blip in xml.iter(qn('a:blip')):
                            target = targets[blip.get(qn('r:embed'))]
                            self.assertEqual(package.read('word/' + target), original)

    def test_only_exact_sources_on_embedded_pictures_are_removed(self):
        doc = Document()
        src = self.image.resolve().as_uri()
        for description in (src, 'Custom description', src):
            doc.add_picture(str(self.image))
            drawing = doc.inline_shapes[-1]._inline
            drawing.docPr.set('descr', src)  # Author-supplied alt may itself look like a path.
            drawing.find('.//' + qn('pic:cNvPr')).set('descr', description)
        blip = drawing.find('.//' + qn('a:blip'))
        blip.set(qn('r:link'), blip.attrib.pop(qn('r:embed')))
        stream = BytesIO()
        doc.save(stream)
        tree = {'blocks': [{'t': 'Image', 'c': [['', [], []], [], [src, '']]}]}
        data = _normalize_picture_descriptions(stream.getvalue(), tree)
        with ZipFile(stream) as original, ZipFile(BytesIO(data)) as package:
            self.assertEqual(package.namelist(), original.namelist())
            for name in original.namelist():
                if name != 'word/document.xml':
                    self.assertEqual(package.read(name), original.read(name))
            root = etree.fromstring(package.read('word/document.xml'))
            self.assertEqual([p.get('descr') for p in root.iter(qn('wp:docPr'))], [src] * 3)
            self.assertEqual([p.get('descr') for p in root.iter(qn('pic:cNvPr'))],
                             [None, 'Custom description', src])
        self.assertIs(_normalize_picture_descriptions(data, tree), data)
