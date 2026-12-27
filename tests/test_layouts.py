"""End-to-end layout bindings with synthetic Markdown and native Word sections."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document
from typeast import (LayoutContext, LayoutTarget, RenderEngine, StyleSet, StyleSpec,
                     expanded_markdown, layout, render_docx, renderer)
from typeast.engine.execution import ExecutionTrace
from typeast.workspace import configure_pandoc, inspect_pipeline, publish


@renderer('chapter', section=True)
def chapter(ctx):
    ctx.section.export('header-title', ctx.path.stem.upper())
    return ctx.blocks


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

        @layout('label', styles=(styles,))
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
:::: {layout="label" name="parent"}

::: {layout="label" name="child"}
[A](a.md){.compose}

[B](b.md){.compose}
:::

::: {layout="label" name="child"}
[C](c.md){.compose}
:::

::::
''')
        for name in 'abc':
            self.write(name + '.md', '---\nrenderer: chapter\n---\n# ' + name.upper())
        engine = RenderEngine(label, chapter)
        engine.expand(source)
        self.assertEqual(calls, [])
        self.assertEqual(engine.active_style_sets, [])
        engine._parse_document(source, run_pre_render=False)
        self.assertEqual(engine.active_style_sets, ['demo.layout'])
        data = render_docx(source, engine=engine)
        self.assertEqual(calls, [
            (0, 'parent', True, 'A'), (0, 'child', True, 'A'),
            (1, 'parent', False, 'B'), (1, 'child', False, 'B'),
            (2, 'parent', False, 'C'), (2, 'child', True, 'C')])
        self.assertEqual([s.header.paragraphs[0].text for s in Document(BytesIO(data)).sections], list('ABC'))
        records = [r['label'] for r in engine.trace.layouts]
        self.assertEqual([r['sections'] for r in records], [[0, 1, 2], [0, 1], [2]])
        for record in records:
            self.assertEqual(set(record), {'source', 'sections', 'elapsed_seconds', 'report'})
            self.assertEqual(record['source'], 'book.md')
            self.assertEqual(record['report'], {str(i): {'title': 'ABC'[i]} for i in record['sections']})

    def test_layout_trace_orders_bindings_and_keeps_only_exceptions(self):
        trace = ExecutionTrace(None)
        with patch('typeast.engine.execution.perf_counter', side_effect=[1, 1.125, 2, 2.25, 3, 3.5]):
            for scope, index, logical in [(3, 0, 0), (1, 1, 0), (3, 2, None)]:
                with trace.layout('label', scope_index=scope, source='entry.md',
                                  section_index=index, section_id=logical) as run:
                    self.assertEqual(run.report, {})
                    if index == 0:
                        run.report['ok'] = False
        self.assertEqual(trace.layouts, [
            {'label': {'source': 'entry.md', 'sections': [1], 'section_ids': {'1': 0},
                       'elapsed_seconds': 0.25, 'report': {}}},
            {'label': {'source': 'entry.md', 'sections': [0, 2], 'section_ids': {'2': None},
                       'elapsed_seconds': 0.625, 'report': {'0': {'ok': False}}}}])

    def test_failure_records_the_attempted_section_and_partial_reports(self):
        @layout('guard')
        def guard(ctx):
            ctx.report['checked'] = ctx.section_index
            if not ctx.is_first:
                raise ValueError('second section')

        entry = self.write('book.md', '---\nlayout: guard\n---\n'
                           '[A](a.md){.compose}\n\n[B](b.md){.compose}\n\n[C](c.md){.compose}')
        for name in 'abc':
            self.write(name + '.md', '---\nrenderer: chapter\n---\nText')
        engine = RenderEngine(chapter, guard)
        with self.assertRaisesRegex(ValueError, 'second section'):
            render_docx(entry, engine=engine)
        row, = engine.trace.layouts
        record = row['guard']
        self.assertEqual(record['sections'], [0, 1])
        self.assertEqual(record['report'], {'0': {'checked': 0}, '1': {'checked': 1}})
        self.assertEqual(record['status'], 'failed')
        self.assertEqual(record['failed_section'], 1)
        self.assertIn('second section', record['error'])
        render_docx(self.root / 'a.md', engine=engine)
        self.assertEqual(engine.trace.layouts, [])

    def test_published_report_uses_relative_source_and_preserves_inspection(self):
        config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "out"\n')
        entry = self.write('book.md', '[ABC](parts/contents.md){.compose}')
        (self.root / 'parts').mkdir()
        self.write('parts/contents.md', '---\nlayout: page-layout\n'
                   'page-numbering: {format: upperRoman}\n---\n[A](a.md){.compose}\n\n[B](b.md){.compose}')
        for name in 'ab':
            self.write('parts/' + name + '.md', 'Chapter ' + name)
        binding, = inspect_pipeline(entry, config=config)['layouts']
        self.assertEqual(binding['scope_index'], 0)
        self.assertIn('page-numbering', binding['writes'])
        out = publish(entry, config=config, skip_hooks={'git-review'})
        row, = json.loads(out.with_suffix('.build.json').read_bytes())['layouts']
        record = row['page-layout']
        self.assertGreaterEqual(record.pop('elapsed_seconds'), 0)
        self.assertEqual(record, {'source': 'parts/contents.md', 'sections': [0, 1], 'report': {}})

    def test_providers_profiles_and_relocated_export(self):
        seen = []

        @layout('demo')
        def demo(ctx):
            seen.append((ctx.meta, ctx.meta.inject('outer', default=None), ctx.meta.inject('inner', default=None)))

        @renderer('leaf')
        def leaf(ctx):
            self.assertEqual(ctx.meta.inject('inner', default=None), 2)
            return ctx.blocks

        self.write('leaf.md', '---\nrenderer: leaf\n---\nBody')
        self.write('mid.md', '''---
provide: {outer: one, inner: 1}
---
::: {layout="demo" simple="text"}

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
        (self.root / 'out').mkdir()
        copy = self.root / 'out/exported.md'
        copy.write_bytes(expanded_markdown(book, copy.parent, engine=engine))
        outer = self.write('again.md', '[Export](out/exported.md){.compose}')
        render_docx(book, engine=engine)
        for source in (copy, outer):
            render_docx(source, engine=RenderEngine(demo, leaf))
        self.assertEqual(seen, [({'simple': 'text', 'options': [1, 2]}, 'one', 2)] * 3)

    def test_discovery_plain_content_exit_and_validation(self):
        script = self.write('demo.py', '''from typeast import layout
@layout("test")
def label(ctx):
    ctx.section.footer.is_linked_to_previous = False
    ctx.section.footer.paragraphs[0].text = ctx.meta["text"]
''')
        engine = RenderEngine()
        engine.load_extensions(script)
        book = self.write('book.md', 'Before\n\n::: {layout="test" text="Only here"}\nInside\n:::\n\nAfter')
        doc = Document(BytesIO(render_docx(book, engine=engine)))
        self.assertEqual([s.footer.paragraphs[0].text for s in doc.sections], ['', 'Only here', ''])
        for attr, error in [('layout="absent"', 'unknown_layout'),
                            ('layout="page-layout" header="yes"', 'invalid_layout_params')]:
            with self.subTest(attr=attr), self.assertRaises(ValueError) as caught:
                engine.render(self.write('bad.md', '::: {' + attr + '}\nText\n:::'))
            self.assertEqual(caught.exception.code, error)

    def test_layout_cannot_return_replacement(self):
        @layout('bad')
        def bad(ctx):
            return b'wrong'

        entry = self.write('bad.md', '::: {layout="bad"}\nPara\n:::')
        engine = RenderEngine(bad)
        with self.assertRaisesRegex(ValueError, 'return None'):
            render_docx(entry, engine=engine)
        self.assertEqual(engine.trace.layouts[0]['bad']['status'], 'failed')

    def test_same_node_reads_shared_local_params_and_preserves_layout_on_export(self):
        seen = []

        @renderer('text')
        def text(ctx):
            seen.append(('text', dict(ctx.meta)))
            with self.assertRaises(TypeError):
                ctx.meta['label'] = 'changed'
            return ctx.blocks

        @layout('note', writes=('header',))
        def note(ctx):
            seen.append(('note', ctx.meta))

        entry = self.write('entry.md', '---\nrenderer: text\nlayout: note\nlabel: same\n---\nHello')
        engine = RenderEngine(text, note)
        copy = self.write('copy.md', expanded_markdown(entry, self.root, engine=engine).decode())
        book = self.write('book.md', '[A](entry.md){.compose}')
        div = self.write('div.md', '::: {renderer="text" layout="note" label="same"}\nHello\n:::')
        for item in (entry, copy, book, div):
            render_docx(item, engine=engine)
        self.assertEqual(seen, [('text', {'label': 'same'}), ('note', {'label': 'same'})] * 4)

    def test_standard_and_custom_targets_share_plain_paths(self):
        @layout('mark', writes=(LayoutTarget.HEADER_STYLE, 'header.style', 'acme.watermark'))
        def mark(ctx):
            pass

        @layout('stamp', writes=lambda params: (LayoutTarget.FOOTER, params['area']))
        def stamp(ctx):
            pass

        engine = RenderEngine(mark, stamp)
        source = self.write('one.md', '---\nlayout: mark\n---\n::: {layout="stamp" area="acme.logo"}\nX\n:::')
        render_docx(source, engine=engine)
        expected = [['header.style', 'acme.watermark'], ['footer', 'acme.logo']]
        self.assertEqual(str(LayoutTarget.HEADER_STYLE), 'header.style')
        actual = [item['writes'] for item in engine.layout_bindings]
        self.assertEqual(actual, expected)
        for row in engine.trace.layouts:
            self.assertNotIn('writes', next(iter(row.values())))
        self.assertTrue(all(type(path) is str for group in actual for path in group))

        for path in ('acme.watermark', 'acme.watermark.color', 'acme', 'header'):
            with self.subTest(path=path), self.assertRaises(ValueError) as caught:
                engine.expand(self.write('bad.md', '---\nlayout: mark\n---\n'
                                         f'::: {{layout="stamp" area="{path}"}}\nX\n:::'))
            self.assertEqual(caught.exception.code, 'layout_conflict')
            self.assertNotIn('LayoutTarget.', str(caught.exception))

    def test_invalid_custom_paths_are_rejected(self):
        for path in ('', 'acme..logo', '.logo', 'acme.', 'acme logo'):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'Invalid layout write target'):
                layout('invalid', writes=(LayoutTarget.FOOTER, path))

    def test_check_detects_overlaps_but_allows_siblings(self):
        @layout('a', writes=LayoutTarget.HEADER)
        def a(ctx):
            self.fail('check does not invoke Layout')

        @layout('b', writes=lambda p: (p['area'],))
        def b(ctx):
            self.fail('check does not invoke Layout')

        engine = RenderEngine(a, b)
        for area in ('header', 'header.style'):
            source = self.write('one.md', '---\nlayout: a\n---\n::: {layout="b" area="' + area + '"}\nX\n:::')
            with self.assertRaisesRegex(ValueError, 'both write') as error:
                engine.expand(source)
            self.assertEqual(error.exception.code, 'layout_conflict')
        source = self.write('ok.md', ':::: {layout="a"}\n::: {layout="b" area="footer"}\nText\n:::\n::::\n\n'
                            '::: {layout="b" area="header"}\nText\n:::')
        engine._parse_document(source, run_pre_render=False)
        self.assertEqual([item['writes'] for item in engine.layout_bindings], [['header'], ['footer'], ['header']])

    def test_implicit_markdown_layout_inside_compose_and_export(self):
        seen = []

        @layout('probe')
        def probe(ctx):
            seen.append(ctx.exports['header-title'])

        entry = self.write('source.md', '---\nheader-title: Override\n---\n::: {layout="probe"}\n# H\n:::')
        engine = RenderEngine(probe)
        self.write('copy.md', expanded_markdown(entry, self.root, engine=engine).decode())
        render_docx(entry, engine=engine)
        for child in ('source.md', 'copy.md'):
            book = self.write('book.md', f'[A]({child}){{.compose}}\n')
            render_docx(book, engine=engine)
        self.assertEqual(seen, ['Override'] * 3)

    def test_layouts_cannot_change_section_topology(self):
        @layout('bad')
        def bad(ctx):
            ctx.document.add_section()

        engine = RenderEngine(bad)
        with self.assertRaisesRegex(ValueError, 'order of Word sections'):
            render_docx(self.write('doc.md', '---\nlayout: bad\n---\nText'), engine=engine)
        self.assertEqual(engine.trace.layouts[0]['bad']['status'], 'failed')

    def test_explicit_style_dependency_and_styleref_cache(self):
        group = StyleSet('demo.heading', (StyleSpec('Demo Header', 'paragraph'),))

        @renderer('other', styles=(group,))
        def other(ctx):
            return ctx.blocks

        engine = RenderEngine(other)
        entry = self.write('a.md', '---\nlayout: page-layout\nheader: {style: Demo Header, heading: 2}\n'
                           '---\n# Chapter\n\n## Topic\n\nBody')
        doc = Document(BytesIO(render_docx(entry, engine=engine)))
        self.assertEqual(engine.active_style_sets, ['demo.heading'])
        story = doc.sections[0].header
        self.assertEqual(story.paragraphs[0].style.name, 'Demo Header')
        self.assertEqual(story._element.xpath('.//w:fldSimple[@w:instr="STYLEREF 2"]//w:t/text()'), ['Topic'])

    def test_layout_exit_ends_special_header_and_footer_stories(self):
        keys = ('first_page_header', 'first_page_footer', 'even_page_header', 'even_page_footer')

        @layout('special')
        def special(ctx):
            ctx.document.settings.odd_and_even_pages_header_footer = True
            ctx.section.different_first_page_header_footer = True
            if ctx.meta.get('text'):
                for key in keys:
                    story = getattr(ctx.section, key)
                    story.is_linked_to_previous = False
                    story.paragraphs[0].text = key

        entry = self.write('a.md', '::: {layout="special" text="yes"}\nX\n:::\n\n::: {layout="special"}\nY\n:::')
        doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(special))))
        for key in keys:
            self.assertEqual([getattr(s, key).paragraphs[0].text for s in doc.sections], [key, ''])

    def test_native_sections_do_not_repeat_part_start(self):
        @renderer('multi')
        def multi(ctx):
            xml = '<w:p><w:pPr><w:sectPr/></w:pPr></w:p>'
            return [*ctx.blocks, {'t': 'RawBlock', 'c': ['openxml', xml]}, *ctx.blocks]

        self.write('multi.md', '---\nrenderer: multi\ndocx:\n  page-numbering: {start: 6}\n---\nText')
        for wrapper in ('', 'layout: page-layout\npage-numbering: {format: upperRoman}\n'):
            entry = self.write('entry.md', '---\n' + wrapper + '---\n[Multi](multi.md){.compose}')
            doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(multi))))
            self.assertEqual([s._sectPr.xpath('./w:pgNumType/@w:start') for s in doc.sections], [['6'], []])

    def test_layout_preserves_initial_numbering_defaults(self):
        for declaration, expected in [('{}', 'lowerRoman'), ('{format: upperRoman}', 'upperRoman')]:
            entry = self.write('entry.md', '---\ndocx:\n  page-numbering: {format: lowerRoman, start: 8}\n'
                               '---\n::: {layout="page-layout"}\n\n```{.yaml .typeast-params}\n'
                               'page-numbering: ' + declaration + '\n```\n\nContent\n:::')
            doc = Document(BytesIO(render_docx(entry)))
            section = doc.sections[0]
            self.assertEqual(section._sectPr.xpath('./w:pgNumType/@w:fmt'), [expected])
            self.assertEqual(section._sectPr.xpath('./w:pgNumType/@w:start'), ['8'])

    def test_disjoint_header_writers_preserve_native_content_and_style(self):
        @layout('native-content', writes=LayoutTarget.HEADER_CONTENT)
        def content(ctx):
            ctx.section.header.is_linked_to_previous = False
            ctx.section.header.paragraphs[0].text = 'Label'

        @layout('native-style', writes=LayoutTarget.HEADER_STYLE)
        def style(ctx):
            ctx.section.header.is_linked_to_previous = False
            ctx.section.header.paragraphs[0].style = 'Label Style'

        Document().save(self.root / 'ref.docx')
        engine = RenderEngine(content, style)
        for name, params in [('native-content', 'style: Label Style'), ('native-style', 'text: Label')]:
            source = self.write('doc.md', f'---\nlayout: {name}\ndocx:\n  reference-doc: ref.docx\n'
                                '  styles:\n    Label Style: {type: paragraph}\n---\n'
                                '::: {layout="page-layout"}\n\n```{.yaml .typeast-params}\n'
                                f'header: {{{params}}}\n```\n\nBody\n:::')
            doc = Document(BytesIO(render_docx(source, engine=engine)))
            p = doc.sections[0].header.paragraphs[0]
            self.assertEqual((p.text, p.style.name), ('Label', 'Label Style'))

    def test_missing_dynamic_target_is_a_parameter_diagnostic(self):
        @layout('custom', writes=lambda params: (params['target'],))
        def custom(ctx):
            pass

        with self.assertRaisesRegex(ValueError, 'target') as caught:
            RenderEngine(custom).render(self.write('bad.md', '---\nlayout: custom\n---\nBody'))
        self.assertEqual(caught.exception.code, 'invalid_layout_params')

    def test_exports_are_a_frozen_snapshot_for_each_physical_section(self):
        seen = []
        shared = {'items': [{'value': 'before'}]}

        @renderer('multi')
        def multi(ctx):
            ctx.defer(lambda: shared['items'][0].update(value='after'))
            xml = '<w:p><w:pPr><w:sectPr/></w:pPr></w:p>'
            ctx.section.export(shared)
            return [*ctx.blocks, {'t': 'RawBlock', 'c': ['openxml', xml]}, *ctx.blocks]

        @layout('probe')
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
        source = self.write('root.md', '---\nrenderer: multi\nlayout: probe\nprovide: {items: 7}\n---\nHi')
        render_docx(source, engine=engine)
        self.assertEqual(seen, [(True, 'before', 7), (False, 'before', 7)])
        self.assertEqual(shared['items'][0]['value'], 'after')
        self.assertEqual(engine.trace.renderers[0]['multi']['exports'], {'items': [{'value': 'before'}]})

    def test_group_reads_the_current_section_even_inside_a_dynamic_header(self):
        @layout('group')
        def group(ctx):
            self.assertEqual(ctx.meta.inject('note', default=None), 'shared')
            self.assertEqual(ctx.exports['note'], 'local')

        @renderer('source')
        def source(ctx):
            ctx.section.export({'note': 'local'})
            return ctx.blocks

        engine = RenderEngine(group, source)
        entry = self.write('a.md', '---\nrenderer: source\nlayout: group\nprovide: {note: shared}\n---\nText')
        for path in (entry, self.write('b.md', '---\nlayout: group\nprovide: {note: shared}\n---\n'
                                      '::: {renderer="source" layout="page-layout"}\nText\n:::')):
            render_docx(path, engine=engine)

    def test_invalid_renderer_results_have_a_named_diagnostic(self):
        recursive = {}
        recursive['loop'] = recursive
        for result in (None, [None], ([],), ([], {}, {}), (None, {}), ([], []), ([], None),
                       ([], {2: 'key'}), ([], {'x': [object()]}), ([], {'x': float('nan')}),
                       ([], {'x': float('inf')}), ([], recursive)):
            @renderer('broken')
            def broken(ctx):
                return result
            engine = RenderEngine(broken)
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, 'broken') as caught:
                engine.render(self.write('bad.md', '---\nrenderer: broken\n---\nText'))
            self.assertEqual(caught.exception.code, 'invalid_renderer_result')
            record = engine.trace.renderers[0]['broken']
            self.assertEqual(record['status'], 'failed')
            self.assertEqual(record['exports'], {})

    def test_descendant_exports_are_shared_and_recomputed_on_export(self):
        seen = []

        @renderer('inner')
        def inner(ctx):
            ctx.section.export({'note': 'nested'})
            return ctx.blocks

        @renderer('outer', section=True)
        def outer(ctx):
            n = ctx.state.get('n', 0)
            ctx.state['n'] = n + 1
            ctx.section.export({'label': f'value-{n}'})
            return ctx.blocks

        @renderer('plain')
        def plain(ctx):
            return ctx.blocks

        @layout('labels')
        def labels(ctx):
            seen.append(dict(ctx.exports))

        engine = RenderEngine(inner, outer, plain, labels)
        self.write('part.md', '---\nrenderer: outer\n---\n::: {renderer="inner"}\nBody\n:::')
        self.write('plain.md', '---\nrenderer: plain\n---\nEnd')
        book = self.write('book.md', '---\nlayout: labels\n---\n'
                          '[A](part.md){.compose}\n\n[B](part.md){.compose}\n\n[C](plain.md){.compose}')
        expanded = expanded_markdown(book, self.root, engine=engine).decode()
        self.assertNotIn('nested', expanded)
        self.assertNotIn('value-0', expanded)
        copy_path = self.write('exported.md', expanded)
        for path in (book, copy_path):
            seen.clear()
            render_docx(path, engine=engine)
            self.assertEqual(seen, [{'label': 'value-0', 'note': 'nested'}, {'label': 'value-1', 'note': 'nested'}, {}])
            child = engine.trace.renderers[0]['markdown']['children'][0]['outer']['children'][0]['inner']
            self.assertEqual(child['exports'], {'note': 'nested'})

    def test_structured_markdown_metadata_stays_available_to_pandoc(self):
        engine = RenderEngine()
        for title in ('[One, Two]', '{main: Book}', 'null'):
            with self.subTest(title=title):
                path = self.write('standalone.md', f'---\ntitle: {title}\n---\n# Fallback')
                tree = engine.render(path)
                self.assertIn('title', tree['meta'])
                self.assertEqual(engine.trace.renderers[0]['markdown']['exports'], {'header-title': 'Fallback'})

    def test_group_reads_same_exports_when_chapters_create_sections(self):
        calls = []

        @layout('outer')
        def outer(ctx):
            self.assertEqual(ctx.exports['header-title'], 'AB'[ctx.section_index])
            calls.append(ctx.section_index)

        @layout('inner')
        def inner(ctx):
            self.assertEqual(ctx.exports['header-title'], 'AB'[ctx.section_index])

        source = self.write('book.md', '---\nlayout: outer\n---\n'
                            '::: {layout="inner"}\n[A](a.md){.compose}\n\n[B](b.md){.compose}\n:::')
        self.write('a.md', '---\nrenderer: chapter\n---\n# 0')
        self.write('b.md', '---\nrenderer: chapter\n---\n# 1')
        render_docx(source, engine=RenderEngine(outer, inner, chapter))
        self.assertEqual(calls, [0, 1])
