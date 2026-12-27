from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from lxml import etree as ET
from typeast.workspace import publish
from typeast.engine.execution import ExecutionTrace
from typeast.engine.extensions import hook_registration
from typeast.builtins.hooks.pre_publish import word_update
from typeast.workspace.word import clear_refresh_requests, index_results, update_with_word, NS, W

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    data = BytesIO()
    with ZipFile(data, 'w') as z:
        z.writestr('word/document.xml', fr'''<w:document xmlns:w="{W}"><w:body><w:p>
          <w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r>
          <w:r><w:instrText> TOC \o "1-3" </w:instrText></w:r>
          <w:r><w:fldChar w:fldCharType="separate"/></w:r>
          <w:r><w:t>Chapter one</w:t></w:r>
          <w:r><w:fldChar w:fldCharType="begin"/></w:r>
          <w:r><w:instrText> PAGEREF chapter </w:instrText></w:r>
          <w:r><w:fldChar w:fldCharType="separate"/></w:r>
          <w:r><w:t>12</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>
          <w:r><w:fldChar w:fldCharType="end"/></w:r>
        </w:p></w:body></w:document>''')
        z.writestr('word/settings.xml', f'<w:settings xmlns:w="{W}"><w:updateFields w:val="true"/></w:settings>')
        z.writestr('word/media/image.bin', b'preserved media')
    return data.getvalue()


class WordExportTests(unittest.TestCase):
    def test_reads_persisted_index_including_nested_page_field(self):
        self.assertEqual(index_results(fixture()), [(r'TOC \o "1-3"', 'Chapter one12')])

    def test_clears_opening_requests_without_losing_results_or_media(self):
        original = fixture()
        data = clear_refresh_requests(original)
        self.assertEqual(index_results(data), index_results(original))
        with ZipFile(BytesIO(data)) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
            settings = ET.fromstring(z.read('word/settings.xml'))
            self.assertFalse(doc.xpath('.//w:fldChar/@w:dirty', namespaces=NS))
            self.assertFalse(settings.xpath('.//w:updateFields', namespaces=NS))
            self.assertEqual(z.read('word/media/image.bin'), b'preserved media')

    def test_failed_word_update_preserves_published_output(self):
        engine = SimpleNamespace(_options=lambda values: values, root=ROOT / 'examples', effective_profile=None,
                                 entry=ROOT / 'examples/pages/report.md',
                                 report={}, trace=ExecutionTrace(None), active_style_sets=[],
                                 post_publish=(), finish_docx=lambda data, **kwargs: data,
                                 _published_meta={}, _hook_states={}, config_path=None,
                                 _hook_meta=lambda *args: {},
                                 pre_publish=(hook_registration(word_update),),
                                 notify=lambda message: None, _load=lambda source, **kwargs: source,
                                 _parse_loaded_template=lambda template: None, output_read_only=True)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'output.docx'
            path.write_bytes(b'previous output')
            with patch('typeast.workspace.pipeline.configure_pandoc', return_value='pandoc test'), \
                 patch('typeast.workspace.pipeline.WorkspaceEngine', return_value=engine), \
                 patch('typeast.workspace.pipeline._render_docx_from_ast', return_value=fixture()), \
                 patch('typeast.workspace.word.update_with_word', side_effect=RuntimeError('Word unavailable')):
                with self.assertRaisesRegex(RuntimeError, 'Word unavailable'):
                    publish(ROOT / 'examples/pages/report.md', output=path, skip_hooks={'git-review'})
            self.assertEqual(path.read_bytes(), b'previous output')
            self.assertFalse(path.with_suffix('.build.json').exists())

    def test_disabled_word_update_does_not_start_word(self):
        engine = SimpleNamespace(_options=lambda values: values, root=ROOT / 'examples', effective_profile=None,
                                 entry=ROOT / 'examples/pages/notes.md',
                                 report={}, trace=ExecutionTrace(None), active_style_sets=[],
                                 post_publish=(), finish_docx=lambda data, **kwargs: data,
                                 pre_publish=(),
                                 notify=lambda message: None, _load=lambda source, **kwargs: source,
                                 _parse_loaded_template=lambda template: None, output_read_only=True)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'preview.docx'
            with patch('typeast.workspace.pipeline.configure_pandoc', return_value='pandoc test'), \
                 patch('typeast.workspace.pipeline.WorkspaceEngine', return_value=engine), \
                 patch('typeast.workspace.pipeline._render_docx_from_ast', return_value=fixture()), \
                 patch('typeast.workspace.word.update_with_word') as word:
                publish(ROOT / 'examples/pages/notes.md', output=path, skip_hooks={'git-review'})
                word.assert_not_called()
            self.assertTrue(path.is_file())

    def test_word_actions_save_each_handoff_without_refreshing_existing_directories(self):
        word = Mock(Version='test')
        document = Mock()
        pythoncom = SimpleNamespace(CoInitialize=Mock(), CoUninitialize=Mock())
        package = ModuleType('win32com')
        package.client = ModuleType('win32com.client')
        package.client.DispatchEx = Mock(return_value=word)
        opened = []
        events = []

        def open_doc(filename, **kwargs):
            opened.append(Path(filename))
            document.Save.side_effect = lambda: opened[-1].write_bytes(next_output[0])
            return document

        word.Documents.Open.side_effect = open_doc
        next_output = [fixture()]

        def first(saved, live):
            events.append('first')
            self.assertIs(live, document)
            self.assertEqual(index_results(saved), index_results(fixture()))
            next_output[0] = saved + b'first'

        def second(saved, live):
            events.append('second')
            self.assertTrue(saved.endswith(b'first'))
            next_output[0] = saved + b'second'

        with patch.dict(sys.modules, {'pythoncom': pythoncom, 'win32com': package,
                                     'win32com.client': package.client}), \
             patch('typeast.workspace.word.os', SimpleNamespace(name='nt')), \
             patch('typeast.workspace.word.update_story_fields') as refresh:
            data, report = update_with_word(fixture(), actions=(first, second), refresh=False)
        self.assertEqual(events, ['first', 'second'])
        self.assertEqual(len(opened), 1)
        self.assertEqual(document.Save.call_count, 2)
        refresh.assert_not_called()
        self.assertEqual(index_results(data), index_results(fixture()))
        self.assertEqual(report['status'], 'pending')
        self.assertEqual(report['word_actions'], 2)

    def test_non_windows_auto_update_fails_explicitly(self):
        with patch('typeast.workspace.word.os.name', 'posix'):
            with self.assertRaisesRegex(RuntimeError, 'Windows desktop Word'):
                update_with_word(fixture())

    def test_no_indices_does_not_require_word_or_windows(self):
        data = BytesIO()
        with ZipFile(data, 'w') as z:
            z.writestr('word/document.xml', f'<w:document xmlns:w="{W}"><w:body/></w:document>')
        with patch('typeast.workspace.word.os.name', 'posix'):
            result, report = update_with_word(data.getvalue())
        self.assertEqual(result, data.getvalue())
        self.assertEqual(report['status'], 'not-applicable')
