from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from weakref import ref
from zipfile import ZipFile

from lxml import etree as ET
from typeast import DiagnosticError
from typeast.workspace import AppliedWordLayout, publish
from typeast.workspace.word import (
    clear_refresh_requests, export_pdf_with_word, index_results, update_with_word, NS, W,
)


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


@contextmanager
def private_word():
    word = Mock(Version='16.0')
    document = word.Documents.Open.return_value
    document.TablesOfContents.Count = 1
    document.TablesOfFigures.Count = 0
    item = document.TablesOfContents.Item.return_value.Range
    item.Fields.Count = 0
    item.Start, item.Text = 1, 'Chapter one12'
    document.StoryRanges = ()
    document.ComputeStatistics.return_value = 12
    client = SimpleNamespace(DispatchEx=Mock(return_value=word))
    com = Mock()
    modules = {'pythoncom': com, 'win32com': SimpleNamespace(client=client), 'win32com.client': client}
    with (patch.dict(sys.modules, modules), patch('typeast.workspace.word.os', SimpleNamespace(name='nt'))):
        yield word, document, client, com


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

    def publication_entry(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf-8')
        entry = root / 'main.md'
        entry.write_text('# Report\n', encoding='utf-8')
        return entry

    def test_failed_word_update_preserves_published_output(self):
        entry = self.publication_entry()
        path = entry.with_suffix('.docx')
        path.write_bytes(b'previous output')
        with patch('typeast.workspace.word.update_with_word', side_effect=RuntimeError('Word unavailable')) as word:
            with self.assertRaisesRegex(DiagnosticError, 'Word unavailable'):
                publish(entry, output=path, overrides={'build': {'pre-publish': ['word-update']}})
            word.assert_called_once()
        self.assertEqual(path.read_bytes(), b'previous output')
        self.assertFalse(path.with_suffix('.build.json').exists())

    def test_disabled_word_update_does_not_start_word(self):
        entry = self.publication_entry()
        with patch('typeast.workspace.word.update_with_word') as word:
            path = publish(entry)
            word.assert_not_called()
        self.assertTrue(path.is_file())

    def test_operation_diagnostics_keep_com_cause_and_release_the_session(self):
        for step in ('start', 'open', 'initial_pagination', 'fields', 'directories', 'save', 'reopen'):
            with self.subTest(step=step), private_word() as (word, doc, client, com):
                error = RuntimeError('Word cannot create the work file')
                error.hresult = -2147024891
                if step == 'start':
                    client.DispatchEx.side_effect = error
                elif step == 'open':
                    word.Documents.Open.side_effect = error
                elif step == 'initial_pagination':
                    doc.Repaginate.side_effect = error
                elif step == 'fields':
                    story = Mock(NextStoryRange=None)
                    story.Fields.Update.side_effect = error
                    doc.StoryRanges = (story,)
                elif step == 'directories':
                    doc.TablesOfContents.Item.return_value.Update.side_effect = error
                elif step == 'save':
                    doc.Save.side_effect = error
                else:
                    word.Documents.Open.side_effect = [doc, error]
                with self.assertRaises(DiagnosticError) as caught:
                    update_with_word(fixture())
                diagnostic = caught.exception
                self.assertEqual((diagnostic.code, diagnostic.field), ('word_automation_failed', 'word.' + step))
                self.assertIs(diagnostic.__cause__, error)
                self.assertIn('0x80070005', diagnostic.message)
                if step in ('fields', 'directories', 'save'):
                    self.assertIn('pass 1', diagnostic.message)
                for hint in ('dialog', 'TEMP', 'TMP'):
                    self.assertIn(hint, diagnostic.hint)
                com.CoUninitialize.assert_called_once_with()
                if step != 'start':
                    word.Quit.assert_called_once_with()
                if step not in ('start', 'open'):
                    doc.Close.assert_called_once_with(False)

    def test_sessions_release_their_last_document_and_application_proxies_before_uninitializing_com(self):
        class Proxy(SimpleNamespace):
            pass

        proxies, released = [], []

        def tracked(**attributes):
            proxy = Proxy(**attributes)
            proxies.append(ref(proxy))
            return proxy

        def open_doc(path, **options):
            return tracked(Close=Mock(), Save=Mock(), Repaginate=Mock(), ExportAsFixedFormat=Mock())

        def dispatch(name):
            return tracked(Version='test', Documents=SimpleNamespace(Open=open_doc), Quit=Mock())

        def uninitialize():
            released.append([proxy() is None for proxy in proxies])
            proxies.clear()

        with private_word() as (_, _, client, com):
            client.DispatchEx = dispatch
            com.CoUninitialize.side_effect = uninitialize
            update_with_word(fixture(), actions=(lambda saved, doc: None,), refresh=False)
            export_pdf_with_word('source.docx', 'target.pdf')
        self.assertEqual(released, [[True, True], [True, True]])

    def test_cleanup_failure_does_not_mask_callback_diagnostic(self):
        original = DiagnosticError('invalid_layout', 'bad section', stage='pre-publish', extension='sample')
        with private_word() as (word, doc, _, com):
            doc.Close.side_effect = RuntimeError('close failed')
            word.Quit.side_effect = RuntimeError('quit failed')
            with self.assertRaises(DiagnosticError) as caught:
                update_with_word(fixture(), pagination=Mock(spec=[], side_effect=original))
            self.assertIs(caught.exception, original)
            com.CoUninitialize.assert_called_once_with()

    def test_layout_history_distinguishes_changes_settling_and_page_number_verification(self):
        clock = 0
        calls = 0

        def paginate(saved, document):
            nonlocal calls, clock
            calls += 1
            clock += 2
            if calls == 1:
                return AppliedWordLayout(saved + b'in place')
            if calls == 2:
                return saved + b'reopen'

        paginate.accepts_loaded_docx = True
        paginate.page_number_verification = True
        messages = []
        def release():
            nonlocal clock
            clock += 3

        with private_word() as (word, doc, _, com), patch('typeast.workspace.word.perf_counter', lambda: clock):
            com.CoUninitialize.side_effect = release
            _, result = update_with_word(fixture(), progress=messages.append, pagination=paginate)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual((result['passes'], result['layout_changes'], result['layout_saves_skipped']), (5, 2, 2))
        history = result['pass_history']
        self.assertEqual([item['number'] for item in history], [1, 2, 3, 4, 5])
        self.assertEqual([item['mode'] for item in history], ['fields', 'layout', 'layout', 'fields', 'page-numbers'])
        self.assertEqual([item['outcome'] for item in history],
                         ['changed-in-place', 'reopened', 'settled', 'verify-again', 'stable'])
        self.assertEqual(history[3]['reason'], 'first-result')
        self.assertEqual(history[4]['pages'], 12)
        self.assertEqual([item['elapsed_seconds'] for item in history], [2] * 5)
        self.assertEqual(result['timings_seconds']['layout'], 10)
        self.assertEqual(result['timings_seconds']['release_com'], 3)
        self.assertEqual(messages[-1], 'Word: release COM resources')
        for key in ('start', 'open', 'initial_pagination', 'fields', 'directories', 'repaginate',
                    'save', 'reopen_layout', 'verify', 'page_numbers', 'reopen', 'verify_reopen', 'close', 'quit'):
            self.assertIn(key, result['timings_seconds'])
        self.assertIn('Word: start a private instance', messages)
        self.assertIn('Word: open the document', messages)
        self.assertIn('Word: paginate the initial layout', messages)
        self.assertEqual(word.Documents.Open.call_count, 3)
        doc.TablesOfContents.Item.return_value.UpdatePageNumbers.assert_called_once()

    def test_failed_page_check_returns_to_full_refresh_and_records_why(self):
        def paginate(saved, document):
            return None
        paginate.page_number_verification = True
        with private_word() as (_, doc, _, _):
            doc.ComputeStatistics.side_effect = [12, 13, 13, 13]
            _, result = update_with_word(fixture(), pagination=paginate)
        history = result['pass_history']
        self.assertEqual([step['mode'] for step in history], ['fields', 'page-numbers', 'fields', 'fields'])
        self.assertEqual((history[1]['outcome'], history[1]['reason']), ('full-refresh', 'page-count'))
        self.assertEqual((history[-1]['outcome'], history[-1]['pages']), ('stable', 13))

    def test_unstable_layout_and_lost_saved_results_have_distinct_diagnostics(self):
        with private_word() as (_, doc, _, _), self.assertRaises(DiagnosticError) as caught:
            doc.ComputeStatistics.side_effect = range(1, 7)
            update_with_word(fixture())
        self.assertEqual((caught.exception.code, caught.exception.field), ('word_layout_unstable', 'word.pagination'))
        self.assertIn('6 passes', caught.exception.message)
        with private_word() as (_, doc, _, _), self.assertRaises(DiagnosticError) as caught:
            doc.TablesOfContents.Item.return_value.Range.Text = ''
            update_with_word(fixture())
        self.assertEqual((caught.exception.code, caught.exception.field), ('word_verification_failed', 'word.verify_reopen'))

    def test_pdf_repaginates_the_read_only_document_before_export(self):
        from unittest.mock import call

        report = {}
        with private_word() as (word, doc, _, _):
            export_pdf_with_word('source.docx', 'target.pdf', report=report)
        self.assertTrue(word.Documents.Open.call_args.kwargs['ReadOnly'])
        self.assertEqual(doc.method_calls, [call.Repaginate(), call.ExportAsFixedFormat('target.pdf', 17),
                                            call.Close(False)])
        self.assertIn('repaginate', report['timings_seconds'])

    def test_pdf_pagination_error_stops_export_and_releases_word(self):
        with private_word() as (word, doc, _, _):
            doc.Repaginate.side_effect = RuntimeError('pagination failed')
            with self.assertRaises(DiagnosticError) as caught:
                export_pdf_with_word('source.docx', 'target.pdf')
        self.assertEqual(caught.exception.field, 'word.repaginate')
        doc.ExportAsFixedFormat.assert_not_called()
        doc.Close.assert_called_once_with(False)
        word.Quit.assert_called_once_with(0)

    def test_failed_pdf_operation_is_diagnosed_in_the_final_build_report(self):
        entry = self.publication_entry()
        path = entry.with_suffix('.docx')
        path.with_suffix('.pdf').write_bytes(b'previous')
        messages = []
        with private_word() as (word, doc, _, _), self.assertRaises(DiagnosticError) as caught:
            doc.ExportAsFixedFormat.side_effect = OSError('PDF export failed')
            publish(entry, output=path, progress=messages.append, overrides={'build': {'post-publish': ['export-pdf']}})
        self.assertEqual((caught.exception.stage, caught.exception.extension), ('post-publish', 'export-pdf'))
        self.assertEqual(caught.exception.field, 'word.export_pdf')
        self.assertTrue(any('Word: export the PDF' in message for message in messages))
        self.assertTrue(path.exists())
        self.assertEqual(path.with_suffix('.pdf').read_bytes(), b'previous')
        report = json.loads(path.with_suffix('.build.json').read_bytes())
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['hooks']['post-publish'][0]['export-pdf']['diagnostic'], caught.exception.as_dict())
        timings = report['hooks']['post-publish'][0]['export-pdf']['report']['timings_seconds']
        self.assertEqual(set(timings), {'start', 'open', 'repaginate', 'export_pdf', 'close', 'quit', 'release_com'})
        word.Quit.assert_called_once_with(0)
        doc.Close.assert_called_once_with(False)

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

    @unittest.skipUnless(os.environ.get('TYPEAST_TEST_WORD') == '1', 'Requires Windows desktop Word')
    def test_desktop_word_resolves_pageref_after_section_break(self):
        from contextlib import ExitStack
        from typeast import render_docx
        from typeast.workspace.word import _WordSession

        entry = self.publication_entry()
        entry.write_text('```{=openxml}\n<w:p><w:fldSimple w:instr=" PAGEREF chapter ">'
                         '<w:r><w:t>?</w:t></w:r></w:fldSimple></w:p>\n```\n\n'
                         '[Go](#chapter)\n\n::: {#part .section page-break="before"}\n\n'
                         '# Chapter {#chapter}\n\nContent.\n\n:::\n', encoding='utf8')
        path = entry.with_suffix('.docx')
        path.write_bytes(render_docx(entry))
        with ExitStack() as stack:
            session = _WordSession(None)
            session.start(stack)
            session.open(path)
            session.document.Repaginate()
            session.document.Fields.Update()
            self.assertEqual(session.document.Paragraphs(1).Range.Text.strip(), '2')

    @unittest.skipUnless(os.environ.get('TYPEAST_TEST_WORD') == '1', 'Requires Windows desktop Word')
    def test_desktop_word_refreshes_directories_and_keeps_navigation_unchecked(self):
        entry = self.publication_entry()
        entry.write_text(r'''```{=openxml}
<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
<w:r><w:instrText xml:space="preserve"> TOC \o "1-2" \h </w:instrText></w:r>
<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>Contents</w:t></w:r>
<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>
```

# Results

[Conclusion](#conclusion)

# Conclusion
''', encoding='utf-8')
        result = publish(entry, overrides={'build': {'pre-publish': ['word-update']}})
        report = json.loads(result.with_suffix('.build.json').read_bytes())
        record = report['hooks']['pre-publish'][0]['word-update']
        self.assertEqual(record['status'], 'completed')
        (_, entries), = index_results(result.read_bytes())
        self.assertIn('Results', entries)
        self.assertIn('Conclusion', entries)
        session = record['report']
        self.assertEqual((session['status'], session['indices']), ('passed', 1))
        self.assertEqual(session['passes'], len(session['pass_history']))
        self.assertEqual(session['pass_history'][-1]['outcome'], 'stable')
        self.assertTrue(session['reopened_without_update'])
        for key in ('start', 'initial_pagination', 'reopen', 'release_com'):
            self.assertIn(key, session['timings_seconds'])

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
