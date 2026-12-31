"""Join Pandoc's writer events to the final lexical scopes, without guessing."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from typeast import DiagnosticError, pandoc
from typeast.workspace import ParsedDocument, init_workspace, parse, render, render_bytes
from typeast.workspace.cli import main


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

    def test_commands_show_all_writer_diagnostics_once_in_every_display_mode(self):
        self.entry.write_text('[A](chapters/part.md){.compose}\n\n[B](other.md){.compose}', encoding='utf8')
        self.child.write_text(r'$\badAlpha{a}$', encoding='utf8')
        self.entry.with_name('other.md').write_text(r'$\badBeta{b}$', encoding='utf8')
        with self.assertRaises(DiagnosticError) as failure:
            render_bytes(self.entry)
        primary = failure.exception
        order = [Path(issue.path).name for issue in (primary, *primary.related)]
        self.assertCountEqual(order, ['part.md', 'other.md'])
        for command in ('render', 'publish'):
            for flags in (['--progress', 'plain'], ['--progress', 'rich'], ['--quiet']):
                with self.subTest(command=command, flags=flags):
                    out, err = StringIO(), StringIO()
                    with (patch.dict(os.environ, COLUMNS='240', NO_COLOR='1'),
                          redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stopped):
                        main([command, str(self.entry), *flags])
                    self.assertEqual(stopped.exception.code, 1)
                    self.assertEqual(out.getvalue(), '')
                    messages = err.getvalue()
                    self.assertEqual(messages.count('CouldNotConvertTeXMath'), 2, messages)
                    self.assertIn('badAlpha', messages)
                    self.assertIn('badBeta', messages)
                    # The earlier progress lines list source files in LOAD order.
                    details = messages[messages.index('Error'):]
                    self.assertLess(details.index(order[0]), details.index(order[1]))
                    self.assertEqual(messages.count('Check the indicated content'), 2)
                    self.assertFalse(list(self.root.rglob('*.docx')))
                    self.assertFalse(list(self.root.rglob('*.build.json')))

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

    def test_missing_reference_doc_locates_the_entry_and_option(self):
        self.entry.write_text('---\ndocx: {reference-doc: missing.docx}\n---\nText.', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.code, error.field, error.path),
                         ('writer', 'invalid_resource', 'docx.reference-doc', str(self.entry)))

    def test_pandoc_launch_error_is_a_writer_diagnostic(self):
        self.child.write_text('Content', encoding='utf8')
        with patch('typeast.engine.docx_writer.run_pandoc', side_effect=OSError('launch failed')):
            with self.assertRaises(DiagnosticError) as caught:
                render_bytes(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.code, error.path),
                         ('writer', 'pandoc_conversion_failed', str(self.entry)))
        self.assertIn('launch failed', error.message)

    def test_default_paper_lookup_uses_a_separate_directory_and_reports_writer_failures(self):
        self.entry.write_text('---\ndocx: {page-size: A4}\n---\nText', encoding='utf8')
        failed = ValueError('Missing bundled reference')
        with patch('typeast.engine.docx_writer.pandoc', side_effect=failed) as run:
            with self.assertRaises(DiagnosticError) as caught:
                render_bytes(self.entry)
        self.assertEqual(run.call_args.args[0], ['--print-default-data-file=reference.docx'])
        self.assertNotEqual(run.call_args.args[1], self.entry.parent)
        error = caught.exception
        self.assertEqual((error.stage, error.code, error.path),
                         ('writer', 'pandoc_conversion_failed', str(self.entry)))
        self.assertIn('Missing bundled reference', error.message)

    def test_fatal_process_failure_does_not_require_a_log(self):
        self.child.write_text('Content', encoding='utf8')
        failed = CompletedProcess([], 43, b'', 'Writer failed: 样式.csl'.encode('cp936'))
        with patch('typeast.engine.docx_writer.run_pandoc', return_value=failed), \
             patch('typeast.engine.pandoc_io._stderr_encoding', return_value='cp936'):
            with self.assertRaises(DiagnosticError) as caught:
                render_bytes(self.entry)
        error = caught.exception
        self.assertEqual(error.stage, 'writer')
        self.assertEqual(error.code, 'pandoc_conversion_failed')
        self.assertNotIn('pandoc_event', error.as_dict())
        self.assertIn('Writer failed: 样式.csl', error.message)
        self.assertEqual(Path(error.path), self.entry)
