"""Exercise the bilingual site examples against the installed distribution."""
import ast
from importlib.resources import files
from io import BytesIO
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.enum.section import WD_SECTION
from lxml import etree as ET
from PIL import Image

from typeast import DiagnosticError, RenderEngine, nodes, read_source, toolkit
from typeast.builtins.git_input import git
from typeast.workspace import ParsedDocument, init_workspace, inspect_pipeline, parse, publish, render_bytes


DOCS = Path(__file__).resolve().parents[1] / 'docs'


def snippets(page, language):
    return re.findall(rf'^```{language}\n(.+?)^```$', page, re.M | re.S)


def run_demo(root, script):
    subprocess.run([sys.executable, '-I', str(script)], cwd=root, check=True)


class HelpExampleTests(unittest.TestCase):
    def test_native_formatting_example_only_disables_proofing_on_matched_runs(self):
        from typeast import render_docx

        for suffix in ('', '.zh-CN'):
            with self.subTest(lang=suffix), TemporaryDirectory() as temp:
                page = files('typeast').joinpath('docs', f'extension-points{suffix}.md').read_text(encoding='utf8')
                section = page.split('{#native-formatting}')[1].split('\n### ')[0]
                example, = snippets(section, 'markdown')
                source, = snippets(section, 'python')
                plugin = {}
                exec(source, plugin)
                entry = Path(temp) / 'parts.md'
                entry.write_text(f'Before.\n\n{example}\n\nAfter.', encoding='utf8')
                doc = Document(BytesIO(render_docx(entry, engine=RenderEngine(plugin['part_number']))))
                before, part, after = doc.paragraphs
                self.assertEqual(part.text, 'AX-2048 Rev B')
                self.assertTrue(all(run.font.no_proof for run in part.runs))
                self.assertTrue(any(run.bold for run in part.runs))
                self.assertIsNone(part.style.font.no_proof)
                self.assertIsNone(before.runs[0].font.no_proof)
                self.assertIsNone(after.runs[0].font.no_proof)

    def test_table_header_example_applies_the_declared_border(self):
        for suffix in ('', '.zh-CN'):
            with self.subTest(suffix=suffix), TemporaryDirectory() as temp:
                page = files('typeast').joinpath('docs', f'table-header{suffix}.md').read_text(encoding='utf8')
                example, = snippets(page, 'markdown')
                root = Path(temp)
                (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf8')
                entry = root / 'table.md'
                entry.write_text(example, encoding='utf8')
                table, = Document(publish(entry)).tables
                self.assertEqual(table.style.name, 'Results')
                # Word stores border widths in eighths of a point.
                self.assertEqual(table._tbl.xpath('./w:tr[1]//w:tcBorders/w:bottom/@w:sz'), ['6', '6'])

    def test_readme_groups_renderer_rules_and_detailed_pipeline_shows_decorators(self):
        for suffix in ('', '.zh-CN'):
            pipeline = files('typeast').joinpath('docs', f'pipeline{suffix}.svg')
            overview = DOCS / 'public/images' / f'markdown-to-docx{suffix}.svg'
            diagrams = [(pipeline, ['@renderer.transform', '@renderer.write', '@renderer.layout'])]
            if DOCS.is_dir():  # The source distribution excludes the site and its README illustrations.
                diagrams.append((overview, ['@renderer']))
            for diagram, expected in diagrams:
                with self.subTest(diagram=diagram.name):
                    svg = ET.fromstring(diagram.read_bytes())
                    labels = [element.text for element in svg.findall('.//{*}text') if element.text]
                    self.assertIn('@parser', labels)
                    self.assertEqual([label for label in labels if label.startswith('@renderer')], expected)
                    if diagram == pipeline:
                        self.assertIn('ParameterLoader', labels)
                    else:
                        self.assertIn('Hooks', labels)
                        self.assertEqual(len(svg.findall(".//{*}g[@id='optional-hooks']/{*}circle")), 4)

    def test_site_and_offline_examples_import_only_public_names(self):
        import typeast
        from typeast import builtins, workspace

        exports = {pkg.__name__: pkg.__all__ for pkg in (typeast, builtins, workspace)}
        pages = [p for p in files('typeast').joinpath('docs').iterdir() if p.name.endswith('.md')]
        for lang in ('', 'zh-CN'):
            for section in ('guide', 'reference', 'extending', 'contributing'):
                pages.extend((DOCS / lang / section).glob('*.md'))
        for page in pages:
            for code in snippets(page.read_text(encoding='utf8'), 'python'):
                if 'typeast' not in code:
                    continue
                with self.subTest(page=str(page)):
                    for node in ast.walk(ast.parse(code)):
                        if isinstance(node, ast.Import):
                            for item in node.names:
                                if item.name.split('.')[0] == 'typeast':
                                    self.assertIn(item.name, exports)
                        elif isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] == 'typeast':
                            self.assertIn(node.module, exports)
                            for item in node.names:
                                self.assertIn(item.name, exports[node.module])

    def test_public_pandoc_example_converts_biblatex_to_csl_json(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang):
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                example, = snippets(page.split('{#pandoc}')[1].split('\n### ')[0], 'python')
                results = {}
                exec(example, results)
                self.assertEqual(results['references'][0]['id'], 'sample')

    def test_renderer_report_reader_handles_the_excerpt_and_a_published_document(self):
        with TemporaryDirectory() as tmp:
            root = init_workspace('.', output_dir=tmp, lang='en')
            entry = root / 'manuscript/main.md'
            entry.write_text('::: keep-together\n\nFirst\n\nSecond\n\n:::\n', encoding='utf8')
            actual = json.loads(publish(entry).with_suffix('.build.json').read_bytes())
            for lang in ('', 'zh-CN'):
                page = (DOCS / lang / 'reference/build-report.md').read_text(encoding='utf8')
                self.assertIn('output_rollback_failed', page)
                self.assertIn('invalid_post_publish_result', page)
                sample = json.loads(snippets(page, 'json')[0])
                self.assertEqual(list(sample)[:5], ['status', 'schema_version', 'typeast_version', 'source', 'output'])
                self.assertEqual(list(sample), [key for key in actual if key in sample])
                self.assertEqual(sample['schema_version'], actual['schema_version'])
                self.assertEqual(sample['input'], actual['input'])
                reader, outputs = snippets(page, 'python')[:2]
                for data in (sample, actual):
                    with self.subTest(lang=lang, published=data is actual):
                        self.assertTrue({'rules', 'layouts'}.isdisjoint(data))
                        self.assertEqual(list(data['renderer']), ['definitions', 'transform', 'write', 'layout'])
                        self.assertEqual(data['schema_version'], 3)
                        obsolete = {'post_publish', 'word_export', 'word_toc_update', 'word_navigation'}
                        self.assertTrue(obsolete.isdisjoint(data))
                        rows = []
                        exec(reader, {'data': data, 'print': lambda *row: rows.append(row)})
                        self.assertEqual([row[0] for row in rows],
                                         [stage for stage in ('transform', 'write', 'layout')
                                          for _ in data['renderer'][stage]])
                        for stage, identifier, selector, *_ in rows:
                            definition = data['renderer']['definitions'][identifier]
                            self.assertEqual((stage, selector), (definition['stage'], definition['selector']))
                        if data is actual:
                            self.assertIn(('write', 'write::keep-together'), [row[:2] for row in rows])
                        paths = []
                        exec(outputs, {'data': data, 'print': lambda *row: paths.append(row)})
                        expected = [] if data is actual else [('export-pdf', '/project/output/intro.pdf')]
                        self.assertEqual(paths, expected)
                failed = {'status': 'failed', 'outputs': ['saved.pdf'],
                          'diagnostic': {'message': 'Invalid count'}}
                data = {'hooks': {'post-publish': [{'export': failed}]}}
                paths = []
                exec(outputs, {'data': data, 'print': lambda *row: paths.append(row)})
                self.assertEqual(paths, [('export', 'Invalid count'), ('export', 'saved.pdf')])

    def test_compare_files_without_a_git_repository_or_workspace(self):
        for suffix in ('', '.zh-CN'):
            with self.subTest(suffix=suffix), TemporaryDirectory() as temp:
                page = files('typeast').joinpath('docs', f'git-review{suffix}.md').read_text(encoding='utf8')
                example, = (s for s in snippets(page, 'python') if 'compare_docx' in s)
                for name, text in [('before', 'Count 3'), ('after', 'Count 5')]:
                    doc = Document()
                    doc.add_paragraph(text)
                    doc.save(str(Path(temp, f'{name}.docx')))
                result = subprocess.check_output(
                    [sys.executable, '-I', '-c', example + '\nassert annotated != target'],
                    cwd=temp, text=True, timeout=30)
                self.assertEqual(result.strip(), '1')


