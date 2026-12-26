"""PDF export is opt-in and follows the actual publication path."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast.workspace.clean import clean
from typeast.workspace.inspection import inspect_extensions, inspect_pipeline
from typeast.workspace.locking import publish_lock
from typeast.workspace import check, publish, render


def fake_export(source, target):
    target.write_bytes(b'%PDF-1.7\n' + sha256(source.read_bytes()).digest())


class ExportPdfTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / 'pyproject.toml'
        self.config.write_text('[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n', encoding='utf-8')
        self.source = self.root / '示例 文档.md'
        self.source.write_text('---\nprofiles:\n  pdf:\n    build:\n      post-publish: [export-pdf]\n'
                               '---\n# Example\n\nPDF export test.\n', encoding='utf-8')
        self.docx = self.root / 'output' / '示例 文档.docx'
        self.pdf = self.docx.with_suffix('.pdf')

    def report(self, path):
        return json.loads(path.with_suffix('.build.json').read_text(encoding='utf-8'))

    def test_discovery_validation_render_and_default_publish_do_not_export(self):
        with patch('typeast.workspace.word.export_pdf_with_word') as export:
            detail = inspect_extensions('hooks', name='export-pdf', builtins=True)['detail']
            self.assertEqual(detail['stage'], 'post-publish')
            self.assertTrue(detail['requires_word'])
            self.assertIn('post-publish: [export-pdf]', detail['documentation'])
            self.assertTrue(inspect_pipeline(self.source, profile='pdf')['requires_word'])
            self.assertFalse(inspect_pipeline(self.source)['requires_word'])
            check(self.source, profile='pdf')
            render(self.source, profile='pdf')
            publish(self.source)
            export.assert_not_called()
        self.assertFalse(self.pdf.exists())

    def test_numbered_publication_uses_its_own_pdf_and_report(self):
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b'unrelated')
        with publish_lock(self.docx) as held, patch('typeast.workspace.word.export_pdf_with_word', fake_export):
            self.assertTrue(held)
            with self.assertWarns(RuntimeWarning):
                actual = publish(self.source, profile='pdf')
        self.assertEqual(actual, self.docx.with_stem(self.docx.stem + '-1'))
        pdf = actual.with_suffix('.pdf')
        self.assertEqual(pdf.read_bytes(), b'%PDF-1.7\n' + sha256(actual.read_bytes()).digest())
        step, = self.report(actual)['post_publish']
        self.assertEqual((step['name'], step['status'], step['outputs']), ('export-pdf', 'completed', [str(pdf)]))
        clean(self.config)
        self.assertFalse(pdf.exists())
        self.assertEqual(self.pdf.read_bytes(), b'unrelated')

    def test_failed_export_or_locked_pdf_preserves_previous_pdf_and_docx(self):
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b'previous')
        with patch('typeast.workspace.word.export_pdf_with_word', lambda source, target: target.write_bytes(b'bad')):
            with self.assertRaisesRegex(RuntimeError, 'did not produce a PDF'):
                publish(self.source, profile='pdf')
        self.assertEqual(self.pdf.read_bytes(), b'previous')
        with patch('typeast.workspace.word.export_pdf_with_word', fake_export), \
                patch.object(Path, 'replace', side_effect=PermissionError('locked')):
            with self.assertRaisesRegex(OSError, 'Cannot replace PDF'):
                publish(self.source, profile='pdf')
        self.assertFalse(list(self.pdf.parent.glob('.typeast-pdf-*')))
        self.assertEqual(self.report(self.docx)['post_publish'][0]['status'], 'failed')
        self.assertEqual(self.report(self.docx)['output_sha256'], sha256(self.docx.read_bytes()).hexdigest())
        clean(self.config)
        self.assertEqual(self.pdf.read_bytes(), b'previous')

    def test_clean_accepts_mixed_case_docx_suffix(self):
        with patch('typeast.workspace.word.export_pdf_with_word', fake_export):
            doc = publish(self.source, profile='pdf', output=self.docx.with_suffix('.DOCX'))
        self.assertTrue(doc.with_suffix('.pdf').exists())
        self.assertEqual(clean(self.config)[1], 3)
        self.assertFalse(doc.with_suffix('.pdf').exists())

    def test_clean_never_follows_paths_from_report(self):
        self.pdf.parent.mkdir()
        other = self.pdf.with_name('other.pdf')
        other.write_bytes(b'unrelated')
        self.pdf.write_bytes(b'manual')
        report = {'output': str(self.docx), 'post_publish': [
            {'name': 'export-pdf', 'status': 'completed', 'outputs': [str(other)]}]}
        self.docx.with_suffix('.build.json').write_text(json.dumps(report), encoding='utf-8')
        clean(self.config)
        self.assertTrue(self.pdf.exists())
        self.assertTrue(other.exists())

    @unittest.skipUnless(os.environ.get('TYPEAST_TEST_WORD') == '1', 'Requires Windows desktop Word')
    def test_export_with_desktop_word_replaces_pdf_without_resaving_docx(self):
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b'old')
        publish(self.source, profile='pdf')
        self.assertTrue(self.pdf.read_bytes().startswith(b'%PDF-'))
        report = self.report(self.docx)
        self.assertEqual(report['output_sha256'], sha256(self.docx.read_bytes()).hexdigest())
        self.assertEqual(report['post_publish'][0]['outputs'], [str(self.pdf)])
