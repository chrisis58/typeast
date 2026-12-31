"""SVG metadata controls PNG output through the normal build pipeline."""
from io import BytesIO
import json
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.shared import Cm
from typeast import RenderEngine, nodes, toolkit
from typeast.workspace import publish, parse, configure_pandoc, render
from typeast.builtins.hooks.svg_rasterize import local_svg, read_svg


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">'
       '%s<rect width="80" height="40" fill="steelblue" /></svg>')
QUEUE = 'build:\n  pre-render: [svg-rasterize]\n'


class SvgRasterizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, text, *, encoding='utf-8'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding=encoding)
        return path

    def write_svg(self, name, attributes=None):
        metadata = '' if attributes is None else (
            f'<metadata><mr:raster xmlns:mr="urn:typeast:svg" {attributes}/></metadata>')
        return self.write(name, SVG % metadata)

    def test_composed_build_embeds_sized_png(self):
        entry = self.write('entry.md', f'---\n{QUEUE}---\n[Chapter](nested/body.md){{.compose}}\n')
        self.write('nested/body.md', '![Flow](<figures/示意 图.SVG>)\n\n'
                   '<img src="figures/示意%20图.SVG" alt="Flow detail" data-docx-width="8cm" />\n\n'
                   '![Default](figures/default.svg)\n\n'
                   '![Exact](figures/exact.svg)\n\n'
                   '![Physical size](figures/physical.svg)\n')
        svg = self.write_svg('nested/figures/示意 图.SVG', 'width="480" docx-width="6cm"')
        original = svg.read_bytes()
        self.write_svg('nested/figures/default.svg')
        self.write_svg('nested/figures/exact.svg', 'width="300" height="100"')
        physical = (SVG % '').replace('viewBox="0 0 80 40"', 'width="1in" height="0.5in"')
        self.write('nested/figures/physical.svg', '<?xml version="1.0" encoding="UTF-16"?>' + physical,
                   encoding='utf-16')

        output = publish(entry, skip_hooks={'git-review'})
        tree = RenderEngine().parse(entry)
        self.assertEqual(svg.read_bytes(), original)
        targets = [image[2][0] for image in nodes(tree, 'Image')]
        self.assertTrue(any('.SVG' in target for target in targets))
        self.assertFalse(any(target.startswith('data:image/png') for target in targets))
        data = output.read_bytes()
        with ZipFile(BytesIO(data)) as archive:
            xml = archive.read('word/document.xml')
            self.assertNotIn(b'data:image/png', xml)
            self.assertIn(b'descr="Flow detail"', xml)
            media = [archive.read(name) for name in archive.namelist() if name.startswith('word/media/')]
        self.assertEqual(len(media), 4)
        self.assertTrue(all(image.startswith(b'\x89PNG\r\n\x1a\n') for image in media))
        self.assertCountEqual([unpack('>II', image[16:24]) for image in media],
                              [(480, 240), (80, 40), (300, 100), (96, 48)])
        first, second, *_ = Document(BytesIO(data)).inline_shapes
        self.assertAlmostEqual(first.width, Cm(6), delta=635)
        self.assertAlmostEqual(first.height, Cm(3), delta=635)
        self.assertAlmostEqual(second.width, Cm(8), delta=635)

    def test_only_typeast_raster_metadata_applies(self):
        tag = '<raster xmlns="urn:typeast:svg" width="480" docx-width="6cm"/>'
        other = tag.replace('urn:typeast:svg', 'urn:example:svg')

        def example(tags):
            return self.write('figure.svg', SVG % f'<metadata>{tags}</metadata>')

        self.assertEqual(read_svg(example(other))[1:], ({}, []))
        _, options, dimensions = read_svg(example(other + tag))
        self.assertEqual(options, {'width': 480})
        self.assertTrue(dimensions)
        with self.assertRaisesRegex(ValueError, 'at most one raster'):
            read_svg(example(tag + tag))

    def test_ignored_settings_warn_once_per_file_and_report_embedded_dimensions(self):
        old = '<raster xmlns="urn:example:svg" width="480"/>'
        good = '<raster xmlns="urn:typeast:svg" width="300"/>'
        self.write('old.svg', SVG % f'<metadata>{old}</metadata>')
        self.write('mixed.svg', SVG % f'<metadata>{old}{good}</metadata>')
        self.write('ordinary.svg', SVG % '<metadata><!-- note --><other width="123"/></metadata>')
        self.write_svg('print.svg', 'docx-width="4cm"')
        entry = self.write('entry.md', f'---\n{QUEUE}---\n'
                           '![One](old.svg)\n\n![Two](old.svg)\n\n![Mixed](mixed.svg)\n\n'
                           '![Plain](ordinary.svg)\n\n![Print](print.svg)\n')
        log = []
        output = publish(entry, progress=log.append)
        warnings = [line for line in log if 'Warning [ignored_raster_settings]' in line]
        self.assertEqual(len(warnings), 2)
        self.assertIn('old.svg', warnings[0])
        self.assertIn('mixed.svg', warnings[1])
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        stats = report['hooks']['pre-render'][0]['svg-rasterize']['report']
        self.assertEqual((stats['references'], stats['converted'], stats['cache_hits']), (5, 4, 1))
        self.assertEqual([Path(w['path']).name for w in report['warnings']], ['old.svg', 'mixed.svg'])
        for warning in report['warnings']:
            self.assertEqual(warning['code'], 'ignored_raster_settings')
            self.assertEqual(warning['field'], 'metadata.raster')
            self.assertEqual((warning['stage'], warning['extension']), ('pre-render', 'svg-rasterize'))
        old, mixed, ordinary, printed = stats['images']
        for image in (old, mixed):
            warning, = image['warnings']
            self.assertIn('urn:example:svg', warning)
            self.assertIn('urn:typeast:svg', warning)
        for image in (ordinary, printed):
            self.assertNotIn('warnings', image)
        for image in (old, ordinary, printed):
            self.assertEqual((image['settings'], image['width'], image['height']), ('intrinsic', 80, 40))
        self.assertEqual((mixed['settings'], mixed['width'], mixed['height']), ('metadata', 300, 150))

    def test_missing_namespace_misplaced_and_misspelled_settings(self):
        for body, message in [
            ('<metadata><raster xmlns="" width="120"/></metadata>', 'urn:typeast:svg'),
            ('<metadata><raster height="120"/></metadata>', 'urn:typeast:svg'),
            ('<raster xmlns="urn:typeast:svg" width="120"/>', 'misplaced'),
            ('<metadata><raster xmlns="urn:typeast:svg" widht="120"/></metadata>', 'widht'),
        ]:
            with self.subTest(body=body):
                warnings = []
                path = self.write('figure.svg', SVG % body)
                self.assertEqual(read_svg(path, warn=warnings.append)[1:], ({}, []))
                self.assertEqual(len(warnings), 1)
                self.assertIn(message, warnings[0])

    def test_invalid_metadata_names_the_source_and_dimension(self):
        entry = self.write('body.md', f'---\n{QUEUE}---\n![Flow](bad.svg)\n')
        for attrs, error in [('width="0"', 'raster width'), ('docx-height="2%"', 'data-docx-height')]:
            with self.subTest(attributes=attrs):
                self.write_svg('bad.svg', attrs)
                with self.assertRaisesRegex(ValueError, rf'bad\.svg: .*{error}'):
                    RenderEngine().render(entry)

    def test_svg_local_targets_share_the_image_path_rules(self):
        svg = self.write_svg('nested/chart #1.SVG').resolve()
        for target in ('chart%20%231.SVG', 'file:chart%20%231.SVG', svg.as_uri(),
                       svg.as_uri().replace('file:///', 'file://localhost/'), toolkit.image_target(svg)):
            with self.subTest(target=target):
                self.assertEqual(local_svg(target + '?rev=2', svg.parent), svg)
                self.assertIsNone(local_svg(target + '#section', svg.parent))
        for target in ('file://example.invalid/plot.svg', '//example.invalid/plot.svg',
                       'https://example.invalid/plot.svg', 'data:image/svg+xml,plot.svg', 'file:plot.png'):
            with self.subTest(target=target):
                self.assertIsNone(local_svg(target, svg.parent))

    def test_only_enabled_local_svg_references_are_converted(self):
        body = ('![Remote](https://example.invalid/vector.svg)\n\n'
                '![Section](image.svg#part)\n\n![Bitmap](image.png)\n\n'
                '`![Code](missing.svg)`\n')
        entry = self.write('body.md', f'---\n{QUEUE}---\n' + body)
        images = list(nodes(RenderEngine().render(entry), 'Image'))
        self.assertEqual([target[0] for _, _, target in images],
                         ['https://example.invalid/vector.svg', toolkit.image_target(entry.parent.resolve() / 'image.svg') + '#part',
                          toolkit.image_target(entry.parent.resolve() / 'image.png')])
        disabled = self.write('disabled.md', '![SVG](missing.svg)\n')
        image, = nodes(RenderEngine().parse(disabled), 'Image')
        self.assertEqual(image[2][0], 'missing.svg')

    def test_rasterization_failure_names_the_svg(self):
        self.write_svg('flow.svg', 'width="4294967296"')
        entry = self.write('body.md', f'---\n{QUEUE}---\n![Flow](flow.svg)\n')
        image, = nodes(parse(entry), 'Image')
        self.assertEqual(image[2][0], 'flow.svg')
        output = self.root / 'intermediate.docx'
        with self.assertRaisesRegex(ValueError, r'flow\.svg: cannot rasterize SVG'):
            render(entry, output=output)
        self.assertFalse(output.exists())
