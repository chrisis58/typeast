"""Ordinary deleted text must remain visible without live Word revisions."""
from io import BytesIO
from pathlib import Path
import unittest

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as ET

from typeast.builtins import compare_docx
from typeast.builtins.hooks.docx_diff import NS
from test_git_review import data, document, parts, marked


def struck(root):
    return ''.join(root.xpath('.//w:r[w:rPr/w:strike[@w:val="1"]]/w:t/text()', namespaces=NS))


class StrikeTests(unittest.TestCase):
    def compare(self, before, after):
        result, counts = compare_docx(data(before), data(after), deletions='strike')
        trees = parts(result)
        root = trees['word/document.xml']
        self.assertFalse(root.xpath('.//w:del|.//w:ins', namespaces=NS))
        self.assertEqual(len(trees.get('word/comments.xml', [])), 0)
        self.assertEqual(counts['comments'], 0)
        return root, counts

    def test_inline_replacement_retains_order_and_target_highlight(self):
        root, counts = self.compare(document('采用旧模型。'), document('采用新模型。'))
        self.assertEqual(''.join(root.xpath('.//w:t/text()', namespaces=NS)), '采用旧新模型。')
        self.assertEqual(struck(root), '旧')
        self.assertEqual(marked(root), '新')
        self.assertEqual(root.xpath('.//w:r[w:rPr/w:strike]/w:rPr/w:color/@w:val', namespaces=NS), ['C00000'])
        self.assertEqual(counts['deleted_characters'], 1)

    def test_multiple_deletions_and_trailing_deletion_keep_character_offsets(self):
        root, _ = self.compare(document('aXbYcZ'), document('abc'))
        self.assertEqual(''.join(root.xpath('.//w:t/text()', namespaces=NS)), 'aXbYcZ')
        self.assertEqual(struck(root), 'XYZ')

    def test_deleted_block_keeps_its_location_without_active_heading_or_bookmarks(self):
        before = document('前文')
        heading = before.add_heading('旧的标题', level=1)
        heading._p.append(OxmlElement('w:bookmarkStart'))
        before.add_paragraph('旧段落')
        before.add_paragraph('后文')
        root, _ = self.compare(before, document('前文', '后文'))
        self.assertEqual([''.join(p.xpath('.//w:t/text()', namespaces=NS))
                          for p in root.xpath('./w:body/w:p', namespaces=NS)],
                         ['前文', '旧的标题', '旧段落', '后文'])
        self.assertFalse(root.xpath('.//w:bookmarkStart', namespaces=NS))
        self.assertFalse(root.xpath('.//w:pStyle[@w:val="Heading1"]', namespaces=NS))

    def test_delete_all_and_delete_at_document_end(self):
        for after in (document(), document('开头')):
            root, _ = self.compare(document('开头', '末段'), after)
            self.assertTrue(''.join(root.xpath('.//w:t/text()', namespaces=NS)).endswith('末段'))
            self.assertIn('末段', struck(root))

    def test_table_cell_replacement_does_not_restore_old_table(self):
        def make(value):
            doc = document('正文')
            table = doc.add_table(rows=1, cols=1)
            table.cell(0, 0).text = value
            return doc
        root, _ = self.compare(make('50'), make('60'))
        self.assertEqual(len(root.xpath('.//w:tbl', namespaces=NS)), 1)
        self.assertEqual(''.join(root.xpath('.//w:tc//w:t/text()', namespaces=NS)), '560')
        self.assertEqual(struck(root), '5')
        self.assertEqual(marked(root), '6')

    def test_removed_paragraph_before_table_is_not_inserted_in_cell(self):
        before, after = document('前文', '旧段落'), document('前文')
        for doc in (before, after):
            doc.add_table(rows=1, cols=1).cell(0, 0).text = '相同单元格'
        root, _ = self.compare(before, after)
        self.assertEqual(''.join(root.xpath('.//w:tc//w:t/text()', namespaces=NS)), '相同单元格')
        self.assertEqual(struck(root), '旧段落')
        self.assertEqual([ET.QName(n).localname for n in root.find(qn('w:body'))], ['p', 'p', 'tbl', 'sectPr'])

    def test_hyperlinks_and_bold_stay_intact(self):
        def make(value):
            doc = document()
            paragraph = doc.add_paragraph()
            link = OxmlElement('w:hyperlink')
            link.set(qn('w:anchor'), 'target')
            run = OxmlElement('w:r')
            props = OxmlElement('w:rPr')
            props.append(OxmlElement('w:b'))
            run.append(props)
            text = OxmlElement('w:t')
            text.text = value
            run.append(text)
            link.append(run)
            paragraph._p.append(link)
            return doc
        root, _ = self.compare(make('链接旧文字'), make('链接新文字'))
        self.assertEqual(struck(root), '旧')
        self.assertEqual(marked(root), '新')
        self.assertEqual(root.xpath('.//w:hyperlink/@w:anchor', namespaces=NS), ['target'])
        self.assertTrue(root.xpath('.//w:r[w:rPr/w:highlight]/w:rPr/w:b', namespaces=NS))

    def test_deletions_stay_outside_simple_field_results(self):
        def make(value):
            doc = document()
            field = OxmlElement('w:fldSimple')
            field.set(qn('w:instr'), ' REF target ')
            run = OxmlElement('w:r')
            text = OxmlElement('w:t')
            text.text = value
            run.append(text)
            field.append(run)
            doc.add_paragraph()._p.append(field)
            return doc
        root, _ = self.compare(make('旧结果'), make('新结果'))
        self.assertEqual(struck(root), '旧')
        self.assertFalse(root.xpath('.//w:fldSimple//w:strike', namespaces=NS))
        self.assertEqual(root.xpath('.//w:fldSimple/@w:instr', namespaces=NS), [' REF target '])

    def test_multiple_complex_field_deletions_remain_in_original_order(self):
        def make(value):
            doc = document()
            paragraph = doc.add_paragraph()
            for kind, text in (('begin', None), ('instrText', ' REF target '),
                               ('separate', None), ('t', value), ('end', None)):
                run = OxmlElement('w:r')
                node = OxmlElement('w:' + kind) if text is not None else OxmlElement('w:fldChar')
                if text is not None:
                    node.text = text
                else:
                    node.set(qn('w:fldCharType'), kind)
                run.append(node)
                paragraph._p.append(run)
            return doc
        root, _ = self.compare(make('aXbYcd'), make('abcd'))
        self.assertEqual(struck(root), 'XY')
        self.assertEqual(''.join(root.xpath('.//w:t/text()', namespaces=NS)), 'XYabcd')
        self.assertEqual(root.xpath('.//w:fldChar/@w:fldCharType', namespaces=NS), ['begin', 'separate', 'end'])

    def test_same_content_is_returned_without_changes(self):
        value = data(document('保持相同'))
        result, counts = compare_docx(value, value, deletions='strike')
        self.assertEqual(result, value)
        self.assertEqual(counts['changed_paragraphs'], 0)

    def test_invalid_mode_fails(self):
        value = data(document('Text'))
        with self.assertRaisesRegex(ValueError, 'deletions must be'):
            compare_docx(value, value, deletions='native-revisions')
