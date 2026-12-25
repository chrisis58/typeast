"""Exercise DOCX page numbering through real Pandoc, sections and replay."""
from io import BytesIO
from zipfile import ZipFile
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.oxml.ns import qn
import yaml

from typeast.engine import nodes
from typeast import RenderEngine, expanded_markdown, render_docx, renderer
from typeast.workspace.pipeline import migrate_layout_groups
from typeast.workspace import publish, configure_pandoc


@renderer('chapter', section=True)
def chapter(ctx):
    ctx.section.export('header-title', ctx.params['header-title'])
    return ctx.blocks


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
        groups = (params or {}).get('docx', {}).pop('layout-groups', {})
        if groups:
            body = migrate_layout_groups(body, groups)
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
        self.write('second.md', {'docx': {'page-numbering': {'format': 'upperRoman', 'start': 3}}})
        self.write('third.md')
        entry = self.write('assembly.md', {'parser': 'composable-markdown', 'docx': {
            'page-numbering': {'format': 'lowerRoman', 'start': 7}}},
            '- [First](first.md)\n- [Second](second.md)\n- [Third](third.md)')
        self.assertEqual(self.sections(render_docx(entry)), [('lowerRoman', '7'), ('upperRoman', '3'), ('upperRoman', None)])

    def test_partial_local_values_continue_current_section_numbering(self):
        values = [{'format': 'upperRoman', 'start': 2}, None, {}, {'start': 7}, {'format': 'decimal'}]
        for index, value in enumerate(values):
            self.write(f'part{index}.md', {'docx': {'page-numbering': value}} if value is not None else {})
        entry = self.write('assembly.md', {'parser': 'composable-markdown'},
                           '\n'.join(f'- [Part](part{index}.md)' for index in range(len(values))))
        self.assertEqual(self.sections(render_docx(entry)), [
            ('upperRoman', '2'), ('upperRoman', None), ('upperRoman', None), ('upperRoman', '7'), ('decimal', None)])

    def grouped_entry(self):
        for name in ('before', 'b', 'c', 'd', 'e', 'f', 'after'):
            params = {'renderer': 'chapter', 'header-title': name.upper()}
            if name == 'b':
                params['docx'] = {'page-numbering': {'start': 4}}
            elif name == 'd':
                params['docx'] = {'page-numbering': {'format': 'lowerRoman'}}
            self.write(name + '.md', params)
        return self.write('assembly.md', {'parser': 'composable-markdown', 'docx': {
            'page-numbering': {'format': 'lowerRoman', 'start': 7},
            'reference-doc': 'reference.docx',
            'layout-groups': {
                'running': {'header': {'left': 'Document', 'right': {'title': True}}},
                'front': {'page-numbering': {'format': 'upperRoman', 'start': 1}},
                'resume': {'page-numbering': {'format': 'upperRoman'}},
                'body': {'page-numbering': {'format': 'decimal', 'start': 1}},
            }}}, """- [Before](before.md)

::::: running
:::: front
- [B](b.md)
- [C](c.md)
::::

::: body
- [D](d.md)
- [E](e.md)
:::

:::: resume
- [F](f.md)
::::
:::::

- [After](after.md)

:::: running
::: front
- [C](c.md)
:::
::::
""")

    def test_nested_groups_local_priority_dynamic_headers_and_reentry(self):
        data = render_docx(self.grouped_entry(), engine=RenderEngine(chapter))
        self.assertEqual(self.sections(data), [
            ('lowerRoman', '7'), ('upperRoman', '4'), ('upperRoman', None),
            ('lowerRoman', '1'), ('decimal', None), ('upperRoman', None),
            ('lowerRoman', None), ('upperRoman', '1')])
        headers = [''.join(s.header._element.xpath('.//w:t/text()')) for s in Document(BytesIO(data)).sections]
        self.assertEqual(headers, ['', 'DocumentB', 'DocumentC', 'DocumentD',
                                   'DocumentE', 'DocumentF', '', 'DocumentC'])

    def test_adjacent_repeated_group_restarts_but_dynamic_header_does_not(self):
        self.write('part.md', {'renderer': 'chapter', 'header-title': 'Same title'})
        entry = self.write('assembly.md', {'parser': 'composable-markdown', 'docx': {'reference-doc': 'reference.docx', 'layout-groups': {
            'segment': {'page-numbering': {'format': 'decimal', 'start': 1},
                        'header': {'right': {'title': True}}}}}},
            '::: segment\n- [A](part.md)\n- [B](part.md)\n:::\n\n'
            '::: segment\n- [C](part.md)\n:::')
        self.assertEqual(self.sections(render_docx(entry, engine=RenderEngine(chapter))), [('decimal', '1'), ('decimal', None), ('decimal', '1')])

    def test_leaving_numbered_group_restores_unnumbered_default(self):
        self.write('part.md')
        entry = self.write('assembly.md', {'parser': 'composable-markdown', 'docx': {'layout-groups': {
            'numbered': {'page-numbering': {'format': 'decimal', 'start': 1}}}}},
            '- [Before](part.md)\n\n::: numbered\n- [Inside](part.md)\n:::\n\n- [After](part.md)')
        data = render_docx(entry)
        self.assertEqual(self.sections(data), [None, ('decimal', '1'), None])
        doc = Document(BytesIO(data))
        self.assertFalse(doc.sections[-1].footer._element.xpath('.//w:fldSimple | .//w:instrText'))

    def test_expanded_roundtrip_preserves_nested_page_numbering(self):
        entry = self.grouped_entry()
        expected = self.sections(render_docx(entry, engine=RenderEngine(chapter)))
        expanded = self.root / 'expanded.md'
        expanded.write_bytes(expanded_markdown(entry, self.root, engine=RenderEngine(chapter)))
        tree = RenderEngine(chapter).expand(expanded)
        self.assertNotIn('page-numbering', tree['meta'])
        self.assertIn('page-numbering', tree['meta']['docx']['c'])
        locals_ = [yaml.safe_load(text) for attr, text in nodes(tree['blocks'], 'CodeBlock')
                   if 'typeast-params' in attr[1]]
        self.assertTrue(any('page-numbering' in value.get('docx', {}) for value in locals_))
        self.assertTrue(all('page-numbering' not in value for value in locals_ if 'typeast' in value))
        self.assertTrue(any('page-numbering' in value for value in locals_ if 'typeast' not in value))
        self.assertEqual(self.sections(render_docx(expanded, engine=RenderEngine(chapter))), expected)

    def test_replayed_flow_inside_another_layout_retains_sources_and_page_numbers(self):
        self.write('a.md', {'docx': {'page-numbering': {'start': 9}}})
        self.write('b.md')
        inner = {'inner': {'page-numbering': {'format': 'upperRoman', 'start': 1}}}
        entry = self.write('group.md', {'parser': 'composable-markdown', 'docx': {'layout-groups': inner}},
                           '::: inner\n- [A](a.md)\n- [B](b.md)\n:::')
        directory = self.root / 'copies'
        directory.mkdir()
        (directory / 'copy.md').write_bytes(expanded_markdown(entry, directory))
        outer = {'parser': 'composable-markdown', 'docx': {'layout-groups': {'outer': {}, **inner}}}
        book = self.write('book.md', outer, '::: outer\n- [Group](copies/copy.md)\n:::')
        calls = []

        def observe(ctx, blocks):
            calls.append((ctx.path, hasattr(ctx, 'layout_groups')))
            return blocks

        RenderEngine().render(book, wrap_part=observe)
        self.assertEqual(calls, [(self.root / name, False)
                                 for name in ('a.md', 'b.md')])
        self.assertEqual(self.sections(render_docx(book)), [('upperRoman', '9'), ('upperRoman', None)])

    def test_yaml_include_and_workspace_defaults_merge_nested_values(self):
        (self.root / 'workspace.yml').write_text('defaults: defaults.yml\n', encoding='utf-8')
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
                        entry = self.write('assembly.md', {'parser': 'composable-markdown'}, '- [Part](part.md)')
                    with self.assertRaisesRegex(ValueError, r'docx.page-numbering'):
                        render_docx(entry)

    def test_root_legacy_key_is_rejected_even_when_nested_value_exists(self):
        for nested in (False, True):
            for assembled in (False, True):
                with self.subTest(nested=nested, assembled=assembled):
                    params = {'page-numbering': {'format': 'decimal', 'start': 1}}
                    if nested:
                        params['docx'] = {'page-numbering': {'format': 'upperRoman', 'start': 2}}
                    entry = self.write('part.md', params)
                    if assembled:
                        entry = self.write('assembly.md', {'parser': 'composable-markdown'}, '- [Part](part.md)')
                    with self.assertRaisesRegex(ValueError, r'move root page-numbering to docx.page-numbering'):
                        render_docx(entry)


if __name__ == '__main__':
    unittest.main()
