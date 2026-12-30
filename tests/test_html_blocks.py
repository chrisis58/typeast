"""A joint HTML conversion must preserve the results of isolated element reads."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast import DiagnosticError, RenderEngine, nodes, pandoc, toolkit
from typeast.builtins import parse_markdown
from typeast.builtins.parsers import markdown_reader
from typeast.builtins.parsers.html_blocks import normalize_html_blocks
from typeast.workspace import parse, configure_pandoc


TABLE = """<table id="scores">
<tr><th rowspan="2">Group</th><th colspan="2">Tests</th></tr>
<tr><td>**First** [@paper]</td><td>$x_i$</td></tr>
<tbody><tr><td colspan="3">[Data](scores.csv) `raw`{=latex}</td></tr></tbody>
</table>"""
FIGURE = """<figure id="plot">
<img src="plot.png" data-docx-width="3cm" alt="Plot">
<figcaption>Results</figcaption>
</figure>"""


class HtmlBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf8')

    def write(self, path, body):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding='utf8')
        return dest

    def test_in_memory_fragments_do_not_require_the_resource_directory(self):
        missing = self.root / 'absent #1' / 'manuscript'
        fragment = '![Sample](../assets/other.png)\n\n' + FIGURE + '\n\n' + TABLE
        tree = parse_markdown(fragment, missing)
        self.assertEqual(tree, parse_markdown(fragment, self.root))
        self.assertEqual([image[2][0] for image in nodes(tree, 'Image')], ['../assets/other.png', 'plot.png'])
        self.assertEqual([table[0][0] for table in nodes(tree, 'Table')], ['scores'])
        self.assertFalse(missing.parent.exists())

    def test_parse_uses_one_html_round_trip_across_composed_sources(self):
        parts = []
        for i in range(4):
            file = f'parts/part{i}.md'
            self.write(file, '\n\n'.join(TABLE.replace('scores', f'group-{j}')
                                         for j in range(i * 5, min(i * 5 + 5, 19))))
            parts.append(f'[Part]({file}){{.compose}}')
        entry = self.write('main.md', '\n\n'.join(parts))
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            parse(entry)
        self.assertEqual([call.args[0][1:4] for call in calls.call_args_list],
                         [['json', '-t', 'html'], ['html', '-t', 'json']])
        batch = json.loads(calls.call_args_list[0].args[2])
        self.assertEqual(len(batch['blocks']), 19)
        self.assertFalse((self.root / 'output').exists())

    def test_reading_local_titles_and_yaml_does_not_reconvert_the_body(self):
        table = '<table id="{}"><tr><td>$x$</td></tr></table>'
        self.write('one.md', '% Chapter\n\n' + table.format('first') + '\n\n---\nsubtitle: Detail\n---\n')
        self.write('two.md', 'Intro\n\n' + table.format('second') + '\n\n---\ntitle: Other\n---\n')
        entry = self.write('main.md', '% Entry\n\n[One](one.md){.compose}\n\n[Two](two.md){.compose}\n')
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            tree = RenderEngine().parse(entry)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(toolkit.from_meta(tree['meta']['title']), 'Entry')
        self.assertNotIn('subtitle', tree['meta'])
        first, second = tree['blocks']
        self.assertEqual((first.params['title'], first.params['subtitle']), ('Chapter', 'Detail'))
        self.assertEqual(second.params['title'], 'Other')
        self.assertEqual([table[0][0] for table in nodes(tree, 'Table')], ['first', 'second'])

    def test_mixed_and_nested_blocks_equal_separate_reads(self):
        parts = [TABLE, 'Between.', f'::: box\n\n{FIGURE}\n\n:::', '<!-- keep -->',
                 '```html\n' + TABLE + '\n```', TABLE.replace('scores', 'other')]
        expected = [block for text in parts for block in parse_markdown(text, self.root)['blocks']]
        # Markdown assigns citation positions across the joint document.
        next(nodes(expected[-1], 'Cite'))[0][0]['citationNoteNum'] = 2
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            tree = parse_markdown('\n\n'.join(parts), self.root)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(tree['blocks'], expected)
        self.assertNotIn('typeast-fragment-', json.dumps(tree))
        self.assertEqual(len(list(nodes(tree, 'Table'))), 2)
        self.assertEqual(len(list(nodes(tree, 'Figure'))), 1)
        self.assertEqual(list(nodes(tree, 'RawInline')), [['latex', 'raw']] * 2)

    def test_repeated_source_keeps_local_paths_notes_and_cross_file_references(self):
        self.write('parts/chapter.md', '<table id="data"><tr><td>$x$ [shared][target] '
                   '<img src="cell.png" data-docx-width="1cm"> [local](table.csv) [^why]</td></tr></table>')
        entry = self.write('main.md', '[First](parts/chapter.md){.compose #first}\n\n'
                           '[Second](parts/chapter.md){.compose #second}\n\n'
                           '[target]: common.txt\n\n[^why]: See **note**.')
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            tree = RenderEngine().parse(entry)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual([t[0][0] for t in nodes(tree, 'Table')], ['data', 'second--data'])
        self.assertEqual([url for _, _, (url, _) in nodes(tree, 'Link')], ['common.txt', 'parts/table.csv'] * 2)
        self.assertEqual([(target[0], dict(attr[2])) for attr, _, target in nodes(tree, 'Image')],
                         [('parts/cell.png', {'width': '1cm'})] * 2)
        first, second = nodes(tree, 'Note')
        self.assertEqual(first, second)
        self.assertEqual(toolkit.plain(first), 'See note.')
        first[0]['c'].clear()
        self.assertEqual(toolkit.plain(second), 'See note.')

    def test_document_scoped_html_is_isolated_without_splitting_other_tables(self):
        heading = '<table><tr><td><h2>Result</h2></td></tr></table>'
        chapter = [heading, TABLE, heading, FIGURE]
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            tree = parse_markdown('\n\n'.join(chapter), self.root)
        self.assertEqual(calls.call_count, 6)
        self.assertEqual([attr[0] for _, attr, _ in nodes(tree, 'Header')], ['result', 'result'])
        self.assertEqual([b['t'] for b in tree['blocks']], ['Table', 'Table', 'Table', 'Figure'])

    def test_no_elements_and_single_elements_do_not_need_a_batch(self):
        with patch.object(markdown_reader, 'pandoc', wraps=pandoc) as calls:
            parse_markdown('<!-- comment -->\n\n`<table>`', self.root)
            calls.assert_not_called()
            parse_markdown(TABLE, self.root)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(json.loads(calls.call_args_list[0].args[2])['blocks'][0]['t'], 'RawBlock')

    def test_batch_failure_retries_every_element_and_discards_partial_results(self):
        second = TABLE.replace('scores', 'other').replace('x_i', 'y').replace('[@paper]', '')
        text = TABLE + '\n\n' + second
        expected = [parse_markdown(src, self.root)['blocks'][0] for src in (TABLE, second)]
        for fault in ('warning', 'order', 'length', 'type', 'lost', 'duplicate', 'foreign'):
            def faulty(args, wd, data):
                output = pandoc(args, wd, data)
                if run.call_count != 2:
                    return output
                doc = json.loads(output)
                parts = doc['blocks']
                if fault == 'warning':
                    raise ValueError('batch reader warning')
                if fault == 'order':
                    parts.reverse()
                elif fault == 'length':
                    parts.pop()
                elif fault == 'type':
                    parts[1]['c'][1] = [{'t': 'HorizontalRule'}]
                else:
                    key = next(nodes(parts[1], 'Span'))[0]
                    if fault == 'lost':
                        key[0] = ''
                    elif fault == 'duplicate':
                        list(nodes(parts[1], 'Span'))[1][0][0] = key[0]
                    elif fault == 'foreign':
                        parts[1]['c'][1].append({'t': 'Para', 'c': [
                            {'t': 'Span', 'c': next(nodes(parts[0], 'Span'))}]})
                return json.dumps(doc).encode()

            with self.subTest(fault=fault), patch.object(markdown_reader, 'pandoc', side_effect=faulty) as run:
                tree = parse_markdown(text, self.root)
                self.assertEqual(run.call_count, 6)
                self.assertEqual(tree['blocks'], expected)

    def test_failed_retry_points_to_the_child_and_does_not_apply_partial_edits(self):
        self.write('a.md', TABLE)
        child = self.write('parts/b.md', '::: box\n\n<table></table>\n\n:::')
        entry = self.write('main.md', '[A](a.md){.compose}\n\n[B](parts/b.md){.compose}')
        with self.assertRaisesRegex(DiagnosticError, 'Pandoc Table') as caught:
            RenderEngine().parse(entry)
        error = caught.exception
        self.assertEqual((error.code, error.stage, Path(error.path)), ('invalid_template', 'parser', child))

        child.write_text('<table><tr><td>Unclosed</td></tr>', encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine().parse(entry)
        self.assertEqual(Path(caught.exception.path), child)

        doc = json.loads(pandoc(['-f', 'markdown', '-t', 'json'], self.root,
                                (FIGURE + '\n\n<table></table>').encode()))
        original = deepcopy(doc)
        targets = []
        with self.assertRaisesRegex(ValueError, 'Pandoc Table'):
            normalize_html_blocks(doc, self.root, pandoc, resource_target=targets.append)
        self.assertEqual(doc, original)
        self.assertEqual(targets, [])

    def test_resource_callbacks_run_once_and_skip_preserved_markdown_paths(self):
        source = FIGURE + '\n\n' + TABLE
        doc = json.loads(pandoc(['-f', 'markdown', '-t', 'json'], self.root, source.encode()))
        targets = []

        def rebase(url):
            targets.append(url)
            return 'assets/' + url

        def damage_second_wrapper(args, wd, data):
            output = pandoc(args, wd, data)
            if args[1] == 'html':
                parsed = json.loads(output)
                if len(parsed['blocks']) == 2:
                    parsed['blocks'][1]['c'][0][0] = 'wrong'
                    return json.dumps(parsed).encode()
            return output

        result = normalize_html_blocks(doc, self.root, damage_second_wrapper, resource_target=rebase)
        self.assertEqual(targets, ['plot.png'])
        self.assertEqual(next(nodes(result, 'Image'))[2][0], 'assets/plot.png')
        self.assertEqual(next(nodes(result, 'Link'))[2][0], 'scores.csv')


if __name__ == '__main__':
    unittest.main()
