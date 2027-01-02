"""End-to-end layout rules with synthetic Markdown and native Word sections."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document
from typeast import (
    LayoutContext, LayoutTarget, RenderEngine, StyleSet, StyleSpec, render_docx, renderer,
)
from typeast.engine.execution import ExecutionTrace
from typeast.workspace import configure_pandoc, inspect_pipeline, publish


@renderer.transform('.chapter', name='chapter-section')
def chapter_section(ctx):
    ctx.section.mark(page_break='all')


@renderer.transform('.chapter', name='chapter', when='leave')
def chapter(ctx):
    ctx.section.export('header-title', ctx.path.stem.upper())
    return None


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text):
        file = self.root / name
        file.write_text(text, encoding='utf8')
        return file

    def test_nested_layout_order_native_document_and_binding_lifetime(self):
        calls = []
        styles = StyleSet('demo.layout', (StyleSpec('Label', 'paragraph', options={'bold': True}),))

        @renderer.layout('.label', name='label', styles=(styles,))
        def label(ctx):
            self.assertIsInstance(ctx, LayoutContext)
            self.assertEqual(len(ctx.document.sections), 3)
            self.assertIn('Label', ctx.styles)
            calls.append((ctx.section_index, ctx.meta['name'], ctx.is_first, ctx.exports['header-title']))
            ctx.report['title'] = ctx.exports['header-title']
            ctx.log.info('called')
            if ctx.meta['name'] == 'parent':
                ctx.section.header.is_linked_to_previous = False
                ctx.section.header.paragraphs[0].text = ctx.exports['header-title']

        source = self.write('book.md', '''---
---
:::: {.label name="parent"}

::: {.label name="child"}
[A](a.md){.compose}

[B](b.md){.compose}
:::

::: {.label name="child"}
[C](c.md){.compose}
:::

::::
''')
        for name in 'abc':
            self.write(name + '.md', '---\nclasses: [chapter]\n---\n# ' + name.upper())
        engine = RenderEngine(label, chapter, chapter_section)
        engine.parse(source)
        self.assertEqual(calls, [])
        self.assertEqual(engine.active_style_sets, [])
        engine.render(source)
        self.assertEqual(engine.active_style_sets, ['demo.layout'])
        data = render_docx(source, engine=engine)
        self.assertEqual(calls, [
            (0, 'parent', True, 'A'), (0, 'child', True, 'A'),
            (1, 'parent', False, 'B'), (1, 'child', False, 'B'),
            (2, 'parent', False, 'C'), (2, 'child', True, 'C')])
        self.assertEqual([s.header.paragraphs[0].text for s in Document(BytesIO(data)).sections], list('ABC'))
        records = [r['layout::label'] for r in engine.trace.layouts if 'layout::label' in r]
        self.assertEqual([r['sections'] for r in records], [[0, 1, 2], [0, 1], [2]])
        for record in records:
            self.assertEqual(set(record) - {'section_ids'}, {'source', 'sections', 'elapsed_seconds', 'report'})
            self.assertEqual(record['source'], 'book.md')
            self.assertEqual(record['report'], {str(i): {'title': 'ABC'[i]} for i in record['sections']})

    def test_layout_trace_orders_bindings_and_keeps_only_exceptions(self):
        trace = ExecutionTrace(None)
        rule = dict(identifier='layout::label', name='label')
        with patch('typeast.engine.execution.perf_counter', side_effect=[1, 1.125, 2, 2.25, 3, 3.5]):
            for scope, index, logical in [(3, 0, 0), (1, 1, 0), (3, 2, None)]:
                with trace.layout(rule, scope_index=scope, source='entry.md',
                                  section_index=index, section_id=logical) as run:
                    self.assertEqual(run.report, {})
                    if index == 0:
                        run.report['ok'] = False
        self.assertEqual(trace.layouts, [
            {'layout::label': {'source': 'entry.md', 'sections': [1], 'section_ids': {'1': 0},
                       'elapsed_seconds': 0.25, 'report': {}}},
            {'layout::label': {'source': 'entry.md', 'sections': [0, 2], 'section_ids': {'2': None},
                       'elapsed_seconds': 0.625, 'report': {'0': {'ok': False}}}}])

    def test_failure_records_the_attempted_section_and_partial_reports(self):
        @renderer.layout('.guard', name='guard')
        def guard(ctx):
            ctx.report['checked'] = ctx.section_index
            if not ctx.is_first:
                raise ValueError('second section')

        entry = self.write('book.md', '---\nclasses: [guard]\n---\n'
                           '[A](a.md){.compose}\n\n[B](b.md){.compose}\n\n[C](c.md){.compose}')
        for name in 'abc':
            self.write(name + '.md', '---\nclasses: [chapter]\n---\nText')
        engine = RenderEngine(chapter, guard, chapter_section)
        with self.assertRaisesRegex(ValueError, 'second section'):
            render_docx(entry, engine=engine)
        record, = [r['layout::guard'] for r in engine.trace.layouts if 'layout::guard' in r]
        self.assertEqual(record['sections'], [0, 1])
        self.assertEqual(record['report'], {'0': {'checked': 0}, '1': {'checked': 1}})
        self.assertEqual(record['status'], 'failed')
        self.assertEqual(record['failed_section'], 1)
        self.assertIn('second section', record['error'])
        render_docx(self.root / 'a.md', engine=engine)
        self.assertFalse(any('layout::guard' in r for r in engine.trace.layouts))

    def test_published_report_uses_relative_source_and_preserves_inspection(self):
        config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "out"\n')
        entry = self.write('book.md', '[ABC](parts/contents.md){.compose}')
        (self.root / 'parts').mkdir()
        self.write('parts/contents.md', '---\nclasses: [page-layout]\n'
                   'page-numbering: {format: upperRoman}\n---\n[A](a.md){.compose}\n\n[B](b.md){.compose}')
        for name in 'ab':
            self.write('parts/' + name + '.md', 'Chapter ' + name)
        binding, = inspect_pipeline(entry, config=config)['layouts']
        self.assertEqual(binding['scope_index'], 0)
        self.assertIn('page-numbering', binding['writes'])
        out = publish(entry, config=config, skip_hooks={'git-review'})
        renderer = json.loads(out.with_suffix('.build.json').read_bytes())['renderer']
        row, = renderer['layout']
        self.assertEqual(renderer['definitions'][binding['layout']]['stage'], 'layout')
        self.assertEqual(binding['layout'], 'layout::page-layout')
        record = row['layout::page-layout']
        self.assertGreaterEqual(record.pop('elapsed_seconds'), 0)
        self.assertEqual(record, {'source': 'parts/contents.md', 'sections': [0]})

    def test_providers_and_profiles_in_composed_layouts(self):
        seen = []

        @renderer.layout('.demo', name='demo')
        def demo(ctx):
            seen.append((ctx.meta, ctx.meta.inject('outer', default=None), ctx.meta.inject('inner', default=None)))

        @renderer.transform('.leaf', name='leaf', when='leave')
        def leaf(ctx):
            self.assertEqual(ctx.meta.inject('inner', default=None), 2)
            return None

        self.write('leaf.md', '---\nclasses: [leaf]\n---\nBody')
        self.write('mid.md', '''---
provide: {outer: one, inner: 1}
---
::: {.demo simple="text"}

```{.yaml .typeast-params}
provide: {inner: 2}
profiles:
  draft:
    options: [1, 2]
```

[X](leaf.md){.compose}
:::
''')
        book = self.write('entry.md', '---\nprofiles: {draft: {}}\n---\n[M](mid.md){.compose}')
        engine = RenderEngine(demo, leaf)
        engine.build_profile = 'draft'
        render_docx(book, engine=engine)
        self.assertEqual(seen, [({'simple': 'text', 'options': [1, 2]}, 'one', 2)])

    def test_local_layout_exit_and_validation(self):
        @renderer.layout(".test", name="test", writes="footer")
        def label(ctx):
            ctx.section.footer.is_linked_to_previous = False
            ctx.section.footer.paragraphs[0].text = ctx.meta["text"]

        engine = RenderEngine(label)
        book = self.write('book.md', 'Before\n\n::: {.section .test text="Only here"}\nInside\n:::\n\nAfter')
        doc = Document(BytesIO(render_docx(book, engine=engine)))
        self.assertEqual([s.footer.paragraphs[0].text for s in doc.sections], ['', 'Only here', ''])
        tree = engine.render(self.write('unmatched.md', '::: {.absent}\nText\n:::'))
        self.assertEqual(tree['blocks'][0]['c'][0][1], ['absent'])
        for attr, error in [
                            ('.page-layout header="yes"', 'invalid_layout_params')]:
            with self.subTest(attr=attr), self.assertRaises(ValueError) as caught:
                engine.render(self.write('bad.md', '::: {' + attr + '}\nText\n:::'))
            self.assertEqual(caught.exception.code, error)

    def test_layout_cannot_return_replacement(self):
        @renderer.layout('.bad', name='bad')
        def bad(ctx):
            return b'wrong'

        entry = self.write('bad.md', '::: {.bad}\nPara\n:::')
        engine = RenderEngine(bad)
        with self.assertRaisesRegex(ValueError, 'return None'):
            render_docx(entry, engine=engine)
        self.assertEqual(engine.trace.layouts[0]['layout::bad']['status'], 'failed')

    def test_same_node_reads_shared_local_params_and_preserves_layout_in_composed_templates(self):
        seen = []

        @renderer.transform('.text', name='text', when='leave')
        def text(ctx):
            seen.append(('text', dict(ctx.meta)))
            with self.assertRaises(TypeError):
                ctx.meta['label'] = 'changed'
            return None

        @renderer.layout('.note', name='note', writes=('header',))
        def note(ctx):
            seen.append(('note', ctx.meta))

        entry = self.write('entry.md', '---\nclasses: [text, note]\nlabel: same\n---\nHello')
        engine = RenderEngine(text, note)
        book = self.write('book.md', '[A](entry.md){.compose}')
        div = self.write('div.md', '::: {.text .note label="same"}\nHello\n:::')
        for item in (entry, book, div):
            render_docx(item, engine=engine)
        self.assertEqual(seen, [('text', {'label': 'same'}), ('note', {'label': 'same'})] * 3)

    def test_standard_and_custom_targets_share_plain_paths(self):
        @renderer.layout('.mark', name='mark', writes=(LayoutTarget.HEADER_STYLE, 'header.style', 'acme.watermark'))
        def mark(ctx):
            pass

        @renderer.layout('.stamp', name='stamp', writes=lambda params: (LayoutTarget.FOOTER, params['area']))
        def stamp(ctx):
            pass

        engine = RenderEngine(mark, stamp)
        source = self.write('one.md', '---\nclasses: [mark]\n---\n::: {.stamp area="acme.logo"}\nX\n:::')
        render_docx(source, engine=engine)
        expected = [['header.style', 'acme.watermark'], ['footer', 'acme.logo']]
        self.assertEqual(str(LayoutTarget.HEADER_STYLE), 'header.style')
        actual = [item['writes'] for item in engine.planned_layouts]
        self.assertEqual(actual, expected)
        for row in engine.trace.layouts:
            self.assertNotIn('writes', next(iter(row.values())))
        self.assertTrue(all(type(path) is str for group in actual for path in group))

        for path in ('acme.watermark', 'acme.watermark.color', 'acme', 'header'):
            with self.subTest(path=path), self.assertRaises(ValueError) as caught:
                engine.render(self.write('bad.md', '---\nclasses: [mark]\n---\n'
                                         f'::: {{.stamp area="{path}"}}\nX\n:::'))
            self.assertEqual(caught.exception.code, 'layout_conflict')
            self.assertNotIn('LayoutTarget.', str(caught.exception))

    def test_invalid_custom_paths_are_rejected(self):
        for path in ('', 'acme..logo', '.logo', 'acme.', 'acme logo'):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'Invalid layout write target'):
                renderer.layout('.invalid', writes=(LayoutTarget.FOOTER, path))

    def test_final_plan_detects_overlaps_but_allows_siblings(self):
        @renderer.layout('.a', name='a', writes=LayoutTarget.HEADER)
        def a(ctx):
            self.fail('AST planning does not invoke Layout')

        @renderer.layout('.b', name='b', writes=lambda p: (p['area'],))
        def b(ctx):
            self.fail('AST planning does not invoke Layout')

        engine = RenderEngine(a, b)
        for area in ('header', 'header.style'):
            source = self.write('one.md', '---\nclasses: [a]\n---\n::: {.b area="' + area + '"}\nX\n:::')
            with self.assertRaisesRegex(ValueError, 'both write') as error:
                engine.render(source)
            self.assertEqual(error.exception.code, 'layout_conflict')
        source = self.write('ok.md', ':::: {.a .section}\n::: {.b area="footer"}\nText\n:::\n::::\n\n'
                            '::: {.b .section area="header"}\nText\n:::')
        engine.render(source)
        self.assertEqual([item['writes'] for item in engine.planned_layouts], [['header'], ['footer'], ['header']])

    def test_implicit_markdown_layout_inside_compose(self):
        seen = []

        @renderer.layout('.probe', name='probe')
        def probe(ctx):
            seen.append(ctx.meta['header-title'])

        entry = self.write('source.md', '---\nheader-title: Override\n---\n::: {.probe}\n# H\n:::')
        engine = RenderEngine(probe)
        render_docx(entry, engine=engine)
        book = self.write('book.md', '[A](source.md){.compose}\n')
        render_docx(book, engine=engine)
        self.assertEqual(seen, ['Override'] * 2)

    def test_layouts_cannot_change_section_topology(self):
        @renderer.layout('.bad', name='bad')
        def bad(ctx):
            ctx.document.add_section()

        engine = RenderEngine(bad)
        with self.assertRaisesRegex(ValueError, 'order of Word sections'):
            render_docx(self.write('doc.md', '---\nclasses: [bad]\n---\nText'), engine=engine)
        self.assertEqual(engine.trace.layouts[0]['layout::bad']['status'], 'failed')

    def test_explicit_style_dependency_and_styleref_cache(self):
        group = StyleSet('demo.heading', (StyleSpec('Demo Header', 'paragraph'),))

        @renderer.transform('.other', name='other', when='leave', styles=(group,))
        def other(ctx):
            return None

        engine = RenderEngine(other)
        entry = self.write('a.md', '---\nclasses: [page-layout]\nheader: {style: Demo Header, heading: 2}\n'
                           '---\n# Chapter\n\n## Topic\n\nBody')
        doc = Document(BytesIO(render_docx(entry, engine=engine)))
        self.assertEqual(engine.active_style_sets, ['demo.heading'])
        story = doc.sections[0].header
        self.assertEqual(story.paragraphs[0].style.name, 'Demo Header')
        self.assertEqual(story._element.xpath('.//w:fldSimple[@w:instr="STYLEREF 2"]//w:t/text()'), ['Topic'])

    def test_layout_exit_ends_special_header_and_footer_stories(self):
        keys = ('first_page_header', 'first_page_footer', 'even_page_header', 'even_page_footer')

        @renderer.layout('.special', name='special')
        def special(ctx):
            ctx.document.settings.odd_and_even_pages_header_footer = True
            ctx.section.different_first_page_header_footer = True
            if ctx.meta.get('text'):
                for key in keys:
                    story = getattr(ctx.section, key)
                    story.is_linked_to_previous = False
                    story.paragraphs[0].text = key

        entry = self.write('a.md', '::: {.section .special text="yes"}\nX\n:::\n\n::: {.section .special}\nY\n:::')
        doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(special))))
        for key in keys:
            self.assertEqual([getattr(s, key).paragraphs[0].text for s in doc.sections], [key, ''])

    def test_native_sections_do_not_repeat_part_start(self):
        @renderer.transform('.multi', name='multi', when='leave')
        def multi(ctx):
            xml = '<w:p><w:pPr><w:sectPr/></w:pPr></w:p>'
            body = ctx.node['c'][1]
            body.extend([{'t': 'RawBlock', 'c': ['openxml', xml]}, *deepcopy(body)])

        self.write('multi.md', '---\nclasses: [multi]\ndocx:\n  page-numbering: {start: 6}\n---\nText')
        for wrapper in ('', 'classes: [page-layout]\npage-numbering: {format: upperRoman}\n'):
            entry = self.write('entry.md', '---\n' + wrapper + '---\n[Multi](multi.md){.compose}')
            doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(multi))))
            self.assertEqual([s._sectPr.xpath('./w:pgNumType/@w:start') for s in doc.sections], [['6'], []])

    def test_layout_preserves_initial_numbering_defaults(self):
        for declaration, expected in [('{}', 'lowerRoman'), ('{format: upperRoman}', 'upperRoman')]:
            entry = self.write('entry.md', '---\ndocx:\n  page-numbering: {format: lowerRoman, start: 8}\n'
                               '---\n::: {.page-layout}\n\n```{.yaml .typeast-params}\n'
                               'page-numbering: ' + declaration + '\n```\n\nContent\n:::')
            doc = Document(BytesIO(render_docx(entry)))
            section = doc.sections[0]
            self.assertEqual(section._sectPr.xpath('./w:pgNumType/@w:fmt'), [expected])
            self.assertEqual(section._sectPr.xpath('./w:pgNumType/@w:start'), ['8'])

    def test_disjoint_header_writers_preserve_native_content_and_style(self):
        @renderer.layout('.native-content', name='native-content', writes=LayoutTarget.HEADER_CONTENT)
        def content(ctx):
            ctx.section.header.is_linked_to_previous = False
            ctx.section.header.paragraphs[0].text = 'Label'

        @renderer.layout('.native-style', name='native-style', writes=LayoutTarget.HEADER_STYLE)
        def style(ctx):
            ctx.section.header.is_linked_to_previous = False
            ctx.section.header.paragraphs[0].style = 'Label Style'

        Document().save(self.root / 'ref.docx')
        engine = RenderEngine(content, style)
        for name, params in [('native-content', 'style: Label Style'), ('native-style', 'text: Label')]:
            source = self.write('doc.md', f'---\nclasses: [{name}]\ndocx:\n  reference-doc: ref.docx\n'
                                '  styles:\n    Label Style: {type: paragraph}\n---\n'
                                '::: {.page-layout}\n\n```{.yaml .typeast-params}\n'
                                f'header: {{{params}}}\n```\n\nBody\n:::')
            doc = Document(BytesIO(render_docx(source, engine=engine)))
            p = doc.sections[0].header.paragraphs[0]
            self.assertEqual((p.text, p.style.name), ('Label', 'Label Style'))

    def test_missing_dynamic_target_is_a_parameter_diagnostic(self):
        @renderer.layout('.custom', name='custom', writes=lambda params: (params['target'],))
        def custom(ctx):
            pass

        with self.assertRaisesRegex(ValueError, 'target') as caught:
            RenderEngine(custom).render(self.write('bad.md', '---\nclasses: [custom]\n---\nBody'))
        self.assertEqual(caught.exception.code, 'invalid_layout_params')

    def test_exports_are_a_frozen_snapshot_for_each_physical_section(self):
        seen = []
        shared = {'items': [{'value': 'before'}]}

        @renderer.transform('.multi', name='multi', when='leave')
        def multi(ctx):
            ctx.defer(lambda: shared['items'][0].update(value='after'))
            xml = '<w:p><w:pPr><w:sectPr/></w:pPr></w:p>'
            ctx.section.export(shared)
            body = ctx.node['c'][1]
            body.extend([{'t': 'RawBlock', 'c': ['openxml', xml]}, *deepcopy(body)])

        @renderer.layout('.probe', name='probe')
        def probe(ctx):
            with self.assertRaises(TypeError):
                ctx.exports['items'][0]['value'] = 'bad'
            with self.assertRaises(AttributeError):
                ctx.exports['items'].append('bad')
            with self.assertRaises(TypeError):
                ctx.exports['key'] = 'bad'
            with self.assertRaises(AttributeError):
                ctx.exports = {}
            seen.append((ctx.is_first, ctx.exports['items'][0]['value'], ctx.meta.inject('items', default=0)))

        engine = RenderEngine(multi, probe)
        source = self.write('root.md', '---\nclasses: [multi, probe]\nprovide: {items: 7}\n---\nHi')
        render_docx(source, engine=engine)
        self.assertEqual(seen, [(True, 'before', 7), (False, 'before', 7)])
        self.assertEqual(shared['items'][0]['value'], 'after')
        self.assertEqual(engine.trace.rules[0]['exports'], {'items': [{'value': 'before'}]})

    def test_group_reads_the_current_section_even_inside_a_dynamic_header(self):
        @renderer.layout('.group', name='group')
        def group(ctx):
            self.assertEqual(ctx.meta.inject('note', default=None), 'shared')
            self.assertEqual(ctx.exports['note'], 'local')

        @renderer.transform('.source', name='source', when='leave')
        def source(ctx):
            ctx.section.export({'note': 'local'})
            return None

        engine = RenderEngine(group, source)
        entry = self.write('a.md', '---\nclasses: [source, group]\nprovide: {note: shared}\n---\nText')
        for path in (entry, self.write('b.md', '---\nclasses: [group]\nprovide: {note: shared}\n---\n'
                                      '::: {.source .page-layout}\nText\n:::')):
            render_docx(path, engine=engine)

    def test_invalid_transform_results_have_a_named_diagnostic(self):
        recursive = {}
        recursive['loop'] = recursive
        for result in ([None], ([],), ([], {}, {}), (None, {}), ([], []), ([], None),
                       ([], {2: 'key'}), ([], {'x': [object()]}), ([], {'x': float('nan')}),
                       ([], {'x': float('inf')}), ([], recursive)):
            @renderer.transform('.broken', name='broken', when='leave')
            def broken(ctx):
                return result
            engine = RenderEngine(broken)
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, 'broken') as caught:
                engine.render(self.write('bad.md', '---\nclasses: [broken]\n---\nText'))
            self.assertEqual(caught.exception.code, 'invalid_transform_result')
            record = engine.trace.rules[0]
            self.assertEqual(record['status'], 'failed')
            self.assertNotIn('exports', record)

    def test_descendant_exports_are_shared_and_recomputed_on_each_render(self):
        seen = []

        @renderer.transform('.inner', name='inner', when='leave')
        def inner(ctx):
            ctx.section.export({'note': 'nested'})
            return None

        @renderer.transform('.outer', name='outer', when='leave')
        def outer(ctx):
            ctx.section.mark(page_break='all')
            n = ctx.state.get('n', 0)
            ctx.state['n'] = n + 1
            ctx.section.export({'label': f'value-{n}'})
            return None

        @renderer.transform('.plain', name='plain', when='leave')
        def plain(ctx):
            return None

        @renderer.layout('.labels', name='labels')
        def labels(ctx):
            seen.append(dict(ctx.exports))

        engine = RenderEngine(inner, outer, plain, labels)
        self.write('part.md', '---\nclasses: [outer]\n---\n::: {.inner}\nBody\n:::')
        self.write('plain.md', '---\nclasses: [plain]\n---\nEnd')
        book = self.write('book.md', '---\nclasses: [labels]\n---\n'
                          '[A](part.md){.compose}\n\n[B](part.md){.compose}\n\n[C](plain.md){.compose}')
        tree = engine.parse(book)
        self.assertNotIn('nested', str(tree['blocks']))
        self.assertNotIn('value-0', str(tree['blocks']))
        for _ in range(2):
            seen.clear()
            render_docx(book, engine=engine)
            self.assertEqual(seen, [{'label': 'value-0', 'note': 'nested'}, {'label': 'value-1', 'note': 'nested'}, {}])
            child = next(r for r in engine.trace.rules if r['name'] == 'inner')
            self.assertEqual(child['exports'], {'note': 'nested'})

    def test_structured_markdown_metadata_stays_available_to_pandoc(self):
        engine = RenderEngine()
        for title in ('[One, Two]', '{main: Book}', 'null'):
            with self.subTest(title=title):
                path = self.write('standalone.md', f'---\ntitle: {title}\n---\n# Fallback')
                tree = engine.render(path)
                self.assertIn('title', tree['meta'])
                self.assertEqual(engine.state['typeast.title'], 'Fallback')

    def test_group_reads_same_exports_when_chapters_create_sections(self):
        calls = []

        @renderer.layout('.outer', name='outer')
        def outer(ctx):
            self.assertEqual(ctx.exports['header-title'], 'AB'[ctx.section_index])
            calls.append(ctx.section_index)

        @renderer.layout('.inner', name='inner')
        def inner(ctx):
            self.assertEqual(ctx.exports['header-title'], 'AB'[ctx.section_index])

        source = self.write('book.md', '---\nclasses: [outer]\n---\n'
                            '::: {.inner}\n[A](a.md){.compose}\n\n[B](b.md){.compose}\n:::')
        self.write('a.md', '---\nclasses: [chapter]\n---\n# 0')
        self.write('b.md', '---\nclasses: [chapter]\n---\n# 1')
        render_docx(source, engine=RenderEngine(outer, inner, chapter, chapter_section))
        self.assertEqual(calls, [0, 1])
