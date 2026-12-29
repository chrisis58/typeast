"""The HTML preview syntax must reach DOCX as a native, sized image."""
from pathlib import Path
import unittest

from typeast.workspace import configure_pandoc
from typeast import nodes, toolkit
from typeast.builtins import parse_markdown


ROOT = Path(__file__).resolve().parents[1]


class HtmlImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def test_inline_image_dimensions_and_literal_markup(self):
        source = '''<img src="fig.png" alt="A &amp; B" title="A &gt; B"
                  width="400" height="180" style="zoom:33%;" data-docx-width="14cm" />

<table><tr><td><img src="cell.png" width="120" data-docx-width="3cm"></td></tr></table>

`<img src="example.png" data-docx-width="invalid">`
'''
        tree = parse_markdown(source, ROOT)
        image, cell_image = list(nodes(tree, 'Image'))
        self.assertEqual(dict(image[0][2]), {'width': '14cm', 'height': '180'})
        self.assertEqual(toolkit.plain(image[1]), 'A & B')
        self.assertEqual(image[2], ['fig.png', 'A > B'])
        self.assertEqual(dict(cell_image[0][2])['width'], '3cm')
        self.assertEqual(len(list(nodes(tree, 'Code'))), 1)
        fractional = parse_markdown('<img src="fig.png" data-docx-width=".5cm">', ROOT)
        fractional_image, = list(nodes(fractional, 'Image'))
        self.assertEqual(dict(fractional_image[0][2]), {'width': '0.5cm'})
        with self.assertRaisesRegex(ValueError, 'Invalid data-docx-height'):
            parse_markdown('<img src="fig.png" data-docx-height="33%">', ROOT)
