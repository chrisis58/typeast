"""HTML table geometry enters the same rendering path as Markdown tables."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine
from typeast.builtins import parse_markdown
from typeast.engine import nodes
from typeast.workspace import configure_pandoc

ROOT = Path(__file__).resolve().parents[1]
HTML = """<table>
<colgroup><col style="width: 40%"><col style="width: 30%"><col style="width: 30%"></colgroup>
<thead>
<tr><th rowspan="2">Method</th><th colspan="2">Scores</th></tr>
<tr><th>A</th><th>B</th></tr>
</thead>
<tbody>
<tr><td>**Model**[@ref080]</td><td>$x_i$</td><td>89.55</td></tr>
<tr><td colspan="2"><em>Combined</em><br>value</td><td>[target](#tbl_html)</td></tr>
</tbody>
</table>"""


class HtmlTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def test_html_geometry_and_markdown_inline_nodes_are_preserved(self):
        tree = parse_markdown(HTML, ROOT)
        table, = list(nodes(tree, 'Table'))
        self.assertEqual([c[1]['c'] for c in table[2]], [.4, .3, .3])
        self.assertEqual(table[3][1][0][1][0][2:4], [2, 1])
        self.assertEqual(table[3][1][0][1][1][2:4], [1, 2])
        self.assertEqual(table[4][0][3][1][1][0][2:4], [1, 2])
        self.assertEqual(list(nodes(tree, 'Cite'))[0][0][0]['citationId'], 'ref080')
        self.assertEqual(list(nodes(tree, 'Math')), [[{'t': 'InlineMath'}, 'x_i']])
        self.assertEqual(len(list(nodes(tree, 'Strong'))), 1)
        self.assertEqual(len(list(nodes(tree, 'Emph'))), 1)
        self.assertEqual(list(nodes(tree, 'Link'))[0][2][0], '#tbl_html')

    def test_code_and_non_table_html_are_not_converted(self):
        source = '```html\n' + HTML + '\n```\n\n<!-- keep -->\n\n<span>text</span>\n'
        tree = parse_markdown(source, ROOT)
        self.assertFalse(list(nodes(tree, 'Table')))
        self.assertEqual(list(nodes(tree, 'CodeBlock'))[0][1], HTML)
        self.assertIn(['html', '<!-- keep -->'], list(nodes(tree, 'RawBlock')))

    def test_footnotes_and_inline_code_are_not_reinterpreted(self):
        html = '<table><tr><td>`<table>` &amp; note[^n]</td></tr></table>\n\n[^n]: $y$ [@ref081]\n'
        tree = parse_markdown(html, ROOT)
        self.assertEqual(list(nodes(tree, 'Code'))[0][1], '<table>')
        self.assertEqual(len(list(nodes(tree, 'Note'))), 1)
        self.assertEqual(list(nodes(tree, 'Math'))[0][1], 'y')
        self.assertEqual(list(nodes(tree, 'Cite'))[0][0][0]['citationId'], 'ref081')

    def test_unclosed_html_table_reports_an_error(self):
        with self.assertRaisesRegex(ValueError, 'matching <table>'):
            parse_markdown('<table><tr><td>lost</td></tr>', ROOT)

    def test_parse_keeps_links_and_table_geometry(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            chapter = root / 'chapter'; chapter.mkdir()
            child = chapter / 'text.md'
            source = HTML.replace('89.55', '[asset](asset.txt) <img src="image.png" data-docx-width="4cm">')
            child.write_text(source, encoding='utf-8')
            fragment = parse_markdown(source, chapter)
            self.assertEqual(RenderEngine().parse(child)['blocks'], fragment['blocks'])
            entry = root / 'layout.md'
            entry.write_text('[Part](chapter/text.md){.compose}\n', encoding='utf-8')
            tree = RenderEngine().parse(entry)
            table, = list(nodes(tree, 'Table'))
            self.assertEqual([c[1]['c'] for c in table[2]], [.4, .3, .3])
            links = [v[2][0] for v in nodes(tree, 'Link')]
            self.assertIn('chapter/asset.txt', links)
            image, = nodes(tree, 'Image')
            self.assertEqual(image[2][0], 'chapter/image.png')
            self.assertEqual(dict(image[0][2]), {'width': '4cm'})
            # Only the paths change when inserting the same blocks into the parent.
            for kind in ('Link', 'Image'):
                for _, _, target in nodes(fragment['blocks'], kind):
                    if not target[0].startswith('#'):
                        target[0] = 'chapter/' + target[0]
            child_div, = tree['blocks']
            self.assertEqual(child_div['c'][1], fragment['blocks'])
            self.assertEqual(len(list(nodes(tree, 'Cite'))), 1)
            self.assertTrue(list(nodes(tree, 'Math')))


if __name__ == '__main__':
    unittest.main()
