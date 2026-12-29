"""Image checks run on the actual media embedded by the core DOCX writer."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from docx import Document
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from typeast import RenderEngine, render_docx
import typeast.engine.docx_pictures as docx_pictures
from typeast.engine.docx_writer import _normalize_pictures
from typeast.workspace import init_workspace, publish
from typeast.workspace.cli import main


def raster(fmt='PNG'):
    stream = BytesIO()
    info = PngInfo()
    info.add_text('Author', 'Synthetic author')
    Image.new('RGB', (96, 48), 'red').save(stream, format=fmt, pnginfo=info, dpi=(144, 144))
    return stream.getvalue()


class ImageValidationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.entry = self.root / 'main.md'
        self.photo = self.root / 'example.png'

    def test_word_compatible_images_keep_their_original_bytes(self):
        png, jpeg = raster(), raster('JPEG')
        for filename, blob in [('example.png', png), ('renamed.png', jpeg), ('renamed.jpg', png),
                               ('no-end.png', png[:-12]), ('no-end.jpg', jpeg[:-2])]:
            with self.subTest(filename=filename):
                image = self.root / filename
                image.write_bytes(blob)
                self.entry.write_text(f'![Alt]({filename})', encoding='utf-8')
                engine = RenderEngine(progress=lambda message: None)
                with ZipFile(BytesIO(render_docx(self.entry, engine=engine))) as archive:
                    media = [archive.read(n) for n in archive.namelist() if n.startswith('word/media/')]
                    self.assertEqual(media, [blob])
                    self.assertIn(b'descr="Alt"', archive.read('word/document.xml'))
                self.assertEqual(image.read_bytes(), blob)
                if not filename.startswith('no-end'):
                    self.assertEqual(engine.trace.warnings, [])

    def test_repeated_uses_in_body_and_footnote_check_one_part_once(self):
        self.photo.write_bytes(raster())
        self.entry.write_text('![One](example.png) ![Two](example.png).^[![Note](example.png)]', encoding='utf-8')
        with patch.object(docx_pictures, '_image_problem', wraps=docx_pictures._image_problem) as check:
            render_docx(self.entry)
        self.assertEqual(check.call_count, 1)

    def test_unused_package_media_are_ignored(self):
        stream = BytesIO()
        Document().save(stream)
        with ZipFile(stream, 'a') as package:
            package.writestr('word/media/unused.png', b'')
        data = stream.getvalue()
        self.assertIs(_normalize_pictures(data, {}), data)

    def test_other_supported_raster_formats_are_detected_from_content(self):
        for fmt in ('GIF', 'BMP', 'TIFF', 'WEBP'):
            with self.subTest(fmt=fmt):
                self.assertIsNone(docx_pictures._image_problem(raster(fmt), 'word/media/logo.png', 'image/png'))

    def test_unsupported_vector_codecs_do_not_require_a_pillow_decoder(self):
        for fmt in ('emf', 'wmf'):
            with self.subTest(fmt=fmt):
                self.assertIsNone(docx_pictures._image_problem(b'vector', 'word/media/logo.' + fmt, 'image/x-' + fmt))

    def test_invalid_bytes_are_published_unchanged_with_one_structured_warning(self):
        work = self.root / 'work'
        work.mkdir()
        init_workspace('.', output_dir=work)
        entry = work / 'manuscript/main.md'
        image = entry.with_name('example.png')
        entry.write_text('---\ndocx: {margin-cm: 2}\n---\n'
                         'Text ![Body](example.png).^[![Note](example.png)]', encoding='utf-8')
        for blob in (b'', b'This is plain text.', raster()[:55], raster('JPEG')[:200]):
            with self.subTest(size=len(blob)):
                image.write_bytes(blob)
                progress = Mock()
                result = publish(entry, progress=progress)
                report = json.loads(result.with_suffix('.build.json').read_bytes())
                self.assertEqual(report['status'], 'completed')
                warning, = report['warnings']
                self.assertEqual(warning['code'], 'invalid_image')
                self.assertEqual(warning['path'], str(entry))
                self.assertIn('example.png', warning['message'])
                self.assertTrue(warning['hint'])
                events = [call.args[0] for call in progress.on_progress_event.call_args_list]
                self.assertEqual([e.diagnostic for e in events if e.kind == 'warning'], [warning])
                self.assertEqual(events[-1].status, 'completed')
                with ZipFile(result) as package:
                    self.assertIsNone(package.testzip())
                    self.assertEqual(package.read(warning['field']), blob)
                    self.assertIn(b'descr="Note"', package.read('word/footnotes.xml'))
                self.assertEqual(image.read_bytes(), blob)

    def test_core_warns_and_resets_diagnostics_on_the_next_build(self):
        self.entry.write_text('Text.^[![Note](example.png)]', encoding='utf-8')
        engine = RenderEngine()
        self.photo.write_bytes(b'plain text')
        with self.assertWarnsRegex(UserWarning, 'invalid_image'):
            render_docx(self.entry, engine=engine)
        self.assertEqual(engine.trace.warnings[0]['code'], 'invalid_image')
        self.photo.write_bytes(raster())
        render_docx(self.entry, engine=engine)
        self.assertEqual(engine.trace.warnings, [])

    def test_invalid_svg_keeps_the_source_and_warns_without_exposing_data_uris(self):
        for blob in (b'<svg>', b'<not-svg/>'):
            with self.subTest(blob=blob):
                uri = 'data:image/svg+xml;base64,' + b64encode(blob).decode()
                self.entry.write_text(f'![Alt]({uri})', encoding='utf-8')
                engine = RenderEngine(progress=lambda message: None)
                with ZipFile(BytesIO(render_docx(self.entry, engine=engine))) as archive:
                    warning, = engine.trace.warnings
                    self.assertEqual(warning['code'], 'invalid_image')
                    self.assertNotIn(uri, str(warning))
                    self.assertEqual(archive.read(warning['field']), blob)

    def test_unrelated_pandoc_failures_are_not_downgraded(self):
        (self.root / 'bad.svg').write_text('<bad/>', encoding='utf-8')
        self.entry.write_text('![Bad](bad.svg) ![Missing](absent.png)', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'absent.png'):
            render_docx(self.entry)

    def test_cli_keeps_stdout_clean_and_quiet_keeps_report_warnings(self):
        work = self.root / 'work'
        work.mkdir()
        init_workspace('.', output_dir=work)
        entry = work / 'manuscript/main.md'
        entry.write_text('![Caption](example.png)', encoding='utf-8')
        entry.with_name('example.png').write_bytes(b'plain text')
        for flags in (['--progress', 'plain'], ['--progress', 'rich'], ['--quiet']):
            with self.subTest(flags=flags), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                main(['publish', str(entry), *flags])
                self.assertNotIn('invalid_image', out.getvalue())
                self.assertEqual(err.getvalue().count('invalid_image'), 0 if '--quiet' in flags else 1)
                report = json.loads((work / 'output/main.build.json').read_bytes())
                self.assertEqual(report['warnings'][0]['code'], 'invalid_image')

    def test_header_is_checked_even_without_a_markdown_image(self):
        doc = Document()
        doc.sections[0].header.paragraphs[0].add_run().add_picture(BytesIO(raster()))
        base, changed = BytesIO(), BytesIO()
        doc.save(base)
        with ZipFile(base) as original, ZipFile(changed, 'w') as target:
            for name in original.namelist():
                target.writestr(name, b'' if name.startswith('word/media/') else original.read(name))
        self.entry.write_text('Hello', encoding='utf-8')
        with patch('typeast.engine.docx_writer.pandoc_docx', return_value=changed.getvalue()):
            with self.assertWarnsRegex(UserWarning, 'empty image'):
                self.assertEqual(render_docx(self.entry), changed.getvalue())
