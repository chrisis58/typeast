"""Native Pandoc anchors, whole-document numbering and ordinary link semantics."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image

from typeast import DiagnosticError, RenderEngine, plain, post_parse, render_docx, renderer
from typeast.engine import nodes
from typeast.workspace import check, init_workspace, inspect_extensions


ENABLED = '---\nbuild: {post-parse: [numbered-references]}\n---\n\n'
HTML_MATH = '<div id="energy">\n\n$$\nE=mc^2\n$$\n\n</div>'
FENCED_MATH = '::: {#energy}\n\n$$\nE=mc^2\n$$\n\n:::'
PIPE = '| Run | Score |\n| --- | --- |\n| A | 8 |\n\n: *Results* {#scores}'
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      'm': 'http://schemas.openxmlformats.org/officeDocument/2006/math'}


def links(tree):
    return [(target[0], plain(label)) for _, label, target in nodes(tree['blocks'], 'Link')]


class NumberedReferencesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, text, name='entry.md'):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_html_and_fenced_equations_are_identical_and_processing_is_opt_in(self):
        engine = RenderEngine()
        blocks = []
        for source in (HTML_MATH, FENCED_MATH):
            path = self.write(ENABLED + 'See [](#energy).\n\n' + source)
            original = path.read_bytes()
            parsed = engine.expand(path)
            self.assertEqual(links(parsed), [('#energy', '')])
            blocks.append(parsed['blocks'][-1])
            tree = engine.render(path)
            self.assertEqual(links(tree), [('#energy', 'Equation 1')])
            self.assertEqual(tree['blocks'][-1], blocks[-1])
            self.assertEqual(path.read_bytes(), original)
        self.assertEqual(blocks[0], blocks[1])
        self.assertEqual(blocks[0]['c'][0], ['energy', [], []])
        self.assertEqual(list(nodes(blocks[0], 'Math')), [[{'t': 'DisplayMath'}, '\nE=mc^2\n']])
        self.assertEqual(links(engine.render(self.write('[](#energy)\n\n' + HTML_MATH))), [('#energy', '')])

    def test_structure_wins_over_spelling_and_preserves_captions_alt_and_link_formatting(self):
        path = self.write(ENABLED + """[](#eq_chart) [](#fig_rows) [](#tbl_rule) [](#icon) [](#no-caption)
[**Custom**](#eq_chart "Title"){.important} [outside](other.md#icon)

![A *plot*](plot.png){#eq_chart width=5cm}

""" + PIPE.replace('#scores', '#fig_rows') + """

<div id="tbl_rule">

$$
x=1
$$

</div>

![](icon.png){#icon}

| Name |
| ---- |
| B    |

: {#no-caption}
""")
        engine = RenderEngine()
        original = engine.expand(path)
        tree = engine.render(path)
        self.assertEqual(links(tree), [('#eq_chart', 'Figure 1'), ('#fig_rows', 'Table 1'),
                                       ('#tbl_rule', 'Equation 1'), ('#icon', 'Figure 2'),
                                       ('#no-caption', 'Table 2'), ('#eq_chart', 'Custom'),
                                       ('other.md#icon', 'outside')])
        self.assertEqual(list(nodes(tree, 'Link'))[-2:], list(nodes(original, 'Link'))[-2:])
        self.assertEqual(list(nodes(tree, 'Figure'))[0][1], list(nodes(original, 'Figure'))[0][1])
        self.assertEqual(list(nodes(tree, 'Table')), list(nodes(original, 'Table')))
        self.assertEqual([image[:2] for image in nodes(tree, 'Image')],
                         [image[:2] for image in nodes(original, 'Image')])
        report = engine.trace.hooks['post-parse'][0]['numbered-references']['report']
        self.assertEqual(report, {'targets': {'figure': 2, 'table': 2, 'equation': 1}, 'links': 6, 'filled': 5})

    def test_equation_must_be_the_only_expression_in_a_content_div(self):
        examples = [('eq_inline', '$x$'), ('two', '$$x$$\n\n$$y$$'), ('explanation', '$$x$$\n\nMore.'),
                    ('suffix', '$$x$$.'), ('eq_named .note', '$$x$$'), ('bound renderer="markdown"', '$$x$$'),
                    ('page layout="page-layout"', '$$x$$'), ('nested', '> $$x$$')]
        text = '\n\n'.join('::: {#' + attr + '}\n\n' + content + '\n\n:::' for attr, content in examples)
        text += r"""

<!-- equation: legacy -->

$$x$$

::: {#cases}

$$
\begin{cases}1 & x>0\\0 & x\leq 0\end{cases}
$$

:::

::: {#system .equation}

$$
\begin{aligned}x &= 1\\ y &= 2\end{aligned}
$$

:::

[](#cases) [](#system) [regular](#eq_inline) [legacy](#legacy)
"""
        engine = RenderEngine()
        tree = engine.render(self.write(ENABLED + text))
        self.assertEqual(links(tree), [('#cases', 'Equation 1'), ('#system', 'Equation 2'),
                                       ('#eq_inline', 'regular'), ('#legacy', 'legacy')])
        self.assertEqual(engine.trace.hooks['post-parse'][0]['numbered-references']['report']['targets'],
                         {'equation': 2})

    def test_composed_instances_share_an_index_and_keep_their_own_links(self):
        self.write('---\nrenderer: part\n---\n\n[](#energy) [](#scores)\n\n' + HTML_MATH + '\n\n' + PIPE,
                   'child.md')
        source = self.write(ENABLED + '[](#scores) [](#energy)\n\n[One](child.md){.compose #one}\n\n'
                            '[Two](child.md){.compose #two}\n')
        indices = []

        @renderer('part')
        def part(ctx):
            entries = ctx.meta.inject('numbered-references', default=())
            indices.append([(row['id'], row['kind'], row['number']) for row in entries])
            with self.assertRaises(TypeError):
                entries[0]['number'] = 10
            return ctx.blocks

        tree = RenderEngine(part).render(source)
        expected = [('energy', 'equation', 1), ('scores', 'table', 1),
                    ('two--energy', 'equation', 2), ('two--scores', 'table', 2)]
        self.assertEqual(indices, [expected, expected])
        self.assertEqual(links(tree), [('#scores', 'Table 1'), ('#energy', 'Equation 1'),
                                       ('#energy', 'Equation 1'), ('#scores', 'Table 1'),
                                       ('#two--energy', 'Equation 2'), ('#two--scores', 'Table 2')])
        self.assertNotIn('provide', tree['meta'])

    def test_table_parts_are_ordinary_anchors_and_image_alt_is_not_a_second_caption(self):
        source = self.write(ENABLED + """![See [](#runs)](plot.png){#setup}

<table id="runs"><tbody id="group">
<tr id="run"><td id="score">8</td></tr>
</tbody></table>

[](#group) [](#run) [](#score)
""")
        engine = RenderEngine()
        original = engine.expand(source)
        tree = engine.render(source)
        self.assertEqual(list(nodes(tree, 'Image'))[0][1], list(nodes(original, 'Image'))[0][1])
        caption = list(nodes(tree, 'Figure'))[0][1]
        self.assertEqual(plain(next(nodes(caption, 'Link'))[1]), 'Table 1')
        self.assertEqual(links(tree)[-3:], [('#group', ''), ('#run', ''), ('#score', '')])
        self.assertEqual(engine.trace.hooks['post-parse'][0]['numbered-references']['report']['filled'], 1)
        source.write_text(source.read_text(encoding='utf-8').replace('id="score"', 'id="setup"'),
                          encoding='utf-8')
        with self.assertRaisesRegex(DiagnosticError, 'Duplicate reference target #setup'):
            engine.render(source)

    def test_other_anchors_and_other_providers_are_untouched(self):
        seen = []

        @post_parse('observe')
        def observe(ctx):
            seen.append(ctx.meta.inject('theme.color', default=None))
            seen.append([dict(item) for item in ctx.meta.inject('numbered-references', default=())])

        source = self.write('---\nbuild: {post-parse: [numbered-references, observe]}\n'
                            'provide: {theme: {color: blue}}\n---\n\n'
                            '# Intro {#fig_chapter}\n\n[Intro](#fig_chapter) [](#fig_chapter) '
                            '[external](https://example.org/#energy) [](#a.b)\n\n' +
                            HTML_MATH.replace('energy', 'a.b'))
        tree = RenderEngine(observe).render(source)
        self.assertEqual(links(tree), [('#fig_chapter', 'Intro'), ('#fig_chapter', ''),
                                       ('https://example.org/#energy', 'external'), ('#a.b', 'Equation 1')])
        self.assertEqual(seen, ['blue', [{'id': 'a.b', 'kind': 'equation', 'number': 1}]])

    def test_docx_native_bookmarks_and_chinese_links_including_html_table_cells(self):
        Image.new('RGB', (20, 15), 'white').save(self.root / 'plot.png')
        source = self.write(ENABLED.replace('build:', 'lang: zh-CN\nbuild:') + """\
[](#plot) [](#scores) [](#%E8%83%BD%E9%87%8F) [](#grid) [](#drawing)

![Overview](plot.png){#plot width=2cm}

<table id="grid">
<caption>Grid</caption>
<tr><th colspan="2">Group</th></tr>
<tr><td>[](#能量)</td><td>[raw](#scores)</td></tr>
</table>

<figure id="drawing">
<img src="plot.png" id="part" alt="A panel">
<figcaption>Diagram</figcaption>
</figure>

""" + PIPE + '\n\n' + HTML_MATH.replace('energy', '能量'))
        engine = RenderEngine()
        with ZipFile(BytesIO(render_docx(source, engine=engine))) as doc:
            xml = ET.fromstring(doc.read('word/document.xml'))
        bookmarks = xml.xpath('//w:bookmarkStart/@w:name', namespaces=NS)
        for anchor in ('plot', 'scores', '能量', 'grid', 'drawing'):
            self.assertEqual(bookmarks.count(anchor), 1)
        self.assertEqual([(link.get('{' + NS['w'] + '}anchor'), ''.join(link.itertext()))
                          for link in xml.xpath('//w:hyperlink', namespaces=NS)],
                         [('plot', '图 1'), ('scores', '表 2'), ('能量', '式 1'), ('grid', '表 1'),
                          ('drawing', '图 2'), ('能量', '式 1'), ('scores', 'raw')])
        self.assertEqual(len(xml.xpath('//m:oMath', namespaces=NS)), 1)
        self.assertEqual(xml.xpath('//w:gridSpan/@w:val', namespaces=NS), ['2'])
        self.assertEqual(engine.trace.hooks['post-parse'][0]['numbered-references']['report']['targets'],
                         {'figure': 2, 'table': 2, 'equation': 1})

    def test_check_reports_ambiguous_targets_and_missing_automatic_references(self):
        workspace = init_workspace('.', output_dir=self.root / 'sample')
        source = workspace / 'manuscript/main.md'
        for body, code in [(HTML_MATH + '\n\n' + PIPE.replace('scores', 'energy'), 'duplicate_reference'),
                           ('# Intro {#energy}\n\n' + HTML_MATH, 'duplicate_reference'),
                           ('[](#energy)', 'unknown_reference')]:
            with self.subTest(body=body):
                source.write_text(ENABLED + body, encoding='utf-8')
                with self.assertRaises(DiagnosticError) as error:
                    check(source)
                diagnostic = error.exception
                self.assertEqual((diagnostic.code, diagnostic.stage, diagnostic.extension),
                                 (code, 'post-parse', 'numbered-references'))
                self.assertIn('#energy', diagnostic.message)
                self.assertEqual(Path(diagnostic.path), source)
                self.assertTrue(diagnostic.hint)
        self.assertFalse((workspace / 'output').exists())

    def test_index_does_not_overwrite_providers_or_leak_across_builds(self):
        source = self.write(ENABLED + '[](#energy)\n\n' + HTML_MATH)
        engine = RenderEngine()
        conflict = {'provide': {'numbered-references': 'reserved by the workspace'}}
        with self.assertRaises(DiagnosticError) as error:
            engine.render(source, overrides=conflict)
        self.assertEqual(error.exception.code, 'reference_conflict')
        self.assertEqual(error.exception.field, 'provide.numbered-references')

        repeated = {'build': {'post-parse': ['numbered-references', 'numbered-references']}}
        self.assertEqual(links(engine.render(source, overrides=repeated)), [('#energy', 'Equation 1')])
        self.assertEqual([step['numbered-references']['report']['filled']
                          for step in engine.trace.hooks['post-parse']], [1, 0])
        self.assertEqual(links(engine.render(self.write(ENABLED + '[](#scores)\n\n' + PIPE))),
                         [('#scores', 'Table 1')])

    def test_named_help_ships_both_formula_spellings_in_each_language(self):
        for lang in ('en', 'zh-CN'):
            item = inspect_extensions('hooks', name='numbered-references', builtins=True, lang=lang)['detail']
            help_text = item['documentation']
            self.assertIn('post-parse', help_text)
            self.assertLess(help_text.index('<div id="energy">'), help_text.index('::: {#energy}'))


if __name__ == '__main__':
    unittest.main()
