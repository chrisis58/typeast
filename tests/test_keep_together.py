"""Real Pandoc exports of semantic same-page groups, independent of filename."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from typeast import render_docx
from typeast.workspace import configure_pandoc


class KeepTogetherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, text, name='arbitrary.md'):
        path = self.root / name
        path.write_text(text, encoding='utf-8', newline='\n')
        return path

    def export(self, text):
        return Document(BytesIO(render_docx(self.write(text))))

    def paragraphs(self, doc):
        return {p.text: p for p in doc.paragraphs if p.text}

    def assert_keep(self, paragraph, next):
        self.assertIs(paragraph.paragraph_format.keep_together, True)
        self.assertIs(paragraph.paragraph_format.keep_with_next, next)

    def test_plain_core_needs_no_configuration_and_does_not_leak(self):
        document = self.export('Before.\n\n::: keep-together\nFirst.\n\nSecond.\n:::\n\nAfter.')
        p = self.paragraphs(document)
        self.assertEqual([x.text for x in document.paragraphs], ['Before.', 'First.', 'Second.', 'After.'])
        self.assert_keep(p['First.'], True)
        self.assert_keep(p['Second.'], False)
        for name in ('Before.', 'After.'):
            self.assertIsNone(p[name].paragraph_format.keep_together)
            self.assertIsNone(p[name].paragraph_format.keep_with_next)

    def test_nested_groups_and_adjacent_groups_have_distinct_boundaries(self):
        document = self.export(':::: keep-together\nOuter.\n\n::: keep-together\nInner.\n:::\n\nLast.\n::::\n\n::: keep-together\nSeparate.\n:::')
        p = self.paragraphs(document)
        for name in ('Outer.', 'Inner.'):
            self.assert_keep(p[name], True)
        for name in ('Last.', 'Separate.'):
            self.assert_keep(p[name], False)

    def test_list_items_join_group_without_replacing_numbering(self):
        document = self.export('::: keep-together\nIntro.\n\n1. Alpha\n2. Beta\n\nLast.\n:::')
        p = self.paragraphs(document)
        for name in ('Intro.', 'Alpha', 'Beta'):
            self.assert_keep(p[name], True)
        self.assert_keep(p['Last.'], False)
        self.assertTrue(p['Alpha']._p.xpath('./w:pPr/w:numPr'))

    def test_table_rows_and_trailing_content_remain_in_group(self):
        document = self.export('::: keep-together\nCaption.\n\n| A | B |\n|---|---|\n| C | D |\n\nNote.\n:::\n\nOutside.')
        p = self.paragraphs(document)
        self.assert_keep(p['Caption.'], True)
        for row in document.tables[0].rows:
            self.assertTrue(row._tr.xpath('./w:trPr/w:cantSplit'))
            for cell in row.cells:
                self.assert_keep(cell.paragraphs[0], True)
        self.assert_keep(p['Note.'], False)
        self.assertIsNone(p['Outside.'].paragraph_format.keep_together)

    def test_terminal_table_stops_keep_chain_in_every_last_row_cell(self):
        document = self.export('::: keep-together\n| A | B |\n|---|---|\n| C | D |\n:::\n\nOutside.')
        table = document.tables[0]
        for cell in table.rows[0].cells:
            self.assert_keep(cell.paragraphs[0], True)
        for cell in table.rows[-1].cells:
            self.assert_keep(cell.paragraphs[0], False)

    def test_empty_group_leaves_no_marker_or_empty_paragraph(self):
        document = self.export('Before.\n\n::: keep-together\n:::\n\nAfter.')
        self.assertEqual([p.text for p in document.paragraphs], ['Before.', 'After.'])


if __name__ == '__main__':
    unittest.main()
