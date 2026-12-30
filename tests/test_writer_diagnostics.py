"""Join Pandoc's writer events to the final lexical scopes, without guessing."""
from io import BytesIO
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from typeast import DiagnosticError, pandoc
from typeast.workspace import ParsedDocument, init_workspace, parse, render, render_bytes


class WriterDiagnosticTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        init_workspace('.', output_dir=self.root, no_input=True)
        self.entry = self.root / 'manuscript/main.md'
        self.child = self.entry.parent / 'chapters/part.md'
        self.entry.write_text('[Part](chapters/part.md){.compose}', encoding='utf8')

    def test_conversion_events_retain_the_composed_source_after_a_round_trip(self):
        for body, event, field in [
            (r'$\unknownSample{x}$', 'CouldNotConvertTeXMath', 'Math'),
            ('![Missing](missing%20picture.png)', 'CouldNotFetchResource', 'Image'),
            ('See [@missing-key].', 'CiteprocWarning', 'Cite'),
        ]:
            with self.subTest(event=event):
                self.child.write_text(body, encoding='utf8')
                inputs = [self.entry]
                if field != 'Image':
                    parsed = parse(self.entry)
                    inputs.append(ParsedDocument.from_json(parsed.to_json(), config=self.root / 'pyproject.toml'))
                for source in inputs:
                    with self.assertRaises(DiagnosticError) as caught:
                        render(source, output=self.root / 'failed.docx')
                    error = caught.exception
                    self.assertEqual(error.code, 'pandoc_conversion_failed')
                    self.assertEqual(error.stage, 'writer')
                    self.assertEqual(error.as_dict()['pandoc_event'], event)
                    self.assertEqual(error.field, field)
                    self.assertEqual(Path(error.path), self.child)
                    self.assertFalse((self.root / 'failed.docx').exists())

    def test_distinct_failures_keep_their_locations_and_duplicates_use_the_entry(self):
        self.entry.write_text('[A](chapters/part.md){.compose}\n\n[B](other.md){.compose}', encoding='utf8')
        self.child.write_text(r'$\badAlpha{a}$', encoding='utf8')
        other = self.entry.parent / 'other.md'
        other.write_text(r'$\badBeta{a}$', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry)
        errors = (caught.exception, *caught.exception.related)
        self.assertEqual({Path(e.path) for e in errors}, {self.child, other})
        self.assertTrue(all(e.pandoc_event == 'CouldNotConvertTeXMath' for e in errors))
        other.write_bytes(self.child.read_bytes())
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry)
        self.assertEqual(Path(caught.exception.path), self.entry)

    def test_allowing_svg_fallback_does_not_suppress_a_math_failure(self):
        self.child.write_text('![Sample](invalid.svg)\n\n' + r'$\badGamma{a}$', encoding='utf8')
        self.child.with_name('invalid.svg').write_text('not SVG', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry, skip_hooks=['svg-rasterize'])
        self.assertEqual(caught.exception.pandoc_event, 'CouldNotConvertTeXMath')

    def test_a_valid_fraction_survives_parse_and_word_even_when_plain_text_fails(self):
        self.child.write_text(r'$\frac{x}{2}$', encoding='utf8')
        tree = parse(self.entry)
        data = json.dumps(json.loads(tree.to_json())['pandoc']).encode()
        with self.assertRaisesRegex(ValueError, 'TeX math'):
            pandoc(['-f', 'json', '-t', 'plain'], self.root, data)
        self.assertIn(rb'$\frac{x}{2}$', pandoc(['-f', 'json', '-t', 'plain+tex_math_dollars'], self.root, data))
        with ZipFile(BytesIO(render_bytes(tree))) as package:
            self.assertIn(b'<m:f>', package.read('word/document.xml'))

    def test_missing_log_cannot_silently_bypass_strict_warning_checks(self):
        self.child.write_text('Content', encoding='utf8')
        result = CompletedProcess([], 0, b'no log', b'')
        with patch('typeast.engine.docx_writer.run_pandoc', return_value=result):
            with self.assertRaises(DiagnosticError) as caught:
                render_bytes(self.entry)
        self.assertEqual(caught.exception.code, 'pandoc_conversion_failed')
        self.assertIn('conversion log', caught.exception.message)
        self.assertEqual(Path(caught.exception.path), self.entry)

    def test_fatal_process_failure_does_not_require_a_log(self):
        self.child.write_text('Content', encoding='utf8')
        failed = CompletedProcess([], 43, b'', b'Writer failed before setting up logging')
        with patch('typeast.engine.docx_writer.run_pandoc', return_value=failed):
            with self.assertRaises(DiagnosticError) as caught:
                render_bytes(self.entry)
        error = caught.exception
        self.assertEqual(error.stage, 'writer')
        self.assertEqual(error.code, 'pandoc_conversion_failed')
        self.assertNotIn('pandoc_event', error.as_dict())
        self.assertIn('Writer failed', error.message)
        self.assertEqual(Path(error.path), self.entry)
