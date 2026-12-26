"""Synthetic content only: DOCX review and isolated Git snapshot builds."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree as ET

from typeast.builtins.hooks.docx_diff import compare_docx, NS
from typeast.workspace import publish
from typeast.workspace.review import snapshot, git


def review_report(report):
    return next((step['git-review']['report'] for step in report['hooks'].get('pre-publish', [])
                 if 'git-review' in step), {})


def data(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def document(*paragraphs):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    return doc


def parts(value):
    with ZipFile(BytesIO(value)) as archive:
        return {name: ET.fromstring(archive.read(name)) for name in
                ('word/document.xml', 'word/comments.xml', 'word/_rels/document.xml.rels', '[Content_Types].xml')
                if name in archive.namelist()}


def marked(root):
    return ''.join(root.xpath('.//w:r[w:rPr/w:highlight[@w:val="yellow"]]/w:t/text()', namespaces=NS))


class ReviewTests(unittest.TestCase):
    def compare(self, old, new):
        result, counts = compare_docx(data(old), data(new), base_label='abc123')
        return parts(result), counts

    def test_chinese_replacement_and_deletion_comment_links(self):
        trees, counts = self.compare(document('方法采用旧模型进行分类。'), document('方法采用新模型进行分类。'))
        self.assertEqual(marked(trees['word/document.xml']), '新')
        self.assertEqual(counts['highlighted_characters'], 1)
        self.assertEqual(counts['deleted_characters'], 1)
        comments = trees['word/comments.xml']
        self.assertIn('旧', ''.join(comments.itertext()))
        for tag in ('commentRangeStart', 'commentRangeEnd', 'commentReference'):
            self.assertEqual(trees['word/document.xml'].xpath('.//w:' + tag + '/@w:id', namespaces=NS), ['0'])
        self.assertTrue(any(r.get('Target') == 'comments.xml' for r in trees['word/_rels/document.xml.rels']))
        self.assertTrue(any(r.get('PartName') == '/word/comments.xml' for r in trees['[Content_Types].xml']))

    def test_inserted_paragraph_does_not_shift_modified_paragraph(self):
        trees, counts = self.compare(document('保留开头', '方法采用旧模型。', '保留结尾'),
                                     document('保留开头', '这里插入全新一段。', '方法采用新模型。', '保留结尾'))
        self.assertEqual(marked(trees['word/document.xml']), '这里插入全新一段。新')
        self.assertEqual(counts['deleted_characters'], 1)

    def test_optional_relationship_part_can_be_absent(self):
        def without_relationships(value):
            output = BytesIO()
            with ZipFile(BytesIO(value)) as source, ZipFile(output, 'w') as target:
                for name in source.namelist():
                    if name != 'word/_rels/document.xml.rels':
                        target.writestr(name, source.read(name))
            return output.getvalue()
        before = without_relationships(data(document('旧内容')))
        after = without_relationships(data(document('新内容')))
        unchanged, counts = compare_docx(before, before)
        self.assertEqual(unchanged, before)
        self.assertEqual(counts['comments'], 0)
        changed, counts = compare_docx(before, after)
        trees = parts(changed)
        self.assertEqual(marked(trees['word/document.xml']), '新')
        self.assertTrue(any(r.get('Target') == 'comments.xml' for r in trees['word/_rels/document.xml.rels']))

    def test_unchanged_and_format_only_return_exact_target_bytes(self):
        before, after = document('格式变化不标记'), document('格式变化不标记')
        after.paragraphs[0].runs[0].bold = True
        value = data(after)
        result, counts = compare_docx(data(before), value)
        self.assertEqual(result, value)
        self.assertEqual(counts['changed_paragraphs'], 0)

    def test_deleted_last_paragraph_and_entire_document_have_valid_anchors(self):
        for target in (document('保留'), document()):
            with self.subTest(empty=not target.paragraphs):
                trees, counts = self.compare(document('保留', '删除整段'), target)
                self.assertGreater(counts['comments'], 0)
                self.assertIn('删除整段', ''.join(trees['word/comments.xml'].itertext()))
                self.assertEqual(marked(trees['word/document.xml']), '')
                self.assertTrue(trees['word/document.xml'].xpath('.//w:p/w:commentRangeStart', namespaces=NS))

    def test_split_runs_preserve_bold_hyperlinks_and_fields(self):
        def make(text):
            doc = document()
            p = doc.add_paragraph()
            link = OxmlElement('w:hyperlink')
            link.set(qn('w:anchor'), 'stable')
            run = OxmlElement('w:r')
            props = OxmlElement('w:rPr')
            props.append(OxmlElement('w:b'))
            run.append(props)
            for tag, content in (('fldChar', 'begin'), ('instrText', ' REF stable '),
                                 ('fldChar', 'separate'), ('t', text), ('fldChar', 'end')):
                node = OxmlElement('w:' + tag)
                if tag == 'fldChar':
                    node.set(qn('w:fldCharType'), content)
                else:
                    node.text = content
                run.append(node)
            link.append(run)
            p._p.append(link)
            return doc
        trees, _ = self.compare(make('链接旧文字'), make('链接新文字'))
        root = trees['word/document.xml']
        self.assertEqual(marked(root), '新')
        self.assertEqual(root.xpath('.//w:hyperlink/@w:anchor', namespaces=NS), ['stable'])
        self.assertEqual(root.xpath('.//w:fldChar/@w:fldCharType', namespaces=NS), ['begin', 'separate', 'end'])
        self.assertEqual(root.xpath('.//w:instrText/text()', namespaces=NS), [' REF stable '])
        self.assertTrue(root.xpath('.//w:r[w:rPr/w:highlight]/w:rPr/w:b', namespaces=NS))

    def test_table_cell_change_preserves_table_and_marks_only_cell(self):
        def make(text):
            doc = document('表格')
            table = doc.add_table(rows=2, cols=2)
            for cell, value in zip((c for r in table.rows for c in r.cells), ('列一', '列二', '样例', text)):
                cell.text = value
            return doc
        trees, _ = self.compare(make('10'), make('12'))
        self.assertEqual(marked(trees['word/document.xml']), '2')
        self.assertEqual(len(trees['word/document.xml'].xpath('.//w:tbl', namespaces=NS)), 1)

    def test_existing_comments_preserved_and_ids_do_not_collide(self):
        first, _ = compare_docx(data(document('原文')), data(document('替换')))
        second, counts = compare_docx(data(document('不同内容')), first)
        tree = parts(second)
        ids = tree['word/comments.xml'].xpath('./w:comment/@w:id', namespaces=NS)
        self.assertEqual(ids, ['0', '1'])
        self.assertEqual(counts['comments'], 1)

    def test_same_image_relocated_does_not_change_but_resizing_does(self):
        from PIL import Image
        image = BytesIO()
        Image.new('RGB', (48, 24), 'blue').save(image, format='PNG')

        def make(width):
            doc = document('图片')
            doc.add_picture(image, width=Inches(width))
            return doc
        _, counts = self.compare(make(1), make(1))
        self.assertEqual(counts['changed_paragraphs'], 0)
        trees, counts = self.compare(make(1), make(2))
        self.assertEqual(counts['highlighted_objects'], 1)
        self.assertIn('图片或绘图', ''.join(trees['word/comments.xml'].itertext()))

    def test_formula_change_is_an_atomic_commented_object(self):
        def make(text):
            doc = document()
            math = ET.fromstring('<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
                                 '<m:r><m:t>' + text + '</m:t></m:r></m:oMath>')
            doc.add_paragraph()._p.append(math)
            return doc
        trees, counts = self.compare(make('x=1'), make('x=2'))
        self.assertEqual(counts['highlighted_objects'], 1)
        self.assertIn('x=1', ''.join(trees['word/comments.xml'].itertext()))
        self.assertIn('x=2', ''.join(trees['word/comments.xml'].itertext()))


class GitReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='typeast-review-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        git(self.root, 'init', '-q')
        git(self.root, 'config', 'user.name', 'Synthetic Test')
        git(self.root, 'config', 'user.email', 'synthetic@example.invalid')
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     'output-dir = "output"\n'
                                     'defaults = "defaults.yml"\n')
        self.write('defaults.yml', 'build: {pre-publish: [git-review]}\nprofiles: {draft: {build: {pre-publish: [], output-subdir: preview}}}\n')
        self.write('.gitignore', 'output/\n.typeast/locks/\n')
        self.source = self.write('manuscripts/layout.md', '[正文](body.md){.compose}\n')
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用旧模型。\n\n这一段将被删除。\n')
        self.base = self.commit()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def commit(self):
        git(self.root, 'add', '.')
        git(self.root, 'commit', '-qm', 'Synthetic fixture')
        return git(self.root, 'rev-parse', 'HEAD').decode().strip()

    def test_review_uses_only_current_local_plugin_code_and_historical_options(self):
        config = self.root / 'pyproject.toml'
        original = config.read_text(encoding='utf-8')
        settings = original + ('[[tool.typeast.plugins]]\nfactory = "fixture::Plugin"\npath = "src"\n'
                               '[tool.typeast.plugins.options]\n')
        self.write('pyproject.toml', settings + 'label = "base"\n')
        package = 'src/fixture/__init__.py'
        self.write(package, 'raise AssertionError("executed historical code")\n')
        base = self.commit()
        self.write('pyproject.toml', settings + 'label = "target"\n')
        self.write('manuscripts/body.md', '# Updated\n')
        target = self.commit()
        self.write(package, 'from pathlib import Path\n'
                            'def Plugin(root, options):\n'
                            '    Path(__file__).with_name(options["label"]).touch()\n')
        self.assertTrue(publish(self.source, diff_base=base, diff_target=target).is_file())
        for label in ('base', 'target'):
            self.assertTrue((self.root / 'src/fixture' / label).is_file())
        self.write('pyproject.toml', original)
        with self.assertRaisesRegex(ValueError, 'Local plugin is not enabled'):
            publish(self.source, diff_base=base, diff_target=target)

    def test_review_requires_a_toml_workspace_in_each_revision(self):
        project = self.root / 'pyproject.toml'
        current = project.read_text(encoding='utf-8')
        project.unlink()
        self.write('workspace.yml', 'source-root: manuscripts\ndefaults: defaults.yml\n')
        yaml_only = self.commit()
        self.write('pyproject.toml', '[project]\nname = "library"\n')
        no_table = self.commit()

        # The working tree has migrated, but HEAD still has only packaging metadata.
        project.write_text(current, encoding='utf-8')
        (self.root / 'workspace.yml').unlink()
        output = self.write('output/keep.docx', 'existing output')
        with self.assertRaisesRegex(ValueError, r'Git review base: Missing \[tool\.typeast\]'):
            publish(self.source, output=output)
        for revision, reason in [(yaml_only, 'file not found'), (no_table, r'Missing \[tool\.typeast\]')]:
            for side, base, target in [('base', revision, self.base), ('target', self.base, revision)]:
                with self.subTest(side=side, revision=revision):
                    with self.assertRaisesRegex(ValueError, rf'pyproject\.toml: Git review {side}: .*{reason}'):
                        publish(self.source, output=output, diff_base=base, diff_target=target)
                    self.assertEqual(output.read_text(encoding='utf-8'), 'existing output')
        self.assertTrue(publish(self.source, diff_base=None).is_file())

    def test_snapshots_use_their_own_toml_and_defaults_at_the_selected_path(self):
        self.write('workspace.yml', 'this: [is not valid YAML')
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "manuscripts"\n'
                                     'output-dir = "edition"\ndefaults = "edition.yml"\n')
        self.write('edition.yml', 'build: {pre-publish: [git-review], output-filename: book}\n')
        self.write('manuscripts/body.md', 'Second edition')
        second = self.commit()
        for base, target, path in [(self.base, second, 'edition/book.docx'),
                                   (second, self.base, 'output/layout.docx')]:
            with self.subTest(target=target):
                result = publish(self.source, diff_base=base, diff_target=target)
                self.assertEqual(result, self.root.resolve() / path)
                self.assertTrue(marked(parts(result.read_bytes())['word/document.xml']))

        custom = self.write('custom.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n')
        with self.assertRaisesRegex(ValueError, r'custom\.toml: Git review base: .*file not found'):
            publish(self.source, config=custom, diff_base=self.base)

    def test_historical_toml_uses_current_syntax_and_validation(self):
        self.write('workspace.yml', 'source-root: manuscripts\ndefaults: defaults.yml\n')
        for text, reason in [('[tool.typeast\n', 'Invalid TOML'),
                             ('[tool.typeast]\nsource-root = false\n', 'source-root'),
                             ('[tool.typeast]\nvalidator = "demo:verify"\n', 'module::callable'),
                             ('[[tool.typeast.plugins]]\nfactory = "demo:plugin"\n', 'module::callable')]:
            with self.subTest(text=text):
                self.write('pyproject.toml', text)
                revision = self.commit()
                self.write('pyproject.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n')
                with self.assertRaisesRegex(ValueError, f'Git review target: .*{reason}'):
                    publish(self.source, diff_base=self.base, diff_target=revision)
        with self.assertRaisesRegex(ValueError, 'TOML'):
            publish(self.source, config=self.root / 'workspace.yml', diff_base=self.base)

    def test_moving_legacy_svg_conversion_to_entry_does_not_mark_images(self):
        self.write('manuscripts/image.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
        self.write('manuscripts/body.md', '---\nbuild: {pre-render: [svg-rasterize]}\n---\n![Image](image.svg)\n')
        self.commit()
        self.write('defaults.yml', 'build: {pre-render: [svg-rasterize], pre-publish: [git-review]}\n')
        result = publish(self.source, diff_base='HEAD')
        review = review_report(json.loads(result.with_suffix('.build.json').read_text(encoding='utf-8')))
        self.assertEqual(review['highlighted_objects'], 0)
        self.assertEqual(review['changed_paragraphs'], 0)

    def test_working_tree_with_staged_and_untracked_files_is_unchanged(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n\n新增一段。\n')
        git(self.root, 'add', 'manuscripts/body.md')
        self.write('untracked.txt', 'preserve me')
        self.write('defaults.yml', 'build: {pre-publish: [git-review], post-publish: [open-output]}\n')
        status = git(self.root, 'status', '--porcelain=v1')
        index = git(self.root, 'diff', '--cached')
        head = git(self.root, 'rev-parse', 'HEAD')
        with patch('typeast.workspace.open_output.open_path') as opener:
            result = publish(self.source, diff_base='HEAD')
        opener.assert_called_once_with(result)
        self.assertEqual(result.name, 'layout.docx')
        tree = parts(result.read_bytes())
        self.assertIn('新', marked(tree['word/document.xml']))
        self.assertIn('这一段将被删除。', ''.join(tree['word/comments.xml'].itertext()))
        report = review_report(json.loads(result.with_suffix('.build.json').read_text(encoding='utf-8')))
        self.assertEqual(report['base_commit'], self.base)
        self.assertEqual(report['target'], 'working-tree')
        self.assertIsNone(report['target_commit'])
        self.assertEqual(git(self.root, 'status', '--porcelain=v1'), status)
        self.assertEqual(git(self.root, 'diff', '--cached'), index)
        self.assertEqual(git(self.root, 'rev-parse', 'HEAD'), head)

    def test_target_links_do_not_point_into_temporary_snapshot(self):
        self.write('manuscripts/body.md', '[File](manual.txt)')
        self.write('manuscripts/manual.txt', 'Sample')
        target = self.commit()
        output = publish(self.source, diff_base=self.base, diff_target=target)
        self.assertEqual(len(list((self.root / '.typeast' / 'locks').glob('*.lock'))), 1)
        rels = parts(output.read_bytes())['word/_rels/document.xml.rels']
        self.assertIn('../manuscripts/manual.txt', [r.get('Target') for r in rels])

    def test_review_uses_explicit_source_even_when_snapshot_has_an_entry_setting(self):
        project = self.root / 'pyproject.toml'
        current = project.read_text(encoding='utf-8')
        self.write('pyproject.toml', current + 'entry = "manuscripts/body.md"\n')
        self.write('manuscripts/body.md', 'Revised text\n')
        target = self.commit()
        self.write('pyproject.toml', current)
        result = publish(self.source, config=project, diff_base=self.base, diff_target=target)
        self.assertEqual(result, self.root / 'output/layout.docx')
        self.assertIn('Revised text', [p.text for p in Document(result).paragraphs])

    def test_two_commits_ignore_later_working_edits_and_cli_works(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        target = self.commit()
        self.write('manuscripts/body.md', '不应出现在提交对比中')
        result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                 '--diff-base', self.base, '--diff-target', target, '--quiet'],
                                cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / 'output/layout.docx'
        text = '\n'.join(p.text for p in Document(output).paragraphs)
        self.assertIn('方法采用新模型。', text)
        self.assertNotIn('不应出现', text)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(review_report(report)['target_commit'], target)

    def test_cli_strike_mode_and_report(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                 '--diff-deletions', 'strike', '--quiet'],
                                cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / 'output/layout.docx'
        trees = parts(output.read_bytes())
        self.assertTrue(trees['word/document.xml'].xpath('.//w:strike', namespaces=NS))
        self.assertEqual(len(trees.get('word/comments.xml', [])), 0)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(review_report(report)['deletions'], 'strike')
        self.assertEqual(review_report(report)['base_commit'], self.base)

    def test_other_cli_review_options_default_base_to_head(self):
        for options in ([], ['--diff-deletions', 'comments'], ['--diff-target', 'HEAD'], ['--diff-base', 'HEAD']):
            with self.subTest(options=options):
                result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                         *options, '--quiet'], cwd=self.root,
                                        capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(result.returncode, 0, result.stderr)
                output = self.root / 'output/layout.docx'
                review = review_report(json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8')))
                self.assertEqual(review['base_commit'], self.base)
                self.assertEqual(review['deletions'], 'comments')

    def test_api_and_cli_builds_default_to_head(self):
        for options in ({'diff_deletions': 'comments'}, {'diff_deletions': 'strike'}, {'diff_target': 'HEAD'}):
            with self.subTest(options=options):
                output = publish(self.source, **options)
                review = review_report(json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8')))
                self.assertEqual(review['base_commit'], self.base)
        result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                 '--quiet'], cwd=self.root,
                                capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / 'output/layout.docx'
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(review_report(report)['base_commit'], self.base)

    def test_invalid_cli_review_arguments_are_rejected(self):
        output = self.root / 'output/layout.docx'
        for command, options in (
            ('build-diff', []),
            ('publish', ['--diff-base']),
            ('publish', ['--no-diff', '--diff-base', 'HEAD']),
            ('publish', ['--no-diff', '--diff-target', 'HEAD']),
            ('publish', ['--no-diff', '--diff-deletions', 'comments']),
        ):
            with self.subTest(command=command, options=options):
                result = subprocess.run([sys.executable, '-m', 'typeast', command, str(self.source),
                                         *options, '--profile', 'draft'], cwd=self.root,
                                        capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(output.exists())

    def test_automatic_review_skips_legacy_baseline_and_explicit_review_fails(self):
        current = self.source.read_text(encoding='utf-8')
        self.source.write_text('---\npostprocess: [git-review]\n---\n' + current,
                               encoding='utf-8')
        baseline = self.commit()
        self.source.write_text(current, encoding='utf-8')
        self.write('manuscripts/body.md', '当前内容。\n')
        events = []

        output = publish(self.source, progress=events.append)
        self.assertIn('当前内容。', [p.text for p in Document(output).paragraphs])
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(review_report(report)['skipped'], 'legacy-configuration')
        self.assertEqual(review_report(report)['base_commit'], baseline)
        self.assertTrue(any(event.startswith('[pre-publish git-review] INFO: Git review skipped:') for event in events))

        before = output.read_bytes()
        with self.assertRaisesRegex(ValueError, 'move top-level postprocess to build.post-render'):
            publish(self.source, diff_base=baseline)
        self.assertEqual(output.read_bytes(), before)

    def test_git_baseline_accepts_previous_nested_queue_syntax(self):
        defaults = self.root / 'defaults.yml'
        current = defaults.read_text(encoding='utf-8')
        defaults.write_text(current.replace('pre-publish:', 'postprocess:'), encoding='utf-8')
        self.source.write_text('---\nbuild: {preprocess: [blank-compact]}\n---\n'
                               '[正文](body.md){.compose}\n', encoding='utf-8')
        baseline = self.commit()
        defaults.write_text(current, encoding='utf-8')
        self.source.write_text('---\nbuild: {post-parse: [blank-compact]}\n---\n'
                               '[正文](body.md){.compose}\n', encoding='utf-8')
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        output = publish(self.source, diff_base=baseline)
        self.assertIn('新', marked(parts(output.read_bytes())['word/document.xml']))

    def test_previous_combined_queue_migrates_on_both_historical_sides(self):
        self.write('defaults.yml', 'build: {post-render: [git-review, word-update]}\n')
        baseline = self.commit()
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        target = self.commit()
        self.write('defaults.yml', 'build: {pre-publish: [git-review, word-update]}\n')

        with patch('typeast.workspace.word.update_with_word',
                   side_effect=lambda data, **kwargs: (data, {'status': 'passed'})) as word:
            output = publish(self.source, diff_base=baseline, diff_target=target)
        word.assert_called_once()
        self.assertIn('新', marked(parts(output.read_bytes())['word/document.xml']))

    def test_comparison_uses_baseline_defaults_if_profile_only_exists_in_target(self):
        self.write('defaults.yml', 'build: {pre-publish: [git-review]}\n'
                                   'profiles: {interactive: {build: {output-subdir: interactive}}}\n')
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        events = []
        output = publish(self.source, diff_base=self.base, profile='interactive', progress=events.append)
        self.assertEqual(output.parent, self.root.resolve() / 'output/interactive')
        self.assertIn('新', marked(parts(output.read_bytes())['word/document.xml']))
        self.assertTrue(any("Historical entry has no profile 'interactive'" in event for event in events))

    def test_target_passes_default_profile_and_overrides_to_git_baseline(self):
        from typeast.workspace import render_bytes

        self.write('defaults.yml', 'build: {pre-publish: [git-review]}\nprofiles: {audit: {}}\n')
        baseline = self.commit()
        self.write('manuscripts/layout.md', '---\nbuild: {profile: audit}\n---\nChanged.\n')
        for options in ({}, {'diff_base': baseline}):
            with self.subTest(options=options), patch('typeast.workspace.pipeline.render_bytes',
                                                     wraps=render_bytes) as builds:
                output = publish(self.source, overrides={'title': 'Example'}, **options)
                self.assertTrue(output.is_file())
                builds.assert_called_once()
                self.assertEqual(builds.call_args.kwargs['overrides'], {'title': 'Example'})
                self.assertEqual(builds.call_args.kwargs['profile'], 'audit')

    def test_comparison_baseline_uses_selected_profile_and_runs_no_word(self):
        from typeast.workspace import render_bytes

        self.write('defaults.yml', """profiles:
  audit:
    build:
      pre-publish: [close-output, git-review, word-update]
