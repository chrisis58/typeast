"""Parser selection, source transformations and composition boundaries."""
import json
from pathlib import Path
from subprocess import CompletedProcess, check_output
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast import DiagnosticError, RenderEngine, Template, hook, nodes, pandoc, parser, renderer, toolkit
from typeast.builtins import assemble, parse_markdown
from typeast.workspace import WorkspaceEngine, configure_pandoc, inspect_extensions, inspect_pipeline, publish


class ParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_document_has_fresh_containers_and_a_native_pandoc_version(self):
        from typeast import RenderPipeline
        from typeast.engine import pipeline

        expected = parse_markdown('A', self.root)['pandoc-api-version']

        @parser('data')
        def data(ctx):
            empty = ctx.document()
            self.assertEqual(empty, {'pandoc-api-version': expected, 'blocks': [], 'meta': {}})
            empty['pandoc-api-version'].clear()
            empty['blocks'].append(None)
            empty['meta']['dirty'] = True
            return ctx.document(blocks=[{'t': 'Para', 'c': [{'t': 'Str', 'c': 'OK'}]}],
                                meta={'title': {'t': 'MetaString', 'c': 'Sample'}})

        path = self.write('records.txt', '---\ntitle: Source\n---\nData')
        engine = RenderPipeline(data)
        with patch.object(pipeline, 'pandoc', wraps=pandoc) as probe:
            tree = engine.parse(path)
        self.assertEqual(probe.call_count, 1)
        self.assertEqual(tree['pandoc-api-version'], expected)
        self.assertEqual(toolkit.plain(tree['meta']['title']), 'Source')
        self.assertNotIn('dirty', tree['meta'])
        self.assertEqual(pandoc(['-f', 'json', '-t', 'plain'], self.root,
                                json.dumps(tree).encode()).strip(), b'OK')

    def test_document_reuses_joint_reader_for_nested_parsers(self):
        @parser('data')
        def data(ctx):
            return ctx.document([{'t': 'Plain', 'c': [{'t': 'Str', 'c': 'Row'}]}])

        self.write('records.md', '---\nparser: data\n---\n')
        path = self.write('book.md', '[a](records.md){.compose}\n\n[b](records.md){.compose}')
        with patch('typeast.engine.pipeline.pandoc', side_effect=AssertionError('extra probe')):
            tree = RenderEngine(data).parse(path)
        self.assertEqual(list(nodes(tree['blocks'], 'Str')), ['Row', 'Row'])

    def test_document_reuses_validated_child_version_in_parent_and_sibling(self):
        versions = []

        @parser('parent')
        def parent(ctx):
            child = ctx.parse(ctx.load_template('child.md'))
            versions.append(child['pandoc-api-version'].copy())
            child['pandoc-api-version'].clear()
            sibling = ctx.parse(ctx.load_template('sibling.md'))
            versions.append(sibling['pandoc-api-version'])
            return ctx.document(child['blocks'])

        @parser('sibling')
        def sibling(ctx):
            return ctx.document()

        self.write('child.md', 'Ordinary Markdown')
        self.write('sibling.md', '---\nparser: sibling\n---\n')
        path = self.write('book.md', '---\nparser: parent\n---\n')
        with patch('typeast.engine.pipeline.pandoc', side_effect=AssertionError('extra probe')):
            result = RenderEngine(parent, sibling).parse(path)
        self.assertEqual(versions, [result['pandoc-api-version']] * 2)
        self.assertEqual(toolkit.plain(result['blocks']), 'Ordinary Markdown')

    def test_document_accepts_lazy_blocks_from_a_custom_child_without_probing(self):
        from typeast import RenderPipeline

        @parser('parent')
        def parent(ctx):
            def blocks():
                tree = ctx.parse(ctx.load_template('child.txt'))
                yield from tree['blocks']

            return ctx.document(blocks())

        @parser('child')
        def child(ctx):
            return {'pandoc-api-version': [1, 23], 'meta': {}, 'blocks': [{'t': 'HorizontalRule'}]}

        path = self.write('book.txt', '---\nparser: parent\n---\n')
        self.write('child.txt', '---\nparser: child\n---\n')
        with patch('typeast.engine.pipeline.pandoc', side_effect=AssertionError('extra probe')):
            result = RenderPipeline(parent, child).parse(path)
        self.assertEqual(result['pandoc-api-version'], [1, 23])
        self.assertEqual(result['blocks'], [{'t': 'HorizontalRule'}])

    def test_mixed_api_versions_identify_the_incompatible_child_in_either_order(self):
        current = parse_markdown('', self.root)['pandoc-api-version']
        other = [current[0], current[1] + 1]

        @parser('foreign')
        def foreign(ctx):
            return {'pandoc-api-version': other, 'blocks': [{'t': 'HorizontalRule'}], 'meta': {}}

        @parser('parent')
        def parent(ctx):
            blocks = []
            for name in ctx.template.body.split():
                blocks.extend(ctx.parse(ctx.load_template(name))['blocks'])
            return ctx.document(blocks)

        child = self.write('foreign.txt', '---\nparser: foreign\n---\n')
        self.write('chapter.md', 'Text')
        engine = RenderEngine(parent, foreign)
        self.write('literal.md', 'Here is a literal `.compose`.')
        for order in ('foreign.txt chapter.md', 'chapter.md foreign.txt', 'foreign.txt literal.md'):
            path = self.write('book.md', '---\nparser: parent\n---\n' + order)
            with self.subTest(order=order), patch('typeast.engine.pipeline.pandoc') as probe:
                with self.assertRaises(DiagnosticError) as caught:
                    engine.parse(path)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension),
                                 ('invalid_parser_result', 'parser', 'foreign'))
                self.assertEqual((error.path, error.field), (str(child), 'pandoc-api-version'))
                probe.assert_not_called()
                for version in (other, current):
                    self.assertIn(str(version), error.message)
                self.assertIn('ctx.document', error.hint)

    def test_custom_parsers_compare_major_and_minor_without_probing_or_rewriting(self):
        from typeast import RenderPipeline

        @parser('child')
        def child(ctx):
            return {'pandoc-api-version': [1, 23, 1], 'meta': {}, 'blocks': []}

        @parser('parent')
        def parent(ctx):
            ctx.parse(ctx.load_template('child.txt'))
            return {'pandoc-api-version': version, 'meta': {}, 'blocks': []}

        self.write('child.txt', '---\nparser: child\n---\n')
        path = self.write('book.txt', '---\nparser: parent\n---\n')
        pipeline = RenderPipeline(parent, child)
        with patch('typeast.engine.pipeline.pandoc', side_effect=AssertionError('extra probe')):
            for version in ([2, 23, 1], [1, 22], [1, 23, 9, 5], [1, 23]):
                with self.subTest(version=version):
                    if version[:2] == [1, 23]:
                        self.assertEqual(pipeline.parse(path)['pandoc-api-version'], version)
                        continue
                    with self.assertRaises(DiagnosticError) as caught:
                        pipeline.parse(path)
                    error = caught.exception
                    self.assertEqual((error.extension, error.path, error.field),
                                     ('parent', str(path), 'pandoc-api-version'))
                    self.assertIn(str(version), error.message)
                    self.assertIn('[1, 23, 1]', error.message)
                    self.assertIn('child.txt', error.message)

    def test_parser_cannot_replace_the_probed_api_with_an_incompatible_version(self):
        @parser('custom')
        def custom(ctx):
            tree = ctx.document()
            tree['pandoc-api-version'][0] += 1
            return tree

        source = self.write('entry.md', '---\nparser: custom\n---\n')
        with patch('typeast.engine.pipeline.pandoc', wraps=pandoc) as probe:
            with self.assertRaises(DiagnosticError) as caught:
                RenderEngine(custom).parse(source)
        self.assertEqual(probe.call_count, 1)
        self.assertEqual((caught.exception.code, caught.exception.extension, caught.exception.field),
                         ('invalid_parser_result', 'custom', 'pandoc-api-version'))

    def test_document_version_is_shared_only_during_one_parse(self):
        from typeast import RenderPipeline

        @parser('native')
        def native(ctx):
            if ctx.template.body.strip():
                child = ctx.parse(ctx.load_template('child.txt'))
                child['pandoc-api-version'].append(999)
            return ctx.document()

        self.write('child.txt', '')
        path = self.write('book.txt', 'parent')
        engine = RenderPipeline(native)
        versions = [[1, 23], [1, 24]]
        results = [json.dumps({'pandoc-api-version': v, 'blocks': [], 'meta': {}}).encode() for v in versions]
        with patch('typeast.engine.pipeline.pandoc', side_effect=results) as probe:
            actual = [engine.parse(path)['pandoc-api-version'] for _ in versions]
        self.assertEqual(actual, versions)
        self.assertEqual(probe.call_count, 2)

    def test_document_keeps_parser_validation_and_diagnostics(self):
        @parser('broken')
        def broken(ctx):
            return ctx.document(meta={'title': 'untagged'})

        path = self.write('data.md', '---\nparser: broken\n---')
        with self.assertRaises(DiagnosticError) as caught:
            RenderEngine(broken).parse(path)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('invalid_parser_result', 'parser', 'broken'))
        self.assertEqual(Path(error.path), path)

    def test_public_pandoc_accepts_paths_and_bytes_for_citeproc(self):
        self.write('sample.bib', '@article{sample, title={A sample}, author={Sample, Writer}, date={2020}}')
        result = pandoc(['-f', 'biblatex', '-t', 'csljson', Path('sample.bib')], self.root)
        self.assertIsInstance(result, bytes)
        references = json.loads(result)
        self.assertEqual(references[0]['id'], 'sample')
        tree = parse_markdown('See [@sample].', self.root)
        tree['meta']['references'] = toolkit.to_meta(references)
        rendered = json.loads(pandoc(('-f', 'json', '-t', 'json', '--citeproc'), str(self.root),
                                     json.dumps(tree).encode('utf8')))
        self.assertIn('Sample', toolkit.plain(rendered['blocks'][0]))
        self.assertIn('2020', toolkit.plain(rendered['blocks'][0]))
        bibliography = rendered['blocks'][1]
        self.assertEqual(bibliography['c'][0][0], 'refs')
        self.assertIn('a sample', toolkit.plain(bibliography).casefold())

    def test_public_pandoc_fails_on_warnings_unless_requested(self):
        command = ['-f', 'markdown', '-t', 'plain', '--citeproc']
        with self.assertRaisesRegex(ValueError, 'missing-example'):
            pandoc(command, self.root, b'[@missing-example]')
        self.assertIn(b'missing-example', pandoc(command, self.root, b'[@missing-example]', fail_on_warnings=False))

    def test_pandoc_decodes_each_diagnostic_line_without_changing_binary_output(self):
        warning = 'UTF-8 warning: 样式.csl'
        error = 'Cannot read 章节.md'
        stderr = warning.encode() + b'\r\n' + error.encode('cp936') + b'\r\n'
        process = CompletedProcess([], 1, b'\xff\x00', stderr)
        with patch('typeast.engine.pandoc_io.pandoc_executable', return_value='pandoc'), \
             patch('typeast.engine.pandoc_io.subprocess.run', return_value=process), \
             patch('typeast.engine.pandoc_io._stderr_encoding', return_value='cp936') as fallback:
            with self.assertRaises(ValueError) as failed:
                pandoc([], self.root)
            self.assertEqual(str(failed.exception), warning + '\r\n' + error)
            # The CP936 bytes for 图 are also a valid UTF-8 sequence.
            process.stderr = '图.md'.encode('cp936')
            with self.assertRaises(ValueError) as ambiguous:
                pandoc([], self.root)
            self.assertEqual(str(ambiguous.exception), '\u037c.md')
            fallback.assert_called_once_with()
            process.stderr = b'bad byte: \x81'
            with self.assertRaisesRegex(ValueError, 'bad byte: \ufffd'):
                pandoc([], self.root)
            process.returncode = 0
            self.assertEqual(pandoc([], self.root), b'\xff\x00')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows ANSI code page')
    def test_windows_native_diagnostics_in_python_utf8_mode(self):
        # Exercise the real platform choice even when Python's preferred encoding is UTF-8.
        raw = '章节.md'.encode('cp936')
        code = ('import json, sys\n'
                'from typeast.engine.pandoc_io import pandoc_message\n'
                'print(json.dumps(pandoc_message(sys.stdin.buffer.read())))')
        output = check_output([sys.executable, '-X', 'utf8', '-c', code], input=raw)
        self.assertEqual(json.loads(output), raw.decode('mbcs', errors='replace'))

    def test_joint_read_maps_native_diagnostics_to_the_original_source(self):
        part = self.write('子稿.md', 'Child')
        entry = self.write('entry.md', '[Child](子稿.md){.compose}')
        failed = CompletedProcess([], 1, b'', 'source1/part1.md: 缺少样式'.encode('cp936'))
        with patch('typeast.builtins.parsers.assembly.run_pandoc', return_value=failed), \
             patch('typeast.engine.pandoc_io._stderr_encoding', return_value='cp936'):
            with self.assertRaises(DiagnosticError) as caught:
                RenderEngine().parse(entry)
        self.assertEqual(caught.exception.code, 'invalid_template')
        self.assertEqual(Path(caught.exception.path), part)
        self.assertIn(f'{part}: 缺少样式', caught.exception.message)

    def test_markdown_composes_in_place_with_nested_prose_and_layout(self):
        self.write('parts/inner.md', 'Before\n\n[Leaf](child%20file.md){.compose}\n\nAfter')
        self.write('parts/child file.md', 'Child')
        entry = self.write('entry.md', '# Start\n\n::: {.page-layout .section}\n\n'
                           '[Inner](parts/inner.md){.compose}\n\n:::\n\nEnd')
        blocks = RenderEngine().render(entry)['blocks']
        self.assertEqual([toolkit.plain(block) for block in blocks], ['Start', 'Before\nChild\nAfter', 'End'])
        self.assertEqual(blocks[1]['c'][0][1], ['page-layout', 'section'])

    def test_ordinary_links_lists_and_code_are_not_directives(self):
        for tail in ('', '\n\n[Insert](leaf.md){.compose}'):
            self.write('leaf.md', 'Included')
            entry = self.write('entry.md', '[Link](missing.md)\n\n- [List](missing.md)\n\n'
                               '`[Inline](missing.md){.compose}`\n\n```md\n[Code](missing.md){.compose}\n```' + tail)
            blocks = RenderEngine().render(entry)['blocks']
            self.assertEqual([b['t'] for b in blocks[:4]], ['Para', 'BulletList', 'Para', 'CodeBlock'])
            self.assertEqual([url for _, _, (url, _) in nodes(blocks, 'Link')], ['missing.md'] * 2)
            if tail:
                self.assertEqual(toolkit.plain(blocks[-1]), 'Included')

    def test_plain_docs_skip_html_rewrites_but_native_image_options_still_apply(self):
        from typeast.builtins.parsers import markdown_reader as reader
        self.write('leaf.md', 'Text without HTML')
        entry = self.write('entry.md', '[Leaf](leaf.md){.compose}')
        with patch.object(reader, 'normalize_html_blocks', wraps=reader.normalize_html_blocks) as blocks, \
             patch.object(reader, 'normalize_html_images', wraps=reader.normalize_html_images) as images:
            RenderEngine().parse(entry)
            blocks.assert_not_called()
            images.assert_not_called()
            self.write('leaf.md', '![Alt](image.png){data-docx-width="4cm"}')
            tree = RenderEngine().parse(entry)
            images.assert_called_once()
        image, = nodes(tree, 'Image')
        self.assertEqual(dict(image[0][2]), {'width': '4cm'})

    def test_simple_nested_manifests_only_need_the_joint_reader(self):
        from typeast.builtins.parsers import assembly, composition
        self.write('正文/leaf.md', 'Body')
        self.write('正文/group.md', '  [第一章](leaf.md){.compose #one}\n \t\n[第二章](./leaf.md){#two .compose}\n')
        entry = self.write('book.md', '# 文档 1\n\n[Chapters](正文/group.md){.compose}')
        engine = RenderEngine()
        with patch.object(composition, 'read_markdown', wraps=composition.read_markdown) as discover, \
             patch.object(assembly, 'read_parts', wraps=assembly.read_parts) as joint, \
             patch.object(engine, '_scan', wraps=engine._scan) as scan:
            blocks = engine.render(entry)['blocks']
        discover.assert_not_called()
        joint.assert_called_once()
        self.assertEqual(scan.call_count, 2)  # before Transform and on its final output
        self.assertEqual(blocks[0]['t'], 'Header')
        self.assertEqual(toolkit.plain(blocks[0]), '文档 1')
        self.assertEqual(toolkit.plain(blocks[1:]), 'Body\nBody')

    def test_literal_compose_uses_one_reader_and_never_loads_code_samples(self):
        from typeast.builtins.parsers import markdown_reader as reader
        sample = '[Example](missing.md){.compose}'
        for body in ('    ' + sample, '```md\n' + sample + '\n```', '`' + sample + '`'):
            with self.subTest(body=body):
                entry = self.write('example.md', body)
                with patch.object(reader, 'run_pandoc', wraps=reader.run_pandoc) as read:
                    tree = RenderEngine().parse(entry)
                read.assert_called_once()
                self.assertIn(sample, toolkit.plain(tree['blocks']))

    def test_instance_ids_survive_expansion_and_rebind_repeated_anchors(self):
        self.write('leaf.md', '# Title {#title}\n\n[Local](#title)')
        entry = self.write('entry.md', '[A](leaf.md){.compose #first}\n\n[B](leaf.md){#second .compose}')
        tree = RenderEngine().parse(entry)
        self.assertEqual([attr[0] for attr, _ in nodes(tree['blocks'], 'Div')], ['first', 'second'])
        self.assertEqual([url for _, _, (url, _) in nodes(tree['blocks'], 'Link')], ['#title', '#second--title'])

    def test_instance_ids_belong_to_the_template_that_declares_them(self):
        self.write('leaf.md', 'Body')
        self.write('group.md', '[Jump](#unit)\n\n[Leaf](leaf.md){.compose #unit}')
        entry = self.write('entry.md', '[A](group.md){.compose}\n\n[B](group.md){.compose}')
        tree = RenderEngine().parse(entry)
        ids = [attr[0] for attr, _ in nodes(tree['blocks'], 'Div') if attr[0]]
        self.assertEqual(ids, ['unit', 'part-group-2--unit'])
        self.assertEqual([url for _, _, (url, _) in nodes(tree['blocks'], 'Link')], ['#' + key for key in ids])
        entry.write_text('[A](leaf.md){.compose #unit}\n\n[B](leaf.md){.compose #unit}', encoding='utf-8')
        with self.assertRaisesRegex(DiagnosticError, 'Duplicate identifier #unit'):
            RenderEngine().render(entry)

    def test_mixed_entry_and_child_share_reference_definitions(self):
        self.write('sub/leaf.md', 'See [site][home].\n\n[asset]: sample.txt')
        entry = self.write('entry.md', '[File][asset]\n\n[Leaf](sub/leaf.md){.compose}\n\n'
                           '[home]: https://example.org')
        tree = RenderEngine().render(entry)
        self.assertEqual([url for _, _, (url, _) in nodes(tree['blocks'], 'Link')],
                         ['sub/sample.txt', 'https://example.org'])

    def test_only_final_joint_read_checks_for_unused_notes(self):
        src = self.write('entry.md', '[Child](child.md){.compose}\n\n[^root]: Root note.')
        self.write('child.md', 'See[^root].\n\n[Leaf](leaf.md){.compose}\n\n[^child]: Child note.')
        self.write('leaf.md', 'Also[^child].')
        notes = nodes(RenderEngine().parse(src), 'Note')
        self.assertEqual([toolkit.plain(item) for item in notes], ['Root note.', 'Child note.'])
        self.write('leaf.md', 'Unused')
        with self.assertRaisesRegex(DiagnosticError, 'not used'):
            RenderEngine().parse(src)
        with self.assertRaisesRegex(DiagnosticError, 'not used'):
            RenderEngine().parse(self.write('plain.md', '`.compose`\n\n[^unused]: Note.'))

    def test_invalid_placements_and_paths_report_the_declaring_template(self):
        entry = self.write('entry.md', '[Nested](sub/child.md){.compose}')
        link = '[Leaf](leaf.md){.compose}'
        for body in ('Text ' + link, '- ' + link, '> ' + link, link + '\n' + link):
            with self.subTest(body=body):
                child = self.write('sub/child.md', body)
                with self.assertRaisesRegex(DiagnosticError, 'own paragraph') as exc:
                    RenderEngine().render(entry)
                self.assertEqual(Path(exc.exception.path), child)
        for path in ('/absolute.md', 'https://example.org/file.md', 'file.txt', 'leaf.md#id', 'leaf.md?q=1'):
            with self.subTest(path=path):
                child = self.write('sub/child.md', link.replace('leaf.md', path))
                with self.assertRaisesRegex(DiagnosticError, 'relative .md path') as exc:
                    RenderEngine().render(entry)
                self.assertEqual(Path(exc.exception.path), child)

    def test_default_and_explicit_composable_markdown_share_the_joint_reader(self):
        engine = RenderEngine()
        self.assertEqual(set(engine.parsers), {'composable-markdown'})
        self.assertEqual(engine.default_parser, 'composable-markdown')
        self.write('nested/part.md', '---\nparser: composable-markdown\n---\n[Leaf](leaf.md){.compose}')
        self.write('nested/leaf.md', 'A [shared][ref] link.')
        body = '[Part](nested/part.md){.compose}\n\n[ref]: https://example.org'
        entry = self.write('entry.md', body)
        default = engine.parse(entry)
        self.write('entry.md', '---\nparser: composable-markdown\n---\n' + body)
        explicit = engine.parse(entry)
        self.assertEqual(default, explicit)
        link, = nodes(explicit, 'Link')
        self.assertEqual(link[2][0], 'https://example.org')
        self.assertEqual([list(run) for run in engine.trace.parsers], [['composable-markdown']])

    def test_markdown_is_not_a_parser_alias(self):
        entry = self.write('entry.md', '---\nparser: markdown\n---\n- [Child](child.md)')
        with self.assertRaises(DiagnosticError) as exc:
            RenderEngine().render(entry)
        self.assertEqual(exc.exception.code, 'unknown_parser')

    def test_composition_uses_entry_queue_and_reports_source_count(self):
        self.write('child.md', '---\nbuild: {pre-parse: [absent]}\n---\nBody')
        entry = self.write('entry.md', '[Child](child.md){.compose}')
        plan = inspect_pipeline(entry, config=self.config)
        self.assertEqual(plan['parser'], 'composable-markdown')
        self.assertIsNone(plan['requested_parser'])
        self.assertEqual(plan['templates'][1]['parser'], 'composable-markdown')
        self.assertEqual(plan['queues']['pre-parse'], [])
        path = publish(entry, config=self.config, skip_hooks={'git-review'})
        report = json.loads(path.with_suffix('.build.json').read_bytes())
        self.assertNotIn('pre-parse', report['hooks'])
        run, = report['parsers']
        self.assertEqual(run['composable-markdown']['report'], {'sources': 1})

    def test_unmatched_classes_preserve_composition_and_native_attributes(self):
        self.write('child.md', 'Body')
        entry = self.write('entry.md', '---\nclasses: [book]\n---\n::: {#front .part}\n\n[Child](child.md){.compose}\n\n:::')
        tree = RenderEngine().render(entry)
        self.assertEqual(tree['blocks'][0]['c'][0], ['', ['book'], []])
        self.assertEqual(tree['blocks'][0]['c'][1][0]['c'][0], ['front', ['part'], []])
        self.assertEqual(toolkit.plain(tree['blocks']), 'Body')

    def test_choice_errors_include_the_template_path(self):
        for field, code in [('parser: missing', 'unknown_parser'), ('parser: []', 'invalid_parser'),
                            ('renderer: custom', 'invalid_template'), ('layout: book', 'invalid_template')]:
            with self.subTest(field=field):
                entry = self.write('entry.md', f'---\n{field}\n---\nBody')
                with self.assertRaises(DiagnosticError) as exc:
                    RenderEngine().render(entry)
                self.assertEqual(exc.exception.code, code)
                self.assertEqual(Path(exc.exception.path), entry)

    def test_invalid_pandoc_document_fails_during_parse(self):
        entry = self.write('entry.md', '---\nparser: invalid\n---\nBody')

        @parser('invalid')
        def invalid(ctx):
            return doc

        for doc in ({'blocks': []}, {'blocks': [], 'pandoc-api-version': '1.23'},
                    {'blocks': ['text'], 'pandoc-api-version': [1, 23]}):
            with self.subTest(doc=doc):
                engine = RenderEngine(invalid)
                with self.assertRaises(DiagnosticError) as exc:
                    engine.render(entry)
                self.assertEqual(exc.exception.code, 'invalid_parser_result')
                self.assertEqual(engine.trace.parsers[0]['invalid']['status'], 'failed')

    def test_pre_parse_must_return_template(self):
        @hook.pre_parse('bad')
        def bad(ctx):
            return ctx.template.body

        path = self.write('entry.md', '---\nbuild: {pre-parse: [bad]}\n---\nBody')
        with self.assertRaisesRegex(DiagnosticError, 'must return a Template'):
            RenderEngine(bad).render(path)

    def test_custom_transform_consumes_the_composed_tree(self):
        @renderer.transform('.wrapper', name='wrapper', when='leave')
        def wrapper(ctx):
            ctx.node['c'][1].append({'t': 'Para', 'c': [{'t': 'Str', 'c': 'Tail'}]})
            return None

        self.write('leaf.md', 'Body')
        entry = self.write('entry.md', '---\nclasses: [wrapper]\n---\n[L](leaf.md){.compose}')
        container, = RenderEngine(wrapper).render(entry)['blocks']
        self.assertEqual([toolkit.plain(b) for b in container['c'][1]], ['Body', 'Tail'])

    def test_repeated_custom_sources_rebind_links_at_parse_time(self):
        class Plugin:
            @parser('custom')
            def custom(self, ctx):
                ctx.report['chapter'] = ctx.template.path.stem
                return parse_markdown(ctx.template.body, ctx.template.path.parent)

        entry = self.write('entry.md', '[A](leaf.md){.compose}\n\n[B](leaf.md){.compose}')
        self.write('leaf.md', '---\nparser: custom\n---\n# Chapter {#chapter}\n\n[Here](#chapter)')
        engine = RenderEngine(Plugin().custom)
        tree = engine.parse(entry)
        ids = [attr[0] for _, attr, _ in nodes(tree['blocks'], 'Header')]
        links = [target[0] for _, _, target in nodes(tree['blocks'], 'Link')]
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual(links, ['#' + key for key in ids])
        self.assertEqual([list(r) for r in engine.trace.parsers], [['composable-markdown'], ['custom'], ['custom']])
        self.assertEqual(engine.trace.parsers[1]['custom']['report'], {'chapter': 'leaf'})
        rendered = engine.render(entry)
        self.assertEqual([attr[0] for _, attr, _ in nodes(rendered['blocks'], 'Header')], ids)
        self.assertEqual([target[0] for _, _, target in nodes(rendered['blocks'], 'Link')], links)

    def test_independent_manifests_can_share_an_anchored_leaf(self):
        @parser('book')
        def book(ctx):
            return assemble(ctx, [ctx.template.body.strip()])

        entry = self.write('entry.md', '[A](a/book.md){.compose}\n\n[B](b/book.md){.compose}')
        for directory in ('a', 'b'):
            self.write(directory + '/book.md', '---\nparser: book\n---\n../leaf.md')
        content = '# Chapter {#chapter}\n\n[Here](#chapter)'
        self.write('leaf.md', content)
        engine = RenderEngine(book)
        blocks = engine.render(entry)['blocks']
        ids = [attr[0] for _, attr, _ in nodes(blocks, 'Header')]
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual([target[0] for _, _, target in nodes(blocks, 'Link')], ['#' + key for key in ids])
        self.write('other.md', content)
        self.write('b/book.md', '---\nparser: book\n---\n../other.md')
        with self.assertRaisesRegex(ValueError, 'Duplicate identifier #chapter'):
            engine.render(entry)

    def test_layout_origin_does_not_rebase_nested_leaf_anchors(self):
        @parser('book')
        def book(ctx):
            return assemble(ctx, ['sub/inner.md'])

        entry = self.write('entry.md', '[A](a/book.md){.compose}\n\n[B](b/book.md){.compose}')
        for directory in ('a', 'b'):
            self.write(directory + '/book.md', '---\nparser: book\n---\nIndex')
            self.write(directory + '/sub/inner.md', '---\nclasses: [page-layout, section]\n'
                       'page-numbering: {format: upperRoman}\n---\n[L](../../leaf.md){.compose}')
        self.write('leaf.md', '# Heading {#anchor}\n\n[Here](#anchor)')
        blocks = RenderEngine(book).render(entry)['blocks']
        ids = [attr[0] for _, attr, _ in nodes(blocks, 'Header')]
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual([target[0] for _, _, target in nodes(blocks, 'Link')], ['#' + key for key in ids])

    def test_loading_entry_as_child_does_not_change_publish_options(self):
        @parser('load-only')
        def load_only(ctx):
            ctx.load_template(ctx.template.path)
            return parse_markdown('Body', ctx.template.path.parent)

        path = self.write('entry.md', '---\nparser: load-only\nbuild: {output-filename: desired, '
                          'read-only: false, pre-publish: [close-output]}\n---\nBody')
        engine = WorkspaceEngine(self.root, path, {})
        engine.register(load_only)
        engine._parse_document(engine.entry)
        self.assertEqual(engine.output_filename, 'desired.docx')
        self.assertFalse(engine.output_read_only)
        self.assertEqual([step.name for step in engine.pre_publish], ['close-output'])

    def test_diamond_and_parallel_edges_load_once_but_keep_each_instance(self):
        root = self.write('root.md', '[L](left.md){.compose}\n\n[R](right.md){.compose}')
        self.write('left.md', '[A](shared.md){.compose}\n\n[B](shared.md){.compose}')
        self.write('right.md', '[C](sub/../shared.md){.compose}')
        shared = self.write('shared.md', '[Leaf](leaf.md){.compose}')
        leaf = self.write('leaf.md', '# Title {#name}\n\n[Local](#name)')
        from typeast.builtins.parsers import composition
        with patch.object(Template, 'load', wraps=Template.load) as load, \
             patch.object(composition, 'references', wraps=composition.references) as discover:
            tree = RenderEngine().parse(root)
        for path in (shared, leaf):
            self.assertEqual(sum(c.args[0] == path for c in load.call_args_list), 1)
        self.assertEqual(sum(c.args[0].path == shared for c in discover.call_args_list), 1)
        anchors = [attrs[0] for _, attrs, _ in nodes(tree['blocks'], 'Header')]
        self.assertEqual(len(set(anchors)), 3)
        self.assertEqual([target[0] for _, _, target in nodes(tree['blocks'], 'Link')],
                         ['#' + name for name in anchors])
        plan = inspect_pipeline(root)
        self.assertEqual(len(plan['parts']), 9)  # entry and every composition occurrence
        self.assertEqual(len(plan['templates']), 5)
        self.assertNotIn('replay', plan['templates'][0])

    def test_shared_custom_parser_inputs_have_independent_parameters(self):
        values = []

        @parser('collect')
        def collect(ctx):
            values.append(ctx.template.params['items'].pop())
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        source = self.write('entry.md', '[First](leaf.md){.compose}\n\n[Second](./leaf.md){.compose}')
        self.write('leaf.md', '---\nparser: collect\nitems: [value]\n---\nBody')
        engine = RenderEngine(collect)
        self.assertEqual(toolkit.plain(engine.render(source)['blocks']), 'BodyBody')
        self.assertEqual(values, ['value', 'value'])

    def test_cycle_detected_before_joint_reader_and_generated_templates_are_distinct(self):
        root = self.write('entry.md', '[Child](dir/one.md){.compose}')
        child = self.write('dir/one.md', '[Next](two.md){.compose}')
        next_path = self.write('dir/two.md', '[Loop](../dir/one.md){.compose}')
        with patch('typeast.builtins.parsers.assembly.read_parts') as reader:
            with self.assertRaises(DiagnosticError) as error:
                RenderEngine().parse(root)
            reader.assert_not_called()
        self.assertEqual(error.exception.code, 'template_cycle')
        self.assertEqual(error.exception.cycle, (root, child, next_path, child))

        @parser('generated')
        def generated(ctx):
            return assemble(ctx, [Template(Path('virtual.md'), {}, text) for text in ('First', 'Second')])

        tree = RenderEngine(generated).render(root, overrides={'parser': 'generated'})
        self.assertEqual(toolkit.plain(tree['blocks']), 'FirstSecond')

    def test_parser_dispatch_checks_cycles_and_resolves_relative_paths(self):
        @parser('delegate')
        def delegate(ctx):
            return ctx.parse(ctx.load_template(ctx.template.body.strip()))

        entry = self.write('entry.md', '---\nparser: delegate\n---\nsub/child.md')
        self.write('sub/child.md', '---\nparser: delegate\n---\nleaf.md')
        self.write('sub/leaf.md', 'Text')
        engine = RenderEngine(delegate)
        self.assertEqual(toolkit.plain(engine.render(entry)['blocks']), 'Text')
        self.write('sub/leaf.md', '---\nparser: delegate\n---\n../entry.md')
        with self.assertRaisesRegex(DiagnosticError, 'Circular template reference'):
            engine.render(entry)
        self.assertEqual(engine.trace.parsers[0]['delegate']['status'], 'failed')

    def test_inspection_and_duplicate_registration(self):
        detail = inspect_extensions('parsers', name='composable-markdown', builtins=True)['detail']
        self.assertEqual(detail['kind'], 'parser')
        self.assertIn('{.compose}', detail['documentation'])
        engine = RenderEngine()
        with self.assertRaisesRegex(ValueError, 'duplicate parser'):
            engine.register(engine.parsers['composable-markdown'])