@unittest.skipUnless((DOCS / 'extending').is_dir(), 'Site source is outside the source distribution')
class DocumentationTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for the documentation sync')
    def test_examples_are_indexed_once_and_old_links_survive(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            site = root / 'docs'
            shutil.copytree(DOCS, site, ignore=shutil.ignore_patterns('node_modules', 'dist', 'cache', 'public'))
            shutil.copytree(DOCS.parent / 'src/typeast/docs', root / 'src/typeast/docs')
            for script in ('sync-builtins.mjs', 'generate-llms.mjs'):
                subprocess.run(['node', str(site / 'scripts' / script)], cwd=root, check=True,
                               stdout=subprocess.PIPE)
            for lang, heading in (('', 'Examples'), ('zh-CN', '使用案例')):
                output = site / 'public' / lang
                index = (output / 'llms.txt').read_text(encoding='utf8')
                group = index.split(f'## {heading}\n', 1)[1].split('\n## ', 1)[0]
                readme = DOCS.parent / ('README.zh-CN.md' if lang else 'README.md')
                readme_text = readme.read_text(encoding='utf8')
                for name in ('index', 'article', 'tender', 'manual', 'report', 'exam'):
                    with self.subTest(lang=lang, example=name):
                        self.assertEqual(index.count(f'/examples/{name}.md'), 1)
                        self.assertIn(f'/examples/{name}.md', group)
                        page = (output / 'examples' / f'{name}.md').read_text(encoding='utf8')
                        self.assertNotIn('@include:', page)
                        refs = set(re.findall(r'\]\[([\w.-]+)\]', page))
                        definitions = set(re.findall(r'^\[([\w.-]+)\]: ', page, re.M))
                        self.assertLessEqual(refs, definitions)
                        if name != 'index':
                            self.assertIn(f'cd typeast-examples/{name}', page)
                            workspace, = re.findall(rf'^\[{name}-workspace\]: (https://\S+)$', page, re.M)
                            self.assertIn(f']({workspace})', readme_text)
                            self.assertRegex(workspace, rf'/tree/(?:[0-9a-f]{{40}}|{name}-v[\w.-]+)/{name}$')
                            self.assertIn(f'/examples/{name})', readme_text)
                            ref = workspace.split('/tree/')[1].split('/')[0]
                            for text in (page, readme_text):
                                previews = re.findall(
                                    rf'githubusercontent\.com/chrisis58/typeast-examples/([^/]+)/{name}/preview/',
                                    text)
                                self.assertEqual(set(previews), {ref})
                for name in ('article', 'tender'):
                    old = output / 'guide' / f'{name}-example.html'
                    self.assertIn(f'../examples/{name}', old.read_text(encoding='utf8'))
                    self.assertEqual(old.with_suffix('.md').read_bytes(),
                                     (output / 'examples' / f'{name}.md').read_bytes())

    def test_parser_document_example_in_both_languages(self):
        from typeast import RenderPipeline

        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                example, = snippets(page.split('{#parser-document}')[1].split('\n### ')[0], 'python')
                namespace = {}
                exec(example, namespace)
                entry = Path(temp, 'lines.txt')
                entry.write_text('A\n\n**B**', encoding='utf8')
                tree = RenderPipeline(namespace['literal_lines']).parse(entry)
                self.assertEqual([c[1] for c in nodes(tree, 'CodeBlock')], ['A', '**B**'])
                self.assertEqual(toolkit.plain(tree['meta']['title']), 'Log')

    def test_introduction_publishes_the_default_manuscript(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                intro = (DOCS / lang / 'guide/what-is-typeast.md').read_text(encoding='utf8')
                manuscript, = snippets(intro, 'markdown')
                command, = snippets(intro, 'sh')
                prefix, run, tool, action, entry = shlex.split(command)
                self.assertEqual((prefix, run, tool, action), ('uv', 'run', 'typeast', 'publish'))
                self.assertEqual(manuscript.rstrip(), (root / entry).read_text(encoding='utf8').rstrip())
                self.assertFalse(inspect_pipeline(root / entry)['requires_word'])
                subprocess.run([sys.executable, '-I', '-m', tool, action, entry], cwd=root,
                               check=True, capture_output=True)
                docx = root / 'output/main.docx'
                self.assertIn(docx.relative_to(root).as_posix(), intro)
                document = Document(docx)
                titles = re.findall(r'^\[([^\]]+)\]\(.+?\)\{\.compose\}$', manuscript, re.M)
                self.assertEqual([p.text for p in document.paragraphs if p.style.name == 'Heading 1'], titles)
                self.assertEqual(len(document.tables), 1)
                report = json.loads(docx.with_suffix('.build.json').read_text(encoding='utf8'))
                self.assertEqual(report['status'], 'completed')

    def test_design_links_resolve_in_both_languages(self):
        anchors = {}
        for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
            site = DOCS / lang
            principles = (site / 'contributing/design-principles.md').read_text(encoding='utf8')
            anchors[lang] = re.findall(r'^#+ .+ \{#([\w-]+)\}$', principles, re.M)
            self.assertEqual(len(anchors[lang]), len(set(anchors[lang])))
            intro = (site / 'guide/what-is-typeast.md').read_text(encoding='utf8')
            self.assertNotIn('{#design-principles}', intro)
            files = [DOCS.parent / f'CONTRIBUTING{suffix}.md', DOCS.parent / f'README{suffix}.md']
            if lang == 'zh-CN':
                files.append(DOCS.parent / 'AGENTS.md')
            for section in ('guide', 'reference', 'extending'):
                files.extend((site / section).glob('*.md'))
            for path in files:
                text = path.read_text(encoding='utf8')
                for page, fragment in re.findall(r'/(what-is-typeast|design-principles)(?:\.md)?#([\w-]+)', text):
                    if fragment in anchors[lang] or page == 'design-principles':
                        self.assertEqual(page, 'design-principles', path)
                        self.assertIn(fragment, anchors[lang], path)
        self.assertEqual(anchors[''], anchors['zh-CN'])

    def test_quick_start_files_and_workspace_profiles(self):
        for lang, stem in [('', 'Project Specification'), ('zh-CN', '技术规范')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                guide = DOCS / lang / 'guide'
                start = (guide / 'getting-started.md').read_text(encoding='utf8')
                for filename in ('main.md', 'chapters/overview.md'):
                    sample, = snippets(start, rf'markdown \[{re.escape(Path(filename).name)}\]')
                    actual = (root / 'manuscript' / filename).read_text(encoding='utf8')
                    self.assertEqual(sample.rstrip(), actual.rstrip())

                config = (guide / 'workspace-and-config.md').read_text(encoding='utf8')
                profiles = snippets(config.split('{#build-profiles}')[1], 'yaml')[0]
                (root / 'manuscript/defaults.yml').write_text(profiles, encoding='utf8')
                entry = root / 'manuscript/chapters/next-steps.md'
                draft = inspect_pipeline(entry)
                self.assertEqual(draft['profile'], 'draft')
                self.assertEqual(Path(draft['output']), root / 'output/preview/chapters' / f'{stem}.docx')
                self.assertFalse(draft['requires_word'])
                self.assertEqual(draft['queues']['pre-publish'], [])
                for profile, after in [('interactive', 'open-output'), ('pdf', 'export-pdf')]:
                    plan = inspect_pipeline(entry, profile=profile)
                    self.assertTrue(plan['requires_word'])
                    before = ['git-review', 'word-update']
                    if profile == 'interactive':
                        before.append('close-output')
                    self.assertEqual(plan['queues']['pre-publish'], before)
                    self.assertEqual(plan['queues']['post-publish'], [after])
                self.assertFalse((root / 'output').exists())

    def test_namespaced_rules_match_each_note_and_hooks_run_only_when_queued(self):
        for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                rules, = snippets(page.split('{#decorators}')[1].split('\n### ')[0], 'python')
                help_page = files('typeast').joinpath('docs', f'blank-compact{suffix}.md').read_text(encoding='utf8')
                counter, = snippets(help_page, 'python')
                plugin = root / 'src/notes'
                plugin.mkdir(parents=True)
                (plugin / '__init__.py').write_text(
                    rules + '\n' + counter + '\nclass Plugin:\n'
                    '    def __init__(self, root, options): pass\n'
                    '    def install(self, engine):\n'
                    '        engine.register(count_paragraphs, measure_docx, count_spaces)\n', encoding='utf8')
                with (root / 'pyproject.toml').open('a', encoding='utf8') as project:
                    project.write('\n[[tool.typeast.plugins]]\nfactory = "notes::Plugin"\npath = "src"\n')
                entry = root / 'manuscript/main.md'
                entry.write_text('::: note\n一 二\n\nA B\n:::\n\n::: note\nC D\n:::\n', encoding='utf8')
                output = publish(entry)
                report = json.loads(output.with_suffix('.build.json').read_bytes())
                counts = [r['report']['paragraphs'] for r in report['renderer']['transform']
                          if r['identifier'] == 'transform::count-paragraphs']
                self.assertEqual(counts, [2, 1])
                self.assertFalse(report['hooks'].get('post-render'))
                self.assertFalse(report['hooks'].get('post-parse'))

                output = publish(entry, overrides={'build': {'post-parse': ['blank-compact', 'count-spaces'],
                                                            'post-render': ['measure-docx']}})
                report = json.loads(output.with_suffix('.build.json').read_bytes())
                compact, spaces = report['hooks']['post-parse']
                self.assertIn('blank-compact', compact)
                self.assertEqual(spaces['count-spaces']['report']['spaces'], 2)
                measure, = report['hooks']['post-render']
                self.assertEqual(measure['measure-docx']['report']['bytes'], output.stat().st_size)

    def test_extension_guide_is_bundled_and_linked_in_each_language(self):
        import typeast

        points = {typeast.input_provider.__name__, typeast.parser.__name__}
        for group in ('hook', 'renderer'):
            namespace = getattr(typeast, group)
            points.update(f'{group}.{name}' for name in dir(namespace)
                          if not name.startswith('_') and callable(getattr(namespace, name)))
        for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
            with self.subTest(lang=lang):
                docs = files('typeast').joinpath('docs')
                topic = f'extension-points{suffix}.md'
                guide = docs.joinpath(topic).read_text(encoding='utf8')
                self.assertCountEqual(re.findall(r'^\| `@([a-z_.]+)` \|', guide, re.M), points)
                for api in ('engine.register_parameter_check(', 'engine.register_styles(', 'CliOption',
                            'binding=True', '__name__', 'demo_notes.plugin::Plugin', 'detail.signature',
                            'ctx.document(', 'pandoc-api-version', 'invalid_parser_result', 'style_id',
                            'small-caps', 'letter-spacing-pt', 'tab-stops', 'externalData', 'invalid_docx',
                            'docx.margin-cm', 'inside: 3, outside: 1.5',
                            'run.font.no_proof', 'paragraph.paragraph_format.keep_together',
                            'paragraph.style = "Parts"', 'paragraph.style.font.no_proof',
                            'body-row-min-height-cm', 'ctx.resources.add(', 'ctx.defer(', 'ctx.section.mark(', 'ctx.section.export(',
                            'ctx.render_bytes(', '--input filesystem', '--input git::HEAD', '--diff-base',
                            'coverage.executed', 'coverage.planned', '`output`', '`outputs`', '`warnings`'):
                    self.assertIn(api, guide)
                output = docs.joinpath(f'output{suffix}.md').read_text(encoding='utf8')
                for term in ('invalid_post_publish_result', 'result.outputs[1]'):
                    self.assertIn(term, guide)
                    self.assertIn(term, output)
                for link in re.findall(r'\]\(([^)#]+\.md)\)', guide):
                    self.assertTrue(docs.joinpath(link).is_file(), link)
                for name in ('composable-markdown', 'filesystem', 'git-review'):
                    help_text = docs.joinpath(f'{name}{suffix}.md').read_text(encoding='utf8')
                    self.assertIn(f']({topic})', help_text)
                url = f'/{lang}/extending/extension-points' if lang else '/extending/extension-points'
                site = DOCS / lang
                for page in ('contributing/design-principles.md', 'extending/architecture.md',
                             'extending/plugin-tutorial.md', 'extending/renderer.md',
                             'extending/lifecycle-and-hooks.md'):
                    self.assertIn(f']({url})', (site / page).read_text(encoding='utf8'))
                overview = (site / 'builtins/index.md').read_text(encoding='utf8')
                self.assertIn('](../extending/extension-points)', overview)
                architecture = (site / 'extending/architecture.md').read_text(encoding='utf8')
                command, = (line for line in architecture.splitlines() if 'extension-points' in line
                            and line.startswith('python -c '))
                output = subprocess.check_output([sys.executable, '-I', '-X', 'utf8', *shlex.split(command)[1:]],
                                                 encoding='utf8')
                self.assertEqual(output.rstrip(), guide.rstrip())

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for the documentation sync')
    def test_site_sync_routes_help_across_sections_and_retires_only_generated_pages(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            site = root / 'docs'
            script = site / 'scripts/sync-builtins.mjs'
            script.parent.mkdir(parents=True)
            shutil.copyfile(DOCS / 'scripts/sync-builtins.mjs', script)
            shutil.copytree(DOCS.parent / 'src/typeast/docs', root / 'src/typeast/docs')

            # An existing checkout can still contain the guide in the built-ins directory.
            old = Path('builtins/extension-points.md')
            (site / old).parent.mkdir()
            (site / old).write_text('<!-- Auto-synced from src/typeast/docs/extension-points.md. -->\n',
                                    encoding='utf8')
            stale = site / 'public' / old
            stale.parent.mkdir(parents=True)
            stale.write_text('Old export', encoding='utf8')
            tutorial = site / 'extending/plugin-tutorial.md'
            tutorial.parent.mkdir()
            tutorial.write_text('# Authored page\n', encoding='utf8')

            for _ in range(2):
                subprocess.run(['node', str(script)], cwd=root, check=True, stdout=subprocess.PIPE)
                self.assertEqual(tutorial.read_text(encoding='utf8'), '# Authored page\n')
                self.assertFalse(stale.exists())
                for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
                    locale = site / lang
                    self.assertFalse((locale / old).exists())
                    guide = (locale / 'extending/extension-points.md').read_text(encoding='utf8')
                    self.assertIn(f'helpSource: src/typeast/docs/extension-points{suffix}.md', guide)
                    self.assertIn('](../builtins/composable-markdown)', guide)
                    parser = (locale / 'builtins/composable-markdown.md').read_text(encoding='utf8')
                    self.assertIn('](../extending/extension-points)', parser)
                    self.assertRegex(parser, r'\]\(\./compose#[^)]+\)')

    def test_figure_example_separates_snapshot_content_resources_and_word_formatting(self):
        for lang, label in (('en', 'Figure 1'), ('zh-CN', '图 1')):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang)
                guide = DOCS / ('' if lang == 'en' else lang) / 'extending/lifecycle-and-hooks.md'
                section = guide.read_text(encoding='utf8').split('{#choosing-an-extension}')[1].split('\n## ')[0]
                example, = snippets(section, 'markdown')
                entry = root / 'manuscript/main.md'
                entry.write_text(example, encoding='utf8')
                svg = entry.parent / 'assets/flow.svg'
                svg.parent.mkdir(exist_ok=True)
                svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12">'
                               '<rect width="12" height="12" fill="red"/></svg>', encoding='utf8')

                snapshot = parse(entry).to_json()
                doc = ParsedDocument.from_json(snapshot, config=root / 'pyproject.toml')
                link, = nodes(doc['blocks'], 'Link')
                image, = nodes(doc['blocks'], 'Image')
                self.assertEqual(toolkit.plain(link[1]), label)
                self.assertEqual(image[2][0], 'assets/flow.svg')

                data = render_bytes(doc)
                with ZipFile(BytesIO(data)) as package:
                    media, = [n for n in package.namelist() if n.startswith('word/media/')]
                    self.assertTrue(package.read(media).startswith(b'\x89PNG\r\n\x1a\n'))
                first = Document(BytesIO(data)).paragraphs[0]
                self.assertIn(label, first.text)
                self.assertTrue(first.paragraph_format.keep_with_next)
                self.assertEqual(doc.to_json(), snapshot)

    def test_parsed_document_and_cross_phase_hooks_from_site_and_offline_help(self):
        for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                demo, = snippets(page.split('{#restore-parse}')[1].split('\n### ')[0], 'python')
                offline = files('typeast').joinpath('docs', f'composable-markdown{suffix}.md').read_text(encoding='utf8')
                self.assertIn(demo, offline)
                guide = (DOCS / lang / 'extending/lifecycle-and-hooks.md').read_text(encoding='utf8')
                hooks, = (code for code in snippets(guide, 'python') if 'def count_figures(' in code)
                plugin = root / 'src/stats'
                plugin.mkdir(parents=True)
                (plugin / '__init__.py').write_text(
                    hooks + '\nclass Plugin:\n'
                    '    def __init__(self, root, options): pass\n'
                    '    def install(self, engine):\n'
                    '        engine.register(count_figures, report_figures)\n', encoding='utf8')
                with (root / 'pyproject.toml').open('a', encoding='utf8') as project:
                    project.write('\n[[tool.typeast.plugins]]\nfactory = "stats::Plugin"\npath = "src"\n')
                (root / 'manuscript/main.md').write_text(
                    '---\nbuild: {post-parse: [count-figures], pre-render: [report-figures]}\n---\nExample\n',
                    encoding='utf8')
                script = root / 'resume.py'
                script.write_text(demo + """
from io import BytesIO
from docx import Document
assert restored['meta']['figure_count'] == 0
assert pandoc_tree['meta']['figure_count'] == {'t': 'MetaString', 'c': '0'}
assert Document(BytesIO(data)).paragraphs[0].text == 'Example'
""", encoding='utf8')
                run_demo(root, script)
                self.assertFalse((root / 'output').exists())

    def test_pipeline_coverage_and_python_inspection_examples_match_the_starter(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                reference = DOCS / lang / 'reference'
                cli = (reference / 'cli.md').read_text(encoding='utf8').split('{#inspection-diagnostics}')[1]
                coverage = json.loads(snippets(cli, 'json')[0])
                entry = root / 'manuscript/main.md'
                self.assertEqual(inspect_pipeline(entry)['coverage'], coverage)
                final = inspect_pipeline(entry, final=True)
                self.assertEqual(final['coverage']['executed'], coverage['executed'] + coverage['planned'][:3])
                self.assertEqual(final['coverage']['planned'], coverage['planned'][3:])
                api = (reference / 'python-api.md').read_text(encoding='utf8').split('{#inspection-diagnostics}')[1]
                demo = root / 'inspect_example.py'
                demo.write_text(snippets(api, 'python')[0] + f'\nassert plan["coverage"] == {coverage!r}',
                                encoding='utf8')
                run_demo(root, demo)
                self.assertFalse((root / 'output/main.docx').exists())

    def test_pipeline_example_removes_drafts_and_reads_heading_payloads(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                example, = snippets(page.split('{#pipeline-defaults}')[1].split('\n## ')[0], 'python')
                Path(temp, 'note.md').write_text('# Visible\n\n::: draft\n\n## Hidden\n\n:::\n', encoding='utf8')
                verify = (
                    '\nassert len(headers) == 1 and payloads == [headers[0]["c"]]'
                    '\nassert payloads[0][2] == [{"t": "Str", "c": "Visible"}]'
                )
                subprocess.run([sys.executable, '-I', '-c', example + verify], cwd=temp, check=True, timeout=30)

    def test_source_loading_and_query_examples_share_the_same_starter(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                page = (DOCS / lang / 'reference/python-api.md').read_text(encoding='utf8')
                section = page.split('{#source-parameters}')[1].split('{#pipeline-defaults}')[0]
                load, query = snippets(section, 'python')
                self.assertIn('engine.validate_parameters(source)', load)
                result = subprocess.check_output(
                    [sys.executable, '-I', '-c', load + '\n' + query], cwd=root, text=True, timeout=30)
                self.assertIn('False Preview', page)
                first, overview, next_steps = result.splitlines()
                self.assertEqual(first, 'False Preview')
                self.assertIn('chapters/overview.md', overview)
                self.assertIn('chapters/next-steps.md', next_steps)

    def test_warning_examples_keep_fallback_content_and_reset_between_renders(self):
        for lang, suffix in (('', ''), ('zh-CN', '.zh-CN')):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                entry = Path(temp).resolve() / 'note.md'
                entry.write_text('::: {.note}\n\nBody\n\n:::', encoding='utf8')
                help_page = files('typeast').joinpath('docs', f'extension-points{suffix}.md').read_text('utf8')
                for term in ('ctx.warn(', 'ctx.log.warning(', 'event.diagnostic', 'ctx.defer('):
                    self.assertIn(term, help_page)
                page = (DOCS / lang / 'extending/lifecycle-and-hooks.md').read_text(encoding='utf8')
                example, = snippets(page.split('{#callback-warnings}')[1].split('\n### ')[0], 'python')
                scope = {}
                exec(example, scope)
                engine = RenderEngine(scope['note_tone'])
                options = {'params': {'transform': {'note-tone': {'tone': 'missing'}}}}
                with self.assertWarnsRegex(UserWarning, 'unknown_tone'):
                    tree = engine.render(entry, overrides=options)
                warning, = engine.trace.warnings
                self.assertEqual((warning['field'], warning['extension']), ('tone', 'transform::note-tone'))
                self.assertEqual(tree['blocks'][0]['c'][0][1], ['note'])
                self.assertEqual(engine.render(entry)['blocks'][0]['c'][0][1], ['note', 'info'])
                self.assertEqual(engine.trace.warnings, [])

    def test_deferred_examples_distinguish_the_registration_from_the_data_path(self):
        for lang in ('', 'zh-CN'):
            page = (DOCS / lang / 'extending/lifecycle-and-hooks.md').read_text(encoding='utf8')
            examples = snippets(page.split('{#rule-origin}')[1].split('\n## ')[0], 'python')
            self.assertEqual(len(examples), 2)
            for sample, selector, node in zip(examples, ('Cite', ':root'), ('Cite', 'Document')):
                with self.subTest(lang=lang, selector=selector), TemporaryDirectory() as temp:
                    scope = {}
                    exec(sample, scope)
                    book = Path(temp).resolve() / 'book.md'
                    book.write_text('---\nknown: [alpha]\n---\n[Part](chapter.md){.compose}', encoding='utf8')
                    chapter = book.with_name('chapter.md')
                    chapter.write_text('See [@missing].', encoding='utf8')
                    with self.assertRaises(DiagnosticError) as caught:
                        scope['engine'].render(book)
                    error = caught.exception
                    self.assertEqual((error.code, error.path, error.field), ('unknown_citation', str(chapter), 'citationId'))
                    self.assertEqual((error.stage, error.extension), ('defer', 'transform::check_references'))
                    self.assertEqual((error.origin['name'], error.origin['stage']), ('check_references', 'transform'))
                    self.assertEqual((error.origin['selector'], error.origin['node']), (selector, node))
                    chapter.write_text('See [@alpha].', encoding='utf8')
                    scope['engine'].render(book)

    def test_reading_card(self):
        for lang, title, label, name in [('', 'Book club', 'This week', 'Dune'), ('zh-CN', '读书会', '本周共读', '沙丘')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/architecture.md').read_text(encoding='utf8')
                demo = root / 'demo.py'
                demo.write_text(snippets(page, 'python')[0], encoding='utf8')
                run_demo(root, demo)
                doc = Document(root / 'card.docx')
                self.assertEqual(doc.sections[0].header.paragraphs[0].text, title)
                self.assertEqual([p.text for p in doc.paragraphs], [label, name])
                self.assertTrue(all(p.runs[0].bold for p in doc.paragraphs))
                self.assertEqual(str(doc.paragraphs[0].runs[0].font.color.rgb), '174B67')

    def test_reuse_a_chapter_inline_and_in_its_own_section(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                source = root / 'manuscript/main.md'
                chapter = source.with_name('chapter.md')
                chapter.write_text('---\nclasses: [chapter]\n---\nContent', encoding='utf8')
                page = (DOCS / lang / 'extending/renderer.md').read_text(encoding='utf8')
                example = snippets(page.split('{#chapter-reuse}')[1], 'markdown')[0]
                source.write_text(example, encoding='utf8')

                self.assertEqual(len(Document(publish(chapter)).sections), 1)
                plan = inspect_pipeline(source, final=True, explain='Div.chapter')
                self.assertEqual(len(plan['explain']), 2)
                self.assertEqual([s['transform'] for s in plan['sections']], ['transform::section'])
                doc = Document(publish(source))
                self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.NEW_PAGE])
                self.assertEqual([p.text for p in doc.paragraphs].count('Content'), 2)

                source.write_text(example.split(':::')[0] + 'Closing paragraph.', encoding='utf8')
                inline = Document(publish(source))
                self.assertEqual(len(inline.sections), 1)
                self.assertEqual(len(inline.paragraphs), 3)
                self.assertEqual(inline.paragraphs[1].text, 'Content')

    def test_chapter_data_hook_and_closest_example_in_both_languages(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                guide = (DOCS / lang / 'extending/lifecycle-and-hooks.md').read_text(encoding='utf8')
                hook, = snippets(guide.split('{#snapshot-dependencies}')[1].split('\n## ')[0], 'python')
                plugin = root / 'src/chart_data'
                plugin.mkdir(parents=True)
                (plugin / '__init__.py').write_text(
                    hook + '\nclass Plugin:\n'
                    '    def __init__(self, root, options): pass\n'
                    '    def install(self, engine): engine.register(chapter_data)\n', encoding='utf8')
                config = root / 'pyproject.toml'
                with config.open('a', encoding='utf8') as project:
                    project.write('\n[[tool.typeast.plugins]]\nfactory = "chart_data::Plugin"\npath = "src"\n')
                entry = root / 'manuscript/main.md'
                entry.write_text('---\nbuild: {post-parse: [chapter-data]}\n---\n[Intro](chapters/intro.md){.compose}',
                                 encoding='utf8')
                part = entry.parent / 'chapters/intro.md'
                part.write_text('---\nclasses: [chapter]\ndata_file: values.csv\n---\n[Table](table.html)', encoding='utf8')
                data = part.with_name('values.csv')
                data.write_bytes(b'1,2')
                raw = parse(entry).to_json()
                self.assertEqual(json.loads(raw)['typeast']['dependencies'], ['manuscript/chapters/values.csv'])
                doc = ParsedDocument.from_json(raw, config=config)
                link, = read_source(entry, doc).select('Link')
                chapter = link.closest('Div.chapter')
                self.assertEqual((chapter.path, chapter.meta['data_file']), (part.resolve(), data.name))
                data.write_bytes(b'3,4')
                with self.assertWarnsRegex(UserWarning, 'resource_changed'):
                    render_bytes(doc)

    def test_post_parse_image_example_keeps_the_selected_revision_portable(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                guide = (DOCS / lang / 'extending/lifecycle-and-hooks.md').read_text(encoding='utf8')
                example, = snippets(guide.split('{#resource-paths}')[1].split('\n## ')[0], 'python')
                plugin = root / 'src/print_assets'
                plugin.mkdir(parents=True)
                (plugin / '__init__.py').write_text(
                    example + '\nclass Plugin:\n'
                    '    def __init__(self, root, options): pass\n'
                    '    def install(self, engine): engine.register(print_image)\n', encoding='utf8')
                config = root / 'pyproject.toml'
                with config.open('a', encoding='utf8') as project:
                    project.write('\n[[tool.typeast.plugins]]\nfactory = "print_assets::Plugin"\npath = "src"\n')
                entry = root / 'manuscript/main.md'
                entry.write_text('---\nbuild: {post-parse: [print-image]}\n---\n![Plot](figures/preview.png)\n',
                                 encoding='utf8')
                figures = entry.parent / 'figures'
                figures.mkdir(exist_ok=True)
                Image.new('RGB', (8, 8), 'red').save(figures / 'preview.png')
                Image.new('RGB', (8, 8), 'blue').save(figures / 'print.png')
                original = (figures / 'print.png').read_bytes()
                git(root, 'init', '-q')
                git(root, 'add', 'pyproject.toml', 'src', 'manuscript')
                git(root, '-c', 'user.name=Guide Test', '-c', 'user.email=guide@example.invalid',
                    '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Print edition')
                (figures / 'print.png').unlink()

                self.assertEqual(next(nodes(parse(entry), 'Image'))[2][0], 'figures/preview.png')
                saved = parse(entry, input='git::HEAD').to_json()
                self.assertEqual(json.loads(saved)['typeast']['absolute_resources'], {})
                restored = ParsedDocument.from_json(saved, config=config)
                self.assertEqual(next(nodes(restored, 'Image'))[2][0], 'figures/print.png')
                with ZipFile(BytesIO(render_bytes(restored))) as docx:
                    media = [docx.read(name) for name in docx.namelist() if name.startswith('word/media/')]
                    self.assertIn(original, media)

    def test_documented_input_provider_can_open_a_target_and_a_reference(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                page = (DOCS / lang / 'extending/metadata-and-cli.md').read_text(encoding='utf8')
                section = page.split('{#input-providers}')[1].split('\n## ')[0]
                declaration, = snippets(section, 'toml')
                plugin, = snippets(section, 'python')
                module = root / 'src/edition_plugin/__init__.py'
                module.parent.mkdir(parents=True)
                module.write_text(plugin, encoding='utf8')
                approved = root / 'editions/approved'
                (approved / 'manuscript').mkdir(parents=True)
                config = '[tool.typeast]\nsource-root = "manuscript"\noutput-dir = "output"\n' + declaration
                for folder in (root, approved):
                    (folder / 'pyproject.toml').write_text(config, encoding='utf8')
                entry = root / 'manuscript/main.md'
                entry.write_text('---\nbuild: {pre-publish: [measure-edition]}\n---\nWorking copy\n',
                                 encoding='utf8')
                (approved / 'manuscript/main.md').write_text('Approved edition\n', encoding='utf8')

                parsed = parse(entry, input='edition::approved')
                self.assertEqual((parsed.provider, parsed.identity, parsed.selector),
                                 ('edition', 'approved', 'approved'))
                saved = ParsedDocument.from_json(parsed.to_json(), config=root / 'pyproject.toml')
                self.assertEqual(Document(BytesIO(render_bytes(saved))).paragraphs[-1].text, 'Approved edition')
                result = publish(entry)
                self.assertEqual(Document(result).paragraphs[-1].text, 'Working copy')
                report = json.loads(result.with_suffix('.build.json').read_bytes())
                step, = report['hooks']['pre-publish']
                self.assertGreater(step['measure-edition']['report']['previous_bytes'], 0)
                self.assertFalse((approved / 'output').exists())

    def test_git_review_examples_and_baseline_diagnostic(self):
        for lang, help_file in [('', 'git-review.md'), ('zh-CN', 'git-review.zh-CN.md')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = init_workspace('.', output_dir=temp, lang=lang or 'en')
                guide = files('typeast').joinpath('docs', help_file).read_text(encoding='utf8')
                entry = root / 'manuscript/layout.md'
                config = snippets(guide, 'yaml')[0]
                entry.write_text(f'---\n{config}---\n\n[Chapter](body.md){{.compose}}\n', encoding='utf8')
                body = entry.with_name('body.md')
                # The CLI example explicitly schedules review for an entry with no queue.
                entry.with_name('main.md').write_text('[Chapter](body.md){.compose}\n', encoding='utf8')
                git(root, 'init', '-q')

                def commit(classes, count):
                    body.write_text(f'---\nclasses: {classes}\n---\n\nSamples: {count}\n', encoding='utf8')
                    git(root, 'add', 'pyproject.toml', 'manuscript')
                    git(root, '-c', 'user.name=Guide Test', '-c', 'user.email=guide@example.invalid',
                        '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Sample chapter')
                    return git(root, 'rev-parse', 'HEAD').decode().strip()

                invalid = commit('chapter', 3)
                base = commit('[chapter]', 3)
                target = commit('[chapter]', 5)
                body.write_text('Uncommitted edit', encoding='utf8')
                command, = (line for line in guide.splitlines() if line.startswith('typeast render '))
                subprocess.run([sys.executable, '-I', '-m', *shlex.split(command)], cwd=entry.parent,
                               check=True, capture_output=True, timeout=60)
                draft = root / 'output/intermediate/layout.docx'
                self.assertIn('Samples: 5', [p.text for p in Document(draft).paragraphs])
                self.assertFalse((root / 'output/layout.build.json').exists())
                self.assertEqual(body.read_text(encoding='utf8'), 'Uncommitted edit')
                demo = root / 'review.py'
                demo.write_text(snippets(guide, 'python')[0], encoding='utf8')
                run_demo(entry.parent, demo)
                output = root / 'output/layout.docx'
                marked = Document(output)._element.xpath('.//w:r[w:rPr/w:highlight]/w:t/text()')
                self.assertEqual(''.join(marked), '5')
                with ZipFile(output) as package:
                    comment, = ET.fromstring(package.read('word/comments.xml'))
                    self.assertEqual(list(comment.itertext())[-1], '3')
                report = json.loads(output.with_suffix('.build.json').read_bytes())
                hook, = report['hooks']['pre-publish']
                review = hook['git-review']['report']
                self.assertEqual((review['base_commit'], review['target_commit']), (base, target))
                self.assertEqual(review['changed_paragraphs'], 1)

                options = (DOCS / lang / 'extending/metadata-and-cli.md').read_text(encoding='utf8')
                command, = (line for line in options.splitlines()
                            if line.startswith('typeast publish ') and '--diff-base' in line)
                subprocess.run([sys.executable, '-I', '-m', *shlex.split(command)], cwd=root, check=True,
                               capture_output=True, timeout=60)
                result = json.loads((root / 'output/main.build.json').read_bytes())
                compared, = result['hooks']['pre-publish']
                data = compared['git-review']['report']
                self.assertEqual((data['base_commit'], data['target_commit']), (base, target))
                self.assertEqual(data['changed_paragraphs'], 1)

                page = (DOCS / lang / 'reference/build-report.md').read_text(encoding='utf8')
                expected = json.loads(snippets(page.split('{#input-diagnostics}')[1], 'json')[0])
                expected['input']['identity'] = invalid
                with self.assertRaises(DiagnosticError) as caught:
                    publish(entry, input='git::HEAD', overrides={'params': {'hook': {'git-review': {'base': 'HEAD~2'}}}})
                actual = caught.exception.as_dict()
                self.assertEqual({key: actual[key] for key in expected}, expected)

    def test_note_state_and_final_selection(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/renderer.md').read_text(encoding='utf8')
                source = root / 'main.md'
                source.write_text(snippets(page, 'markdown')[0], encoding='utf8')
                package = root / 'src/note_state'
                package.mkdir(parents=True)
                rules = snippets(page.split('{#node-lifetime}')[1], 'python')[0]
                factory = ('\nclass Plugin:\n'
                           '    def __init__(self, root, options): pass\n'
                           '    def install(self, engine): engine.register(count_paragraphs, report_count)\n')
                (package / '__init__.py').write_text(rules + factory, encoding='utf8')
                (root / 'pyproject.toml').write_text(
                    '[tool.typeast]\nplugins = [{factory = "note_state::Plugin", path = "src"}]\n', encoding='utf8')
                plan = inspect_pipeline(source, final=True, explain='Div.note')
                before, = plan['explain_post_parse']
                after, = plan['explain']
                self.assertNotIn('counted', before['classes'])
                self.assertIn('counted', after['classes'])
                self.assertEqual(after['post_parse_index'], before['index'])
                self.assertFalse(Path(plan['output']).exists())
                report = json.loads(publish(source).with_suffix('.build.json').read_text(encoding='utf8'))
                definitions = report['renderer']['definitions']
                call, = [r for r in report['renderer']['write']
                         if definitions[r['identifier']]['selector'] == 'Div.note.counted']
                self.assertEqual(call['report'], {'paragraphs': 1})

    def test_plugin_from_scratch(self):
        for lang, title in [('', 'Editorial digest'), ('zh-CN', '发布简报')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/plugin-tutorial.md').read_text(encoding='utf8')
                plugin = root / 'src/demo_notes'
                (plugin / 'presets').mkdir(parents=True)
                source = root / 'manuscript'
                (source / 'chapters').mkdir(parents=True)
                (root / 'pyproject.toml').write_text('\n'.join(snippets(page, 'toml')), encoding='utf8')
                rules, register, verify, more, install = snippets(page, 'python')
                checklist, intro, entry = snippets(page, 'markdown')
                (source / 'chapters/checklist.md').write_text(checklist, encoding='utf8')
                (plugin / 'handlers.py').write_text(rules, encoding='utf8')
                (plugin / '__init__.py').write_text(register, encoding='utf8')
                (root / 'verify_demo.py').write_text(verify, encoding='utf8')
                run_demo(root, root / 'verify_demo.py')

                # Complete part two before importing the plugin in this process.
                register = re.sub(r'    def install.*?\n\n', install + '\n', register, count=1, flags=re.S)
                (plugin / '__init__.py').write_text(register, encoding='utf8')
                (plugin / 'handlers.py').write_text(rules + '\n' + more, encoding='utf8')
                (plugin / 'presets/digest.yml').write_text(snippets(page, 'yaml')[0], encoding='utf8')
                (source / 'chapters/intro.md').write_text(intro, encoding='utf8')
                main = source / 'main.md'
                main.write_text(entry, encoding='utf8')
                plan = inspect_pipeline(main, explain='.guide-note > Para')
                self.assertEqual(len(plan['explain']), 2)
                doc = Document(publish(main))
                self.assertEqual(doc.sections[0].header.paragraphs[0].text, title)
                self.assertEqual(sum(p.paragraph_format.left_indent is not None and
                                     p.paragraph_format.left_indent.pt == 12 for p in doc.paragraphs), 2)
