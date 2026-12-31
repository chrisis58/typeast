"""Logical section marks are submitted by Transform and consumed after the final AST scan."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.enum.section import WD_SECTION
from typeast import DiagnosticError, RenderEngine, render_docx, renderer
from typeast.workspace import parse, configure_pandoc, inspect_extensions, inspect_pipeline, publish


class SectionMarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / 'pyproject.toml').write_text('[tool.typeast]\nsource-root = "."\noutput-dir = "out"\n')
        self.entry = self.root / 'book.md'

    def source(self, text):
        self.entry.write_text(text, encoding='utf8')
        return self.entry

    def doc(self, text, *handlers):
        return Document(BytesIO(render_docx(self.source(text), engine=RenderEngine(*handlers))))

    def test_leading_bookmarks_follow_their_section_not_the_previous_paragraph(self):
        @renderer.write('Header')
        def observe(ctx):
            self.assertEqual(ctx.native.text, 'Next')

        for mode in ('before', 'none'):
            with self.subTest(mode=mode):
                doc = self.doc('[Go](#next)\n\n::: {#part .section page-break="' + mode +
                               '"}\n\n# Next {#next}\n\nText\n\n:::', observe)
                body = doc._element.body
                self.assertEqual(len(doc.sections), 2)
                split, = body.xpath('./w:p[w:pPr/w:sectPr]')
                heading, = body.xpath('./w:p[.//w:t="Next"]')
                for name in ('part', 'next'):
                    mark, = body.xpath(f'./w:bookmarkStart[@w:name="{name}"]')
                    self.assertLess(body.index(split), body.index(mark))
                    self.assertLess(body.index(mark), body.index(heading))
                self.assertEqual(body.xpath('.//w:hyperlink/@w:anchor'), ['next'])

    def test_bookmarks_already_open_or_closed_at_a_boundary_stay_in_place(self):
        before = '```{=openxml}\n<w:bookmarkStart w:name="outer" w:id="810"/>\n```\n\nBefore'
        inner = ('```{=openxml}\n<w:bookmarkStart w:name="empty" w:id="811"/>'
                 '<w:bookmarkEnd w:id="811"/><w:bookmarkStart w:name="span" w:id="812"/>\n```')
        end = '```{=openxml}\n<w:bookmarkEnd w:id="812"/><w:bookmarkEnd w:id="810"/>\n```'
        body = self.doc(f'{before}\n\n::: section\n\n{inner}\n\nFirst\n\nLast\n\n{end}\n\n:::')._element.body
        split, = body.xpath('./w:p[w:pPr/w:sectPr]')
        outer, empty, span = body.xpath('./w:bookmarkStart')
        self.assertLess(body.index(outer), body.index(split))
        self.assertLess(body.index(empty), body.index(split))
        self.assertLess(body.index(split), body.index(span))
        self.assertEqual(body.xpath('./w:bookmarkEnd/@w:id'), ['811', '812', '810'])

    def test_only_section_divs_request_breaks(self):
        text = ('# Ordinary heading {.section}\n\nText with [a span]{.section}.\n\n'
                '::: section\nInside\n:::\n\nAfter')
        plan = inspect_pipeline(self.source(text), final=True, explain='.section')
        self.assertEqual({item['node'] for item in plan['explain']}, {'Header', 'Span', 'Div'})
        mark, = plan['sections']
        div, = [item for item in plan['explain'] if item['node'] == 'Div']
        self.assertEqual((mark['transform'], mark['index']), ('transform::section', div['index']))
        self.assertEqual([s.start_type for s in self.doc(text).sections[1:]], [WD_SECTION.CONTINUOUS] * 2)

    def test_old_class_is_inert_and_old_rule_name_is_unknown(self):
        text = 'Before\n\n::: standalone\nBody\n:::\n\nAfter'
        self.assertEqual(inspect_pipeline(self.source(text), final=True)['sections'], [])
        self.assertEqual(len(self.doc(text).sections), 1)
        with self.assertRaises(DiagnosticError) as caught:
            inspect_extensions('renderer', name='standalone', builtins=True)
        self.assertEqual(caught.exception.code, 'unknown_rule')

    def test_section_div_inside_a_list_is_an_invalid_boundary(self):
        self.source('- Item\n\n  ::: section\n  Nested\n  :::')
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry, final=True)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension),
                         ('invalid_section_boundary', 'transform', 'transform::section'))
        self.assertEqual(error.match['node'], 'Div')

    def test_section_parameters_only_apply_under_the_current_transform_name(self):
        for name, expected in (('section', 'all'), ('standalone', 'none')):
            with self.subTest(name=name):
                text = f'---\nclasses: [section]\nparams:\n  transform:\n    {name}: {{page-break: all}}\n---\nText'
                mark, = inspect_pipeline(self.source(text), final=True)['sections']
                self.assertEqual((mark['transform'], mark['page_break'], mark['exclusive']),
                                 ('transform::section', expected, True))

    def test_section_is_a_transform_and_write_runs_before_layout(self):
        seen = []

        @renderer.transform('Div.chapter')
        def label(ctx):
            ctx.section.export('title', ctx.meta['title'])

        @renderer.write('Div.chapter')
        def edit(ctx):
            seen.append(('write', [p.text for p in ctx.elements]))

        @renderer.layout(':root')
        def apply(ctx):
            seen.append(('layout', ctx.section_index, ctx.exports['title']))

        first = '::: {.chapter .section title="A"}\nFirst\n:::'
        second = '::: {.chapter .section title="B"}\nSecond\n:::'
        doc = self.doc(first + '\n\n' + second, label, edit, apply)
        self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.CONTINUOUS])
        self.assertEqual(seen, [('write', ['First']), ('write', ['Second']), ('layout', 0, 'A'), ('layout', 1, 'B')])
        self.assertNotIn('section', ''.join(p.text for p in doc.paragraphs))
        self.assertNotIn('bookmarkStart', doc._element.xml)

    def test_only_marked_nodes_start_sections_and_adjacent_requests_coalesce(self):
        plain = '::: chapter\nA\n:::\n\n::: chapter\nB\n:::'
        self.assertEqual(len(self.doc(plain).sections), 1)
        decorated = '::: {.section page-break="after"}\nA\n:::\n\n::: section\nB\n:::'
        doc = self.doc(decorated)
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(doc.sections[1].start_type, WD_SECTION.NEW_PAGE)
        self.assertEqual(len(self.doc('Before\n\n::: section\n\n:::\n\nAfter').sections), 1)

    def test_empty_range_cannot_force_an_adjacent_section_onto_a_new_page(self):
        blank = '::: {.section page-break="all"}\n\n:::'
        block = '::: section\nText\n:::'
        for text in ('Before\n\n' + blank + '\n\n' + block, block + '\n\n' + blank + '\n\nAfter'):
            with self.subTest(text=text):
                doc = self.doc(text)
                self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.CONTINUOUS])

    def test_inactive_layout_has_no_coverage_requirement(self):
        @renderer.layout('.banner', docx_keys=('optional-setting',))
        def optional(ctx):
            self.fail('layout must wait for its option')

        doc = self.doc('Before\n\n::: banner\nText\n:::\n\nAfter', optional)
        self.assertEqual(len(doc.sections), 1)

    def test_native_breaks_bound_whole_sections_and_absorb_adjacent_requests(self):
        seen = []

        @renderer.layout('.banner')
        def record(ctx):
            seen.append(ctx.section_index)

        native = '```{=openxml}\n<w:p><w:pPr><w:sectPr/></w:pPr></w:p>\n```'
        for classes in ('banner', 'banner .section'):
            for first in (True, False):
                part = '::: {.' + classes + '}\nInside\n:::'
                items = [part, native, 'Outside'] if first else ['Outside', native, part]
                with self.subTest(classes=classes, first=first):
                    seen.clear()
                    doc = self.doc('\n\n'.join(items), record)
                    self.assertEqual(len(doc.sections), 2)
                    self.assertEqual(seen, [0 if first else 1])
        seen.clear()
        with self.assertRaises(DiagnosticError) as caught:
            self.doc('Outside\n\n```{=html}\n<hr>\n```\n\n::: banner\nInside\n:::', record)
        self.assertEqual(caught.exception.code, 'partial_section')
        self.assertFalse(seen)

    def test_exclusive_ranges_reject_custom_marks_in_both_directions_and_on_the_same_node(self):
        @renderer.transform('.chapter')
        def chapter(ctx):
            ctx.section.mark()

        for sample in (':::: section\n\n::: chapter\nA\n:::\n\n::::',
                       ':::: chapter\n\n::: section\nA\n:::\n\n::::',
                       '::: {.chapter .section}\nA\n:::'):
            with self.subTest(sample=sample), self.assertRaises(DiagnosticError) as caught:
                self.doc(sample, chapter)
            self.assertEqual((caught.exception.code, caught.exception.stage), ('section_overlap', 'transform'))

        @renderer.transform(':root')
        def twice(ctx):
            ctx.section.mark()
            ctx.section.mark()

        with self.assertRaises(DiagnosticError) as caught:
            self.doc('Text', twice)
        self.assertEqual(caught.exception.code, 'section_overlap')

    def test_surviving_mark_and_reported_request_have_separate_lifetimes(self):
        @renderer.transform('.part')
        def replace(ctx):
            ctx.section.mark(page_break='before')
            return deepcopy(ctx.node)

        engine = RenderEngine(replace)
        engine.render(self.source('::: part\nText\n:::'))
        run, = [r for r in engine.trace.rules if r['name'] == 'replace']
        self.assertEqual(run['section_mark'], dict(page_break='before', exclusive=False))
        self.assertEqual(engine.layout_plan.sections, [])

    def test_offline_section_examples_create_the_documented_sections(self):
        for lang, heading in (('en', 'Appendix'), ('zh-CN', '附录')):
            with self.subTest(lang=lang):
                detail = inspect_extensions('renderer', name='section', builtins=True, lang=lang)['detail']
                self.assertEqual((detail['stage'], detail['selector'], detail['key']),
                                 ('transform', 'Div.section', 'pagination.section'))
                text = detail['documentation']
                example, = re.findall(r'````markdown\n(.*?)\n````', text, re.S)
                doc = self.doc(example)
                self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.NEW_PAGE, WD_SECTION.CONTINUOUS])
                self.assertEqual([s.header.paragraphs[0].text for s in doc.sections], ['', heading, ''])
                front, = re.findall(r'```yaml\n(.*?)\n```', text, re.S)
                (self.root / 'chapter.md').write_text(front + '\nA', encoding='utf8')
                link = '[A](chapter.md){.compose}'
                doc = self.doc(link + '\n\n' + link)
                self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.NEW_PAGE])

    def test_layout_can_span_whole_sections_but_cannot_split_one(self):
        calls = []

        @renderer.layout('.banner')
        def title(ctx):
            calls.append((ctx.section_index, ctx.is_first))

        group = ':::: banner\n\n::: section\nOne\n:::\n\n::: section\nTwo\n:::\n\n::::'
        doc = self.doc('Outside\n\n' + group + '\n\nOutside', title)
        self.assertEqual(len(doc.sections), 4)
        self.assertEqual(calls, [(1, True), (2, False)])
        calls.clear()
        block = '::: banner\nHalf\n:::'
        for text in ('Before\n\n' + block, block + '\n\nAfter'):
            with self.subTest(text=text), self.assertRaises(DiagnosticError) as error:
                RenderEngine(title).render(self.source(text))
            exc = error.exception
            self.assertEqual((exc.code, exc.stage, exc.extension), ('partial_section', 'layout', 'layout::title'))
            self.assertEqual(exc.match['ast_stage'], 'final')
        self.assertEqual(calls, [])
        self.assertEqual(len(self.doc(block, title).sections), 1)
        self.assertEqual(calls, [(0, True)])

    def test_local_docx_options_do_not_create_a_section(self):
        path = self.root / 'part.md'
        link = 'Before\n\n[part](part.md){.compose}\n\nAfter'
        options = 'docx:\n  page-numbering: {format: upperRoman, start: 4}\n---\nContent'
        path.write_text('---\n' + options, encoding='utf8')
        parse(self.source(link))
        with self.assertRaises(DiagnosticError) as caught:
            inspect_pipeline(self.entry, final=True)
        self.assertEqual((caught.exception.code, caught.exception.path), ('partial_section', str(path)))
        path.write_text('---\nclasses: [section]\n' + options, encoding='utf8')
        doc = self.doc(link)
        self.assertEqual(len(doc.sections), 3)
        self.assertEqual(doc.sections[1]._sectPr.xpath('w:pgNumType/@w:start'), ['4'])

    def test_nested_section_is_rejected_only_after_transform(self):
        child = self.root / 'chapter.md'
        child.write_text('---\nclasses: [section]\n---\nChapter')
        for text in (':::: section\n\n[chapter](chapter.md){.compose}\n\n::::',
                     '---\nclasses: [section]\n---\n[chapter](chapter.md){.compose}'):
            parse(self.source(text))
            self.assertNotIn('sections', inspect_pipeline(self.entry))
            for action in (lambda: inspect_pipeline(self.entry, final=True), lambda: publish(self.entry)):
                with self.subTest(text=text), self.assertRaises(DiagnosticError) as caught:
                    action()
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension),
                                 ('section_overlap', 'transform', 'transform::section'))
                self.assertEqual(error.path, str(child))
                self.assertEqual(error.match['ast_stage'], 'final')
                self.assertIn('section', error.match['classes'])
        self.assertFalse((self.root / 'out/book.docx').exists())

    def test_section_is_inert_without_the_registered_builtin(self):
        from typeast.builtins import composable_markdown
        from typeast import RenderPipeline

        entry = self.source('One\n\n::: section\nTwo\n:::\n\nThree')
        raw = render_docx(entry, engine=RenderPipeline(composable_markdown))
        self.assertEqual(len(Document(BytesIO(raw)).sections), 1)
        self.assertEqual(len(Document(BytesIO(render_docx(entry))).sections), 3)

    def test_overlap_uses_the_final_ancestry_after_deferred_moves(self):
        @renderer.transform(':root', when='leave')
        def move(ctx):
            def nest():
                blocks = ctx.node['blocks']
                blocks[0]['c'][1].append(blocks.pop())
            ctx.defer(nest)

        with self.assertRaises(DiagnosticError) as caught:
            self.doc('::: section\nA\n:::\n\n::: section\nB\n:::', move)
        self.assertEqual(caught.exception.code, 'section_overlap')
        self.assertEqual(caught.exception.match['ast_stage'], 'final')

    def test_root_and_child_marks_keep_distinct_exports_without_replaying_outer_breaks(self):
        @renderer.transform(':root')
        def root(ctx):
            ctx.section.mark(page_break='all')
            ctx.section.export('part', 'document')

        @renderer.transform('.inner')
        def child(ctx):
            ctx.section.mark()
            ctx.section.export('part', 'inner')

        seen = []

        @renderer.layout(':root')
        def log(ctx):
            seen.append(ctx.exports['part'])

        doc = self.doc('Lead\n\n::: inner\nInside\n:::\n\nTail', root, child, log)
        self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.CONTINUOUS] * 2)
        self.assertEqual(seen, ['document', 'inner', 'document'])

    def test_marks_follow_retained_objects_and_exports_after_defer(self):
        @renderer.transform('Div.item')
        def prepare(ctx):
            ctx.section.mark()
            ctx.section.export('title', ctx.meta['title'])

        @renderer.transform(':root', when='leave')
        def move(ctx):
            ctx.defer(lambda: ctx.node['blocks'].reverse())

        observed = []

        @renderer.layout(':root')
        def headers(ctx):
            observed.append(ctx.exports['title'])

        doc = self.doc('::: {.item title="one"}\nA\n:::\n\n::: {.item title="two"}\nB\n:::',
                       prepare, move, headers)
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(observed, ['two', 'one'])

    def test_removed_replaced_and_copied_nodes_start_with_no_marks(self):
        for mode in ('remove', 'replace', 'copy'):
            @renderer.transform('.item', when='leave')
            def change(ctx):
                ctx.section.mark(exclusive=True)
                if mode == 'remove':
                    return []
                if mode == 'replace':
                    return deepcopy(ctx.node)
                return [ctx.node, deepcopy(ctx.node)]

            with self.subTest(mode=mode):
                doc = self.doc('Before\n\n::: item\nInside\n:::\n\nAfter', change)
                self.assertEqual(len(doc.sections), 3 if mode == 'copy' else 1)

    def test_mark_is_closed_before_defer_and_arguments_are_checked(self):
        @renderer.transform(':root')
        def late(ctx):
            ctx.defer(ctx.section.mark)

        with self.assertRaises(DiagnosticError) as caught:
            self.doc('Text', late)
        self.assertEqual(caught.exception.stage, 'defer')
        for kwargs in (dict(exclusive=1), dict(page_break=True), dict(page_break='both'), dict(page_break=None)):
            @renderer.transform(':root')
            def invalid(ctx):
                ctx.section.mark(**kwargs)

            with self.subTest(kwargs=kwargs), self.assertRaises(DiagnosticError) as bad:
                self.doc('Text', invalid)
            self.assertEqual((bad.exception.code, bad.exception.extension),
                             ('invalid_section_mark', 'transform::invalid'))

    def test_section_inspection_exposes_final_requests_without_export_values(self):
        text = '---\nparams:\n  transform:\n    section: {page-break: before}\n---\n'
        self.source(text + '::: section\nA\n:::\n\n::: {.section page-break="after"}\nB\n:::')
        result = inspect_pipeline(self.entry, final=True)
        self.assertEqual([s['page_break'] for s in result['sections']], ['before', 'after'])
        self.assertTrue(all(s['exclusive'] and s['transform'] == 'transform::section' for s in result['sections']))
        self.assertTrue(all(s['path'] == str(self.entry) for s in result['sections']))
        self.assertEqual(len({s['section_id'] for s in result['sections']}), 2)
        self.assertEqual(result['layouts'], [])
        doc = Document(publish(self.entry))
        self.assertEqual(doc.sections[1].start_type, WD_SECTION.CONTINUOUS)