""")
        baseline = self.commit()
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        with patch('typeast.workspace.pipeline.render_bytes', wraps=render_bytes) as builds, \
                patch('typeast.workspace.open_output.close_open') as close, \
                patch('typeast.workspace.word.update_with_word',
                      side_effect=lambda data, **kwargs: (data, {'status': 'passed'})) as word:
            output = publish(self.source, profile='audit', diff_base=baseline, keep_intermediate=True)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        saved = Path(report['intermediate_output'])
        self.assertEqual(saved, self.root.resolve() / 'output/intermediate/layout.docx')
        self.assertFalse(marked(parts(saved.read_bytes())['word/document.xml']))
        self.assertEqual(list(saved.parent.glob('*.docx')), [saved])
        builds.assert_called_once()
        self.assertEqual(builds.call_args.kwargs['profile'], 'audit')
        self.assertTrue(builds.call_args.kwargs['historical'])
        word.assert_called_once()
        close.assert_called_once_with(output)
        self.assertIn('新', marked(parts(output.read_bytes())['word/document.xml']))

    def test_snapshot_skips_removed_publication_hooks_and_compares_preceding_changes(self):
        from typeast import post_render, pre_publish
        from types import SimpleNamespace

        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "manuscripts"\n'
                                     'defaults = "defaults.yml"\n'
                                     'plugins = [{ factory = "demo::plugin" }]\n')
        self.write('defaults.yml', 'build: {post-render: [finish], pre-publish: [removed], post-publish: [removed]}\n')
        base = self.commit()
        self.write('defaults.yml', 'build: {post-render: [finish], pre-publish: [stamp, git-review]}\n')
        target = self.commit()
        events = []

        @post_render('finish')
        def finish(ctx):
            events.append('finish')
            return ctx.data

        @pre_publish('stamp')
        def stamp(ctx):
            events.append('stamp')
            doc = Document(BytesIO(ctx.data))
            doc.add_paragraph('Added at publication')
            result = BytesIO()
            doc.save(result)
            return result.getvalue()

        plugin = SimpleNamespace(install=lambda engine: engine.register(finish, stamp))
        for revision in (base, target, None):
            events.clear()
            with self.subTest(base=revision), patch('typeast.workspace.pipeline.load_callable',
                                                    return_value=lambda root, options: plugin):
                result = publish(self.source, diff_base=revision, diff_target=target) if revision else publish(self.source)
                self.assertEqual(events, ['finish', 'stamp', 'finish'])
                self.assertIn('Added at publication', marked(parts(result.read_bytes())['word/document.xml']))

    def test_repeated_review_keeps_the_first_comparison_and_reports_the_skip(self):
        self.write('defaults.yml', 'build: {pre-publish: [git-review, git-review]}\n')
        self.write('manuscripts/body.md', 'Revised content.')
        for options in ({}, {'diff_base': 'HEAD'}):
            with self.subTest(options=options):
                result = publish(self.source, **options)
                report = json.loads(result.with_suffix('.build.json').read_bytes())
                first, second = report['hooks']['pre-publish']
                self.assertEqual(first['git-review']['report']['base_commit'], self.base)
                self.assertEqual(second['git-review']['report'], {'skipped': 'already-reviewed'})
                self.assertNotIn('git_diff', report)

    def test_default_build_marks_edits_then_commit_clears_marks_and_old_hash_restores_them(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')

        def run(*options):
            result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                     *options, '--quiet'], cwd=self.root,
                                    capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            output = self.root / 'output/layout.docx'
            trees = parts(output.read_bytes())
            review = review_report(json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8')))
            return trees, review

        dirty, review = run()
        self.assertEqual(review['base_commit'], self.base)
        self.assertIsNone(review['target_commit'])
        self.assertEqual(marked(dirty['word/document.xml']), '新')
        self.assertGreater(review['comments'], 0)
        latest = self.commit()
        clean, review = run()
        self.assertEqual(review['base_commit'], latest)
        self.assertEqual(review['target_commit'], latest)
        self.assertEqual(review['skipped'], 'identical-commits')
        self.assertEqual(marked(clean['word/document.xml']), '')
        self.assertEqual(review['changed_paragraphs'], 0)
        self.assertEqual(len(clean.get('word/comments.xml', [])), 0)
        self.assertIn('新模型', ''.join(clean['word/document.xml'].itertext()))
        old, review = run('--diff-base', self.base)
        self.assertEqual(review['base_commit'], self.base)
        self.assertEqual(review['target_commit'], latest)
        self.assertNotIn('skipped', review)
        self.assertEqual(marked(old['word/document.xml']), '新')

    def test_no_diff_cli_builds_current_content_without_git(self):
        from typeast.workspace.cli import main

        self.write('manuscripts/body.md', '当前工作树的新文字')
        output = self.root / 'output/preview/layout.docx'
        with patch('typeast.workspace.review.default_base', side_effect=AssertionError('Must skip Git discovery')), \
                patch('typeast.workspace.api.review_source', side_effect=AssertionError('Must skip Git review')):
            main(['publish', str(self.source), '--no-diff', '--profile', 'draft', '--quiet'])

        trees = parts(output.read_bytes())
        document = trees['word/document.xml']
        self.assertIn('当前工作树的新文字', ''.join(document.itertext()))
        self.assertEqual(marked(document), '')
        self.assertEqual(len(trees.get('word/comments.xml', [])), 0)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))

    def test_draft_skips_git_and_rejects_explicit_review_before_build(self):
        self.write('manuscripts/body.md', 'Changed content.')
        with patch('typeast.workspace.review.default_base') as default:
            output = publish(self.source, profile='draft')
            self.assertFalse(review_report(json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))))
            for options in ({'diff_base': 'HEAD'}, {'diff_target': 'HEAD'}, {'diff_deletions': 'comments'}):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'requires git-review'):
                    publish(self.source, profile='draft', **options)
            default.assert_not_called()

    def test_api_can_explicitly_render_clean_output(self):
        self.write('manuscripts/body.md', '新文字')
        output = publish(self.source, diff_base=None, profile='draft')
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))
        self.assertEqual(marked(parts(output.read_bytes())['word/document.xml']), '')

    def test_workspace_without_first_commit_renders_current_content(self):
        fresh = self.root / 'fresh'
        fresh.mkdir()
        git(fresh, 'init', '-q')
        (fresh / 'pyproject.toml').write_text(
            '[tool.typeast]\n'
            'source-root = "."\n'
            'output-dir = "output"\n', encoding='utf-8')
        source = fresh / 'entry.md'
        source.write_text('首次提交前的内容', encoding='utf-8')
        output = publish(source)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))
        self.assertIn('首次提交前的内容', ''.join(p.text for p in Document(output).paragraphs))
        with self.assertRaises(ValueError):
            publish(source, diff_base='HEAD')

    def test_no_repository_does_not_invoke_git(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'pyproject.toml').write_text(
                '[tool.typeast]\n'
                'source-root = "."\n'
                'output-dir = "output"\n', encoding='utf-8')
            source = root / 'entry.md'
            source.write_text('无仓库的正文', encoding='utf-8')
            with patch('typeast.workspace.review.git', side_effect=AssertionError('Git must not run')):
                output = publish(source)
            report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
            self.assertFalse(review_report(report))
            self.assertIn('无仓库的正文', ''.join(p.text for p in Document(output).paragraphs))

    def test_missing_git_executable_falls_back_only_for_automatic_build(self):
        self.write('manuscripts/body.md', '当前工作树内容')
        run = subprocess.run

        def missing_git(args, *positional, **kwargs):
            if args[0] == 'git':
                raise FileNotFoundError('git')
            return run(args, *positional, **kwargs)

        progress = []
        with patch('typeast.workspace.review.shutil.which', return_value=None), \
                patch('typeast.workspace.review.subprocess.run', side_effect=missing_git):
            output = publish(self.source, progress=progress.append)
            for options in ({'diff_base': 'HEAD'}, {'diff_target': 'HEAD'}):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'Git executable not found'):
                    publish(self.source, **options)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))
        self.assertIn('当前工作树内容', ''.join(p.text for p in Document(output).paragraphs))
        self.assertTrue(any('Git executable not found' in message for message in progress))

    def test_clean_worktree_uses_head_without_snapshot_or_comparison(self):
        from typeast.workspace.pipeline import _build

        self.write('output/ignored.docx', 'local output')
        for options in ({}, {'diff_base': self.base[:12]}):
            with self.subTest(options=options), \
                    patch('typeast.workspace.review.snapshot', side_effect=AssertionError('Unexpected snapshot')), \
                    patch('typeast.workspace.pipeline._build', wraps=_build) as builds, \
                    patch('typeast.builtins.hooks.docx_diff.compare_docx', side_effect=AssertionError('Unexpected diff')):
                output = publish(self.source, **options)
                self.assertEqual(builds.call_count, 1)
                self.assertFalse(builds.call_args.kwargs.get('historical', False))
                review = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                self.assertEqual(review['target'], 'working-tree')
                self.assertEqual(review['base_commit'], self.base)
                self.assertEqual(review['target_commit'], self.base)
                self.assertEqual(review['skipped'], 'identical-commits')
                self.assertEqual(review['changed_paragraphs'], 0)

    def test_untracked_files_prevent_reuse_even_when_status_config_hides_them(self):
        git(self.root, 'config', 'status.showUntrackedFiles', 'no')
        self.write('notes/new.md', 'Untracked input')
        with patch('typeast.builtins.hooks.docx_diff.compare_docx', wraps=compare_docx) as compare:
            output = publish(self.source)
        compare.assert_called_once()
        review = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
        self.assertIsNone(review['target_commit'])
        self.assertNotIn('skipped', review)

    def test_identical_commits_render_snapshot_once_and_skip_comparison(self):
        from typeast.workspace.pipeline import _build
        self.write('manuscripts/body.md', '未提交内容不能混入指定提交')
        for target in (self.base, self.base[:12], 'HEAD'):
            with self.subTest(target=target), \
                    patch('typeast.workspace.review.snapshot', wraps=snapshot) as snapshots, \
                    patch('typeast.workspace.pipeline._build', wraps=_build) as builds, \
                    patch('typeast.builtins.hooks.docx_diff.compare_docx', side_effect=AssertionError('Must skip comparison')):
                output = publish(self.source, diff_base=self.base, diff_target=target)
                self.assertEqual(snapshots.call_count, 1)
                self.assertEqual(builds.call_count, 1)
                self.assertEqual(output, self.root / 'output/layout.docx')
                trees = parts(output.read_bytes())
                self.assertEqual(len(trees.get('word/comments.xml', [])), 0)
                self.assertEqual(marked(trees['word/document.xml']), '')
                text = ''.join(trees['word/document.xml'].itertext())
                self.assertIn('旧模型', text)
                self.assertNotIn('未提交内容', text)
                report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
                self.assertEqual(review_report(report)['skipped'], 'identical-commits')
                self.assertEqual(review_report(report)['base_commit'], self.base)
                self.assertEqual(review_report(report)['target_commit'], self.base)
                for field in ('highlighted_characters', 'highlighted_objects', 'deleted_characters',
                              'comments', 'changed_paragraphs'):
                    self.assertEqual(review_report(report)[field], 0)

    def test_invalid_revision_and_missing_entry_leave_output_untouched(self):
        output = self.write('output/keep.docx', 'existing output')
        for revision in ('not-a-commit', '--help'):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                publish(self.source, output=output, diff_base=revision)
        self.assertEqual(output.read_text(), 'existing output')
        new_entry = self.write('manuscripts/new.md', 'New file')
        with self.assertRaisesRegex(ValueError, 'base is missing'):
            publish(new_entry, diff_base=self.base)

    def test_snapshot_preserves_export_ignore_and_subst(self):
        self.write('.gitattributes', 'manuscripts/body.md export-ignore\nsubst.txt export-subst\n')
        self.write('subst.txt', '$Format:%H$')
        revision = self.commit()
        with snapshot(self.root, revision) as folder:
            self.assertTrue((folder / 'manuscripts/body.md').is_file())
            self.assertEqual((folder / 'subst.txt').read_text(), '$Format:%H$')

    def test_markdown_rewrapping_does_not_highlight(self):
        self.write('manuscripts/body.md', 'A paragraph with several words on one line.\n')
        base = self.commit()
        self.write('manuscripts/body.md', 'A paragraph with several\nwords on one line.\n')
        output = publish(self.source, diff_base=base)
        self.assertEqual(marked(parts(output.read_bytes())['word/document.xml']), '')


if __name__ == '__main__':
    unittest.main()
