"""Run the Markdown examples shipped with both languages of the built-in help."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, Template, nodes, read_source, toolkit
from typeast.builtins import parse_markdown
from typeast.workspace import inspect_extensions


def help_page(group, lang):
    name = 'composable-markdown' if group == 'parsers' else 'running-title'
    return inspect_extensions(group, name=name, builtins=True, lang=lang)['detail']['documentation']


def fences(page, language):
    return re.findall(rf'^```{language}\n(.*?)^```$', page, flags=re.MULTILINE | re.DOTALL)


class MarkdownReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {lang: help_page('parsers', lang) for lang in ('en', 'zh-CN')}

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / 'main.md'
        self.engine = RenderEngine()

    def parse(self, markdown):
        self.source.write_text(markdown, encoding='utf-8')
        return self.engine.parse(self.source)

    def test_json_blocks_match_the_heading_and_both_equation_spellings(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                expected = {item['t']: item for item in map(json.loads, fences(page, 'json'))}
                self.assertEqual(set(expected), {'Header', 'Div'})
                samples = fences(page, 'markdown')
                heading, = [s for s in samples if '{#intro ' in s]
                self.assertEqual(self.parse(heading)['blocks'], [expected['Header']])
                html, = [s for s in samples if s.startswith('<div id="energy">')]
                fenced, = [s for s in samples if s.startswith('::: {#energy}')]
                self.assertLess(page.index(html), page.index(fenced))
                for example in (html, fenced):
                    self.assertEqual(self.parse(example)['blocks'], [expected['Div']])

    def test_attributes_captions_table_alignment_and_image_dimensions(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                samples = fences(page, 'markdown')
                figure, = [s for s in samples if s.startswith('![')]
                table, = [s for s in samples if s.startswith('|')]
                html, = [s for s in samples if s.startswith('<img ')]
                blocks = self.parse('\n\n'.join((figure, table, html)))['blocks']
                self.assertEqual([b['t'] for b in blocks], ['Figure', 'Table', 'Para'])
                attrs, caption, content = blocks[0]['c']
                self.assertEqual(attrs, ['setup', [], []])
                image, = nodes(content, 'Image')
                self.assertEqual(image[0], ['', [], [['width', '10cm']]])
                self.assertEqual(image[2][0], 'assets/setup.png')
                self.assertEqual(toolkit.plain(image[1]), toolkit.plain(caption))
                self.assertIn(f'Caption → Plain "{toolkit.plain(caption)}"', page)
                self.assertIn(f'alt "{toolkit.plain(image[1])}"', page)
                attrs, caption, columns, *_ = blocks[1]['c']
                self.assertEqual(attrs[0], 'runs')
                self.assertIn(f'Caption → Plain "{toolkit.plain(caption)}"', page)
                self.assertEqual([column[0]['t'] for column in columns], ['AlignDefault', 'AlignRight'])
                profile, = nodes(blocks[2], 'Image')
                self.assertEqual(profile[0], ['profile', [], [['width', '6cm']]])

    def test_repeat_example_separates_parser_anchors_from_hook_labels(self):
        child = self.source.parent / 'parts/method.md'
        child.parent.mkdir()
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                samples = fences(page, 'markdown')
                entry, = [s for s in samples if '.compose #main' in s]
                method, = [s for s in samples if '[](#energy)' in s]
                fragment = parse_markdown(entry, self.source.parent)
                self.assertEqual([attr[1] for attr, _, _ in nodes(fragment['blocks'], 'Link')],
                                 [['compose'], ['compose']])
                child.write_text(method, encoding='utf-8')
                blocks = self.parse(entry)['blocks']
                self.assertEqual([b['t'] for b in blocks], ['Div', 'Div'])
                for block, name, target in zip(blocks, ['main', 'appendix'], ['energy', 'appendix--energy']):
                    attrs, body = block['c']
                    self.assertEqual(attrs, [name, [], []])
                    paragraph, equation = body
                    self.assertEqual(block.source_path, child.resolve())
                    self.assertNotIn('method.md', json.dumps(block))
                    link, = nodes(paragraph, 'Link')
                    self.assertEqual(link[1:], [[], ['#' + target, '']])
                    self.assertEqual(equation['c'][0][0], target)
                links = nodes(self.engine.render(self.source)['blocks'], 'Link')
                labels = [toolkit.plain(label) for _, label, _ in links]
                self.assertEqual(labels, ['式 1', '式 2'] if lang == 'zh-CN' else ['Equation 1', 'Equation 2'])
                for label in labels:
                    self.assertIn(label, page)

    def test_opening_separators_in_both_help_pages_reach_the_markdown_parser(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                sample, = [s for s in fences(page, 'markdown') if '12:30' in s]
                blocks = self.parse(sample)['blocks']
                template = Template.load(self.source)
                self.assertEqual((template.params, template.body), ({}, sample))
                self.assertEqual([b['t'] for b in blocks], ['HorizontalRule', 'Para', 'HorizontalRule'])
                self.assertEqual(toolkit.plain(blocks[1]), sample.splitlines()[2])
                self.assertIn('typeast.builtins.parse_markdown(text, directory)', page)
                self.assertIn('read_source(source, tree)', page)

    def test_toolkit_example_in_both_help_pages(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                query, = [s for s in fences(page, 'python') if 'toolkit.plain(' in s]
                result = subprocess.check_output([sys.executable, '-I', '-B', '-c', query],
                                                 cwd=self.source.parent, text=True, timeout=30)
                self.assertEqual(result.splitlines(), ['Field notes'])
                self.assertIn(result.strip(), page)

    def test_static_source_example_in_both_help_pages(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                example, = [s for s in fences(page, 'markdown') if 'source: parts/intro.md' in s]
                query, = [s for s in fences(page, 'python') if 'view = read_source(' in s]
                self.source.write_text(example, encoding='utf-8')
                result = subprocess.check_output([sys.executable, '-I', '-B', '-c', query],
                                                 cwd=self.source.parent, text=True, timeout=30)
                self.assertEqual(result.splitlines(), ['Notes Review', 'intro.md data.csv draft', 'main.md overview.md None'])
                for line in result.splitlines():
                    self.assertIn(line, page)

    def test_title_blocks_and_selector_attributes_at_the_documented_stages(self):
        for lang, page in self.pages.items():
            with self.subTest(lang=lang):
                samples = fences(page, 'markdown')
                title, = [s for s in samples if '\n% ' in s]
                meta = self.parse(title)['meta']
                self.assertIn('title: ' + toolkit.plain(meta['title']), title.splitlines())
                self.assertIn('% ' + toolkit.plain(meta['author']), title.splitlines())
                self.assertNotIn('author', self.parse(title.replace('---\n%', '---\n\n%'))['meta'])

                binding, = [s for s in samples if '{#note ' in s]
                attrs = self.parse(binding)['blocks'][0]['c'][0]
                self.assertEqual(dict(attrs[2]), {'level': 'high'})
                self.assertIn('typeast.read_source(source).parameters', page)
                self.assertEqual(read_source(self.source).parameters[1], (self.source.resolve(), {'level': 'high'}))
                result = self.engine.render(self.source)
                self.assertEqual(result['blocks'][0]['c'][0], ['note', ['example'], [['level', 'high']]])

                rule = help_page('renderer', lang)
                sample, = [s for s in fences(rule, 'markdown') if 'header-title:' in s]
                original = self.parse(sample)
                rendered = self.engine.render(self.source)
                self.assertEqual(original['blocks'], rendered['blocks'])
                self.assertEqual(self.engine.state['typeast.title'], toolkit.plain(original['meta']['header-title']))


if __name__ == '__main__':
    unittest.main()
