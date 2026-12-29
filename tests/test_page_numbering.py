"""Exercise DOCX page numbering through real Pandoc and nested sections."""
from io import BytesIO
from zipfile import ZipFile
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.oxml.ns import qn
import yaml

from typeast import RenderEngine, render_docx, renderer, select
from typeast.workspace import publish, configure_pandoc


@renderer.transform('.chapter', name='chapter-section')
def chapter_section(ctx):
    ctx.section.mark(page_break='all')


@renderer.transform('.chapter', name='chapter', when='leave')
def chapter(ctx):
    ctx.section.export('header-title', ctx.meta['header-title'])
    return None


def page_layout(params, body, fence=':::'):
    return (f'{fence} {{.page-layout}}\n\n```{{.yaml .typeast-params}}\n'
            f'{params}\n```\n\n{body}\n{fence}')


class PageNumberingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        Document().save(self.root / 'reference.docx')

    def write(self, name, params=None, body='Text'):
        path = self.root / name
        path.write_text('---\n' + yaml.safe_dump(params or {}) + '---\n\n' + body + '\n', encoding='utf-8')
        return path

    def sections(self, data):
        doc = Document(BytesIO(data))
        result = []
        for section in doc.sections:
            page = section._sectPr.find(qn('w:pgNumType'))
            result.append(None if page is None else (page.get(qn('w:fmt')), page.get(qn('w:start'))))
            if page is not None:
                fields = section.footer._element.xpath('.//w:fldSimple/@w:instr | .//w:instrText/text()')
                self.assertTrue(any('PAGE' in field for field in fields))
        return result

    def test_single_document_defaults_and_missing_format_or_start(self):
        for value, expected in [({'format': 'decimal', 'start': 5}, ('decimal', '5')),
                                ({'format': 'upperRoman', 'start': 2}, ('upperRoman', '2')),
                                ({'format': 'lowerRoman'}, ('lowerRoman', None)),
                                ({'start': 3}, ('decimal', '3'))]:
            with self.subTest(value=value):
                entry = self.write('arbitrary.md', {'docx': {'page-numbering': value}})
                self.assertEqual(self.sections(render_docx(entry)), [expected])

    def test_header_title_property_normalizes_spaces_without_altering_letters(self):
        entry = self.write('title.md', {'header-title': 'Winter  Abstract'})
        with ZipFile(BytesIO(render_docx(entry))) as data:
            self.assertIn(b'>Winter Abstract<', data.read('docProps/custom.xml'))

    def test_document_default_and_local_override_across_continuous_leaves(self):
        self.write('first.md')
        self.write('second.md', {'classes': ['section'], 'docx': {'page-numbering': {'format': 'upperRoman', 'start': 3}}})
        self.write('third.md')
        entry = self.write('assembly.md', {'docx': {
            'page-numbering': {'format': 'lowerRoman', 'start': 7}}},
            '[First](first.md){.compose}\n\n[Second](second.md){.compose}\n\n[Third](third.md){.compose}')
        self.assertEqual(self.sections(render_docx(entry)), [('lowerRoman', '7'), ('upperRoman', '3'), ('upperRoman', None)])

    def test_local_start_applies_once_per_composed_source_across_marked_sections(self):
        self.write('part.md', {'classes': ['section']})
        self.write('restart.md', {'classes': ['section'], 'docx': {'page-numbering': {'start': 8}}})
        self.write('group.md', {'docx': {'page-numbering': {'format': 'upperRoman', 'start': 4}}},
                   '[A](part.md){.compose}\n\n[B](part.md){.compose}\n\n'
                   '[C](restart.md){.compose}\n\n[D](part.md){.compose}')
        book = self.write('book.md', body='[First](group.md){.compose}\n\n[Repeat](group.md){.compose}')
        group = [('upperRoman', '4'), ('upperRoman', None), ('upperRoman', '8'), ('upperRoman', None)]
        self.assertEqual(self.sections(render_docx(book)), group * 2)

    def test_partial_local_values_continue_current_section_numbering(self):
        values = [{'format': 'upperRoman', 'start': 2}, None, {}, {'start': 7}, {'format': 'decimal'}]
        for index, value in enumerate(values):
            params = {'classes': ['section']}
            if value is not None:
                params['docx'] = {'page-numbering': value}
            self.write(f'part{index}.md', params)
        entry = self.write('assembly.md', {},
                           '\n\n'.join(f'[Part](part{index}.md){{.compose}}' for index in range(len(values))))
        self.assertEqual(self.sections(render_docx(entry)), [
            ('upperRoman', '2'), ('upperRoman', None), ('upperRoman', None), ('upperRoman', '7'), ('decimal', None)])

    def grouped_entry(self):
        for name in ('before', 'b', 'c', 'd', 'e', 'f', 'after'):
            params = {'classes': ['chapter'], 'header-title': name.upper()}
            if name == 'b':
                params['docx'] = {'page-numbering': {'start': 4}}
            elif name == 'd':
                params['docx'] = {'page-numbering': {'format': 'lowerRoman'}}
            self.write(name + '.md', params)
        running = 'header: {left: Document, right: {title: true}}'
        front = 'page-numbering: {format: upperRoman, start: 1}'
        sections = [
            page_layout(front, '[B](b.md){.compose}\n\n[C](c.md){.compose}'),
            page_layout('page-numbering: {format: decimal, start: 1}', '[D](d.md){.compose}\n\n[E](e.md){.compose}'),
            page_layout('page-numbering: {format: upperRoman}', '[F](f.md){.compose}'),
        ]
        body = '\n\n'.join([
            '[Before](before.md){.compose}',
            page_layout(running, '\n\n'.join(sections), '::::'),
            '[After](after.md){.compose}',
            page_layout(running, page_layout(front, '[C](c.md){.compose}'), '::::'),
        ])
        return self.write('assembly.md', {'docx': {
            'page-numbering': {'format': 'lowerRoman', 'start': 7},
            'reference-doc': 'reference.docx'}}, body)

    def test_nested_groups_local_priority_dynamic_headers_and_reentry(self):
        data = render_docx(self.grouped_entry(), engine=RenderEngine(chapter, chapter_section))
        self.assertEqual(self.sections(data), [
            ('lowerRoman', '7'), ('upperRoman', '4'), ('upperRoman', None),
            ('lowerRoman', '1'), ('decimal', None), ('upperRoman', None),
            ('lowerRoman', None), ('upperRoman', '1')])
        headers = [''.join(s.header._element.xpath('.//w:t/text()')) for s in Document(BytesIO(data)).sections]
        self.assertEqual(headers, ['', 'DocumentB', 'DocumentC', 'DocumentD',
                                   'DocumentE', 'DocumentF', '', 'DocumentC'])

    def test_adjacent_repeated_group_restarts_but_dynamic_header_does_not(self):
        self.write('part.md', {'classes': ['chapter'], 'header-title': 'Same title'})
        segment = 'page-numbering: {format: decimal, start: 1}\nheader: {right: {title: true}}'
        first = page_layout(segment, '[A](part.md){.compose}\n\n[B](part.md){.compose}')
        second = page_layout(segment, '[C](part.md){.compose}')
        entry = self.write('assembly.md', {'docx': {'reference-doc': 'reference.docx'}}, first + '\n\n' + second)
        self.assertEqual(self.sections(render_docx(entry, engine=RenderEngine(chapter, chapter_section))), [('decimal', '1'), ('decimal', None), ('decimal', '1')])

    def test_leaving_numbered_group_restores_unnumbered_default(self):
        self.write('part.md', {'classes': ['section']})
        numbered = page_layout('page-numbering: {format: decimal, start: 1}', '[Inside](part.md){.compose}')
        entry = self.write('assembly.md', body='[Before](part.md){.compose}\n\n' + numbered
                           + '\n\n[After](part.md){.compose}')
        data = render_docx(entry)
        self.assertEqual(self.sections(data), [None, ('decimal', '1'), None])
        doc = Document(BytesIO(data))
        self.assertFalse(doc.sections[-1].footer._element.xpath('.//w:fldSimple | .//w:instrText'))

    def test_parse_preserves_nested_page_numbering(self):
        entry = self.grouped_entry()
        tree = RenderEngine(chapter, chapter_section).parse(entry)
        self.assertNotIn('page-numbering', tree['meta'])
        self.assertIn('page-numbering', tree['meta']['docx']['c'])
        locals_ = [div.params for div in select(tree, 'Div') if hasattr(div, 'params')]
        self.assertTrue(any('page-numbering' in value.get('docx', {}) for value in locals_))
        self.assertTrue(all('page-numbering' not in value for value in locals_ if 'typeast' in value))
        self.assertTrue(any('page-numbering' in value for value in locals_ if 'typeast' not in value))

    def test_composed_flow_inside_another_layout_retains_sources_and_page_numbers(self):
        self.write('a.md', {'classes': ['section'], 'docx': {'page-numbering': {'start': 9}}})
        self.write('b.md')
        inner = page_layout('page-numbering: {format: upperRoman, start: 1}', '[A](a.md){.compose}\n\n[B](b.md){.compose}')
        self.write('group.md', body=inner)
        book = self.write('book.md', body=page_layout('{}', '[Group](group.md){.compose}'))
        calls = []

        @renderer.transform('Para')
        def observe(ctx):
            calls.append((ctx.path, hasattr(ctx, 'layout_groups')))

        RenderEngine(observe).render(book)
        self.assertEqual(calls, [(self.root / name, False)
                                 for name in ('a.md', 'b.md')])
        self.assertEqual(self.sections(render_docx(book)), [('upperRoman', '9'), ('upperRoman', None)])

    def test_yaml_include_and_workspace_defaults_merge_nested_values(self):
        (self.root / 'pyproject.toml').write_text('[tool.typeast]\ndefaults = "defaults.yml"\n', encoding='utf-8')
        (self.root / 'defaults.yml').write_text('docx:\n  page-numbering: {format: upperRoman, start: 2}\n', encoding='utf-8')
        (self.root / 'local.yml').write_text('docx:\n  page-numbering: {start: 4}\n', encoding='utf-8')
        entry = self.write('entry.md', {'include': 'local.yml'})
        output = publish(entry)
        self.assertEqual(self.sections(output.read_bytes()), [('upperRoman', '4')])

    def test_invalid_numbering_is_rejected_for_entry_and_part(self):
        for value in (True, {'format': 'Roman'}, {'start': 0}, {'start': 1.5}, {'unknown': 1}):
            for assembled in (False, True):
                with self.subTest(value=value, assembled=assembled):
                    entry = self.write('part.md', {'docx': {'page-numbering': value}})
                    if assembled:
                        entry = self.write('assembly.md', {}, '[Part](part.md){.compose}')
                    with self.assertRaisesRegex(ValueError, r'docx.page-numbering'):
                        render_docx(entry)

    def test_root_page_numbering_is_plain_metadata_without_a_matching_rule(self):
        path = self.write('entry.md', {'page-numbering': {'start': 4}})
        result = RenderEngine().render(path)
        self.assertIn('page-numbering', result['meta'])
        self.assertFalse(Document(BytesIO(render_docx(path))).sections[0]._sectPr.xpath('w:pgNumType'))


if __name__ == '__main__':
    unittest.main()
