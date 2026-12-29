"""Header style scopes inherit content, restore on exit, and retain numbering."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
import yaml
from typeast import RenderEngine, render_docx, renderer, select
from typeast.workspace import configure_pandoc


class HeaderStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = os.environ.get('PATH', '')
        cls.addClassCleanup(os.environ.__setitem__, 'PATH', original)
        configure_pandoc()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        Document().save(self.root / 'reference.docx')
        self.styles = {'Header': {'font-east-asian': '宋体', 'font-latin': '宋体'},
            'Header EN': {'type': 'paragraph', 'font-east-asian': '宋体', 'font-latin': 'Times New Roman'}}
        self.layouts = {
            'outer': {'header': {'left': 'Institution', 'right': {'title': True}}},
            'front': {'page-numbering': {'format': 'upperRoman', 'start': 1}},
            'english': {'header': {'style': 'Header EN'}},
            'review': {'header': {'left': 'Anonymous'}}}
        @renderer.transform('.chapter')
        def title(ctx):
            ctx.section.mark(page_break='all')
            ctx.section.export('header-title', ctx.meta['header-title'])

        self.engine = RenderEngine(title)
        for name in ('before', 'inside', 'more', 'after'):
            self.write(name + '.md', {'classes': ['chapter'], 'header-title': name}, 'Text.')

    def write(self, name, meta, body):
        path = self.root / name
        path.write_text('---\n' + yaml.safe_dump(meta, allow_unicode=True) + '---\n\n' + body + '\n', encoding='utf-8', newline='\n')
        return path

    def scope(self, name, body, fence=':::'):
        params = yaml.safe_dump(self.layouts[name], allow_unicode=True)
        return (f'{fence} {{.page-layout}}\n\n```{{.yaml .typeast-params}}\n'
                f'{params}```\n\n{body}\n{fence}')

    def entry(self, body):
        return self.write('any-name.md', {'docx': {
            'reference-doc': 'reference.docx', 'styles': self.styles}}, body)

    def snapshot(self, data):
        result = []
        for section in Document(BytesIO(data)).sections:
            p = section.header.paragraphs[0]
            num = section._sectPr.xpath('./w:pgNumType')
            result.append((p.text, p.style.name, dict(num[0].attrib) if num else None))
        return result

    def scoped(self):
        english = self.scope('english', '[Inside](inside.md){.compose}\n\n[More](more.md){.compose}')
        front = self.scope('front', '[Before](before.md){.compose}\n\n' + english
                           + '\n\n[After](after.md){.compose}', '::::')
        return self.entry(self.scope('outer', front, ':::::'))

    def test_style_only_scope_inherits_titles_and_restores_without_restart(self):
        data = render_docx(self.scoped(), engine=self.engine)
        snapshot = self.snapshot(data)
        self.assertEqual([row[:2] for row in snapshot], [
            ('Institution\tbefore', 'Header'), ('Institution\tinside', 'Header EN'),
            ('Institution\tmore', 'Header EN'), ('Institution\tafter', 'Header')])
        doc = Document(BytesIO(data))
        for index, section in enumerate(doc.sections):
            self.assertEqual(section._sectPr.xpath('w:pgNumType/@w:fmt'), ['upperRoman'])
            self.assertEqual(section._sectPr.xpath('w:pgNumType/@w:start'), ['1'] if index == 0 else [])
            self.assertTrue(section.footer._element.xpath('.//w:instrText[contains(., "PAGE")] | .//w:fldSimple[contains(@w:instr, "PAGE")]'))
        self.assertEqual(doc.styles['Header EN'].font.name, 'Times New Roman')
        self.assertEqual(doc.styles['Header'].font.name, '宋体')

    def test_duplicate_header_content_is_rejected(self):
        review = self.scope('review', '[Before](before.md){.compose}')
        path = self.entry(self.scope('outer', review, '::::'))
        with self.assertRaisesRegex(ValueError, 'both write.*header.content'):
            render_docx(path)

    def test_text_and_heading_modes_inherit_style_and_restore_columns(self):
        self.layouts['outer']['header']['style'] = 'Header EN'
        self.layouts['literal'] = {'header': {'text': 'Literal'}}
        self.layouts['field'] = {'header': {'heading': '1'}}
        self.write('inside.md', {'classes': ['section']}, '# Inside')
        literal = self.scope('literal', '[Before](before.md){.compose}')
        field = self.scope('field', '[Inside](inside.md){.compose}')
        english = self.scope('english', literal + '\n\n' + field, '::::')
        path = self.entry(english + '\n\n' + self.scope('outer', '[After](after.md){.compose}'))
        doc = Document(BytesIO(render_docx(path, engine=self.engine)))
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, 'Literal')
        self.assertTrue(doc.sections[1].header._element.xpath('.//w:fldSimple[contains(@w:instr,"STYLEREF 1")]'))
        self.assertEqual(doc.sections[-1].header.paragraphs[0].text, 'Institution\tafter')
        self.assertTrue(all(s.header.paragraphs[0].style.name == 'Header EN' for s in doc.sections))

    def test_parse_keeps_nested_header_scopes(self):
        tree = RenderEngine().parse(self.scoped())
        params = [div.params for div in select(tree, 'Div') if hasattr(div, 'params')]
        self.assertEqual([p['header'] for p in params if 'header' in p],
                         [self.layouts['outer']['header'], self.layouts['english']['header']])

    def test_invalid_styles_and_conflicting_modes_fail_clearly(self):
        self.styles['Character Only'] = {'type': 'character', 'bold': True}
        for header in ({'style': ''}, {'style': True}, {'style': 'Missing'}, {'style': 'Character Only'},
                       {'style': 'Header EN', 'unknown': 'x'}, {'text': 'a', 'heading': '1'},
                       {'text': 'a', 'left': 'b'}, {}):
            with self.subTest(header=header):
                self.layouts['english']['header'] = header
                with self.assertRaisesRegex(ValueError, 'header'):
                    render_docx(self.scoped(), engine=self.engine)

    def local_entry(self, *, static=False):
        if static:
            self.layouts['outer']['header']['right'] = 'Fixed'
        self.write('inside.md', {'classes': ['chapter'], 'header-title': 'inside', 'docx': {'header-style': 'Header EN'}}, 'Text.')
        parts = '\n\n'.join(f'[{name.title()}]({name}.md){{.compose}}' for name in ('before', 'inside', 'more', 'after'))
        return self.entry(self.scope('outer', self.scope('front', parts), '::::'))

    def test_frontmatter_style_is_local_and_preserves_numbering(self):
        rows = self.snapshot(render_docx(self.local_entry(), engine=self.engine))
        self.assertEqual([r[:2] for r in rows], [('Institution\tbefore', 'Header'),
            ('Institution\tinside', 'Header EN'), ('Institution\tmore', 'Header'), ('Institution\tafter', 'Header')])
        for index, row in enumerate(rows):
            self.assertEqual(list(row[2].values()), ['upperRoman', '1'] if index == 0 else ['upperRoman'])

    def test_static_header_style_follows_explicit_boundaries_and_restores(self):
        rows = self.snapshot(render_docx(self.local_entry(static=True), engine=self.engine))
        self.assertEqual([r[:2] for r in rows], [('Institution\tFixed', 'Header'),
            ('Institution\tFixed', 'Header EN'), ('Institution\tFixed', 'Header'), ('Institution\tFixed', 'Header')])
        self.assertTrue(all('upperRoman' in r[2].values() for r in rows))

    def test_parse_keeps_child_header_style_local(self):
        tree = RenderEngine().parse(self.local_entry())
        self.assertNotIn('header-style', tree['meta']['docx']['c'])
        params = [div.params for div in select(tree, 'Div') if hasattr(div, 'params')]
        self.assertEqual([p['docx']['header-style'] for p in params if 'header-style' in p.get('docx', {})],
                         ['Header EN'])

    def native_reference(self):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        reference = Document(self.root / 'reference.docx')
        section = reference.sections[0]
        section.header.paragraphs[0].text = 'Native header'
        section.footer.paragraphs[0].text = 'Native footer'
        number = OxmlElement('w:pgNumType')
        number.set(qn('w:fmt'), 'decimal')
        number.set(qn('w:start'), '4')
        section._sectPr.append(number)
        reference.save(self.root / 'reference.docx')

    def test_standalone_style_preserves_native_header_and_numbering(self):
        self.native_reference()
        path = self.write('standalone.md', {'docx': {'reference-doc': 'reference.docx',
            'header-style': 'Header EN', 'styles': self.styles}}, 'Text.')
        doc = Document(BytesIO(render_docx(path)))
        self.assertEqual(len(doc.sections), 1)
        section = doc.sections[0]
        self.assertEqual(section.header.paragraphs[0].text, 'Native header')
        self.assertEqual(section.header.paragraphs[0].style.name, 'Header EN')
        self.assertEqual(section.footer.paragraphs[0].text, 'Native footer')
        self.assertEqual(section._sectPr.xpath('w:pgNumType/@w:start'), ['4'])

    def test_document_default_restored_after_local_override_with_native_header(self):
        self.native_reference()
        self.write('inside.md', {'classes': ['section'], 'docx': {'header-style': 'Header'}}, 'Text.')
        path = self.write('assembled.md', {'docx': {
            'reference-doc': 'reference.docx', 'header-style': 'Header EN', 'styles': self.styles}},
            '[Before](before.md){.compose}\n\n[Inside](inside.md){.compose}\n\n[More](more.md){.compose}')
        doc = Document(BytesIO(render_docx(path)))
        self.assertEqual([s.header.paragraphs[0].style.name for s in doc.sections], ['Header EN', 'Header', 'Header EN'])
        self.assertTrue(all(s.header.paragraphs[0].text == 'Native header' for s in doc.sections))
        self.assertTrue(all(s.footer.paragraphs[0].text == 'Native footer' for s in doc.sections))
        for index, section in enumerate(doc.sections):
            self.assertEqual(section._sectPr.xpath('w:pgNumType/@w:fmt'), ['decimal'])
            self.assertEqual(section._sectPr.xpath('w:pgNumType/@w:start'), ['4'] if index == 0 else [])

    def test_native_header_links_survive_independent_style_sections(self):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        self.native_reference()
        reference = Document(self.root / 'reference.docx')
        header = reference.sections[0].header
        relation = header.part.relate_to('https://example.com/reference', RT.HYPERLINK, is_external=True)
        link = OxmlElement('w:hyperlink')
        link.set(qn('r:id'), relation)
        run = OxmlElement('w:r')
        text = OxmlElement('w:t')
        text.text = 'Docs'
        run.append(text)
        link.append(run)
        header.paragraphs[0]._p.append(link)
        reference.save(self.root / 'reference.docx')
        self.write('inside.md', {'classes': ['section'], 'docx': {'header-style': 'Header EN'}}, 'Text.')
        entry = self.write('native.md', {'docx': {
            'reference-doc': 'reference.docx', 'styles': self.styles}},
            '[Before](before.md){.compose}\n\n[Inside](inside.md){.compose}\n\n[More](more.md){.compose}')
        document = Document(BytesIO(render_docx(entry)))
        self.assertEqual(len(document.sections), 3)
        for section in document.sections:
            part = section.header.part
            ids = section.header._element.xpath('.//w:hyperlink/@r:id')
            self.assertEqual(len(ids), 1)
            self.assertEqual(part.rels[ids[0]].target_ref, 'https://example.com/reference')
            self.assertEqual(section.header.paragraphs[0].text, 'Native headerDocs')

    def test_bad_frontmatter_style_fails_for_entries_and_children(self):
        self.styles['Character Only'] = {'type': 'character', 'bold': True}
        for value in ('', True, [], {}, 'Missing', 'Character Only'):
            for assembled in (False, True):
                with self.subTest(value=value, assembled=assembled):
                    path = self.write('inside.md', {'docx': {'header-style': value,
                        'reference-doc': 'reference.docx', 'styles': self.styles}}, 'Text.')
                    if assembled:
                        path = self.entry(self.scope('outer', '[Inside](inside.md){.compose}'))
                    with self.assertRaisesRegex(ValueError, 'header.style|header-style'):
                        render_docx(path)


if __name__ == '__main__':
    unittest.main()
