"""Synthetic content only: DOCX review and isolated Git snapshot builds."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree as ET

from typeast import DiagnosticError, read_source, toolkit
from typeast.builtins import compare_docx
from typeast.builtins.hooks.docx_diff import NS
from typeast.workspace import publish
from typeast.builtins.git_input import snapshot, git


def review_params(**values):
    return {'params': {'hook': {'git-review': values}}}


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

    def test_frontmatter_flags_and_overrides_select_the_same_review(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from typeast.workspace.cli import main

        self.write('manuscripts/body.md', '# Sample\n\nRevised text.\n')
        recent = self.commit()
        self.write('manuscripts/layout.md', '---\nparams:\n  hook:\n    git-review:\n'
                   f'      base: "{self.base}"\n      deletions: strike\n---\n[Body](body.md){{.compose}}\n')

        def settings(output):
            report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
            return report['base_commit'], report['deletions']

        output = publish(self.source)
        self.assertEqual(settings(output), (self.base, 'strike'))
        self.assertEqual(settings(publish(self.source, overrides=review_params(base='HEAD', deletions='comments'))),
                         (recent, 'comments'))
        with redirect_stdout(StringIO()):
            main(['publish', '--diff-base', 'HEAD', str(self.source), '--diff-deletions=comments', '--quiet'])
            self.assertEqual(settings(output), (recent, 'comments'))
            main(['publish', str(self.source), '--diff-base=HEAD', '--set',
                  'params.hook.git-review.base=HEAD~1', '--quiet'])
            self.assertEqual(settings(output), (self.base, 'strike'))

    def invalid_history(self):
        self.write('manuscripts/body.md', '---\nrenderer: chapter\n---\nOriginal.\n')
        old = self.commit()
        self.write('manuscripts/body.md', '---\nclasses: [chapter]\n---\nEdited.\n')
        return old, self.commit()

    def test_history_failures_identify_the_same_source_for_every_command(self):
        from typeast.workspace import parse, inspect_pipeline, render, render_bytes
        old, current = self.invalid_history()
        parse(self.source)
        original = publish(self.source, skip_hooks={'git-review'}).read_bytes()
        for command, options in ((parse, {}), (inspect_pipeline, {}), (inspect_pipeline, {'final': True}),
                                 (render_bytes, {}), (render, {}), (publish, {})):
            with self.subTest(command=command.__name__, options=options):
                with self.assertRaises(DiagnosticError) as caught:
                    command(self.source, input='git::HEAD~1', **options)
                diagnostic = caught.exception.as_dict()
                self.assertEqual(diagnostic['input'], {'provider': 'git', 'identity': old})
                self.assertEqual(diagnostic['path'], 'manuscripts/body.md')
                self.assertEqual((diagnostic['code'], diagnostic['field']), ('invalid_template', 'renderer'))
                self.assertEqual((diagnostic['stage'], diagnostic['extension']), ('parser', 'composable-markdown'))
                self.assertNotIn('typeast-git-', str(caught.exception))
                self.assertIn('git::' + old, str(caught.exception))
        for target in (None, 'git::' + current):
            with self.subTest(target=target), self.assertRaises(DiagnosticError) as caught:
                publish(self.source, input=target, overrides=review_params(base=old))
            err = caught.exception
            self.assertEqual(err.as_dict()['input'], {'provider': 'git', 'identity': old, 'role': 'baseline'})
            self.assertEqual((err.path, err.stage, err.extension), ('manuscripts/body.md', 'parser', 'composable-markdown'))
            self.assertIn('baseline', str(err))
            self.assertNotIn(current, str(err))
            self.assertEqual((self.root / 'output/layout.docx').read_bytes(), original)

    def test_history_cli_diagnostics_use_resolved_ids_in_json_plain_and_rich(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from typeast.workspace.cli import main

        old, _ = self.invalid_history()

        def failure(*args):
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as exit:
                main([*args, str(self.source)])
            self.assertEqual(exit.exception.code, 1)
            return stdout.getvalue(), stderr.getvalue()

        for command in (('parse',), ('inspect', 'pipeline', '--final')):
            output, _ = failure(*command, '--input', 'git::HEAD~1', '--json')
            item, = json.loads(output)['diagnostics']
            self.assertEqual(item['input'], {'provider': 'git', 'identity': old})
            self.assertEqual(item['path'], 'manuscripts/body.md')
            self.assertNotIn('typeast-git-', output)
        for args in (('parse', '--format', 'plain'), ('parse', '--format', 'rich'),
                     ('render', '--quiet'), ('publish', '--quiet')):
            _, text = failure(*args, '--input', 'git::HEAD~1')
            self.assertIn('git::' + old, text)
            self.assertIn('manuscripts/body.md', text)
            self.assertNotIn('typeast-git-', text)
        _, text = failure('publish', '--quiet', '--diff-base', 'HEAD~1')
        self.assertIn('baseline', text)
        self.assertIn('git::' + old, text)
        self.assertNotIn('typeast-git-', text)

    def test_bad_yaml_in_snapshot_and_review_names_the_same_relative_file(self):
        from typeast.workspace import parse

        self.write('defaults.yml', 'include: settings/body.yml\n')
        self.write('settings/body.yml', 'invalid: [\n')
        revision = self.commit()
        with self.assertRaises(DiagnosticError) as selected:
            parse(self.source, input='git::' + revision)
        with self.assertRaises(DiagnosticError) as baseline:
            publish(self.source, input='git::' + self.base, overrides=review_params(base=revision))
        for caught in (selected, baseline):
            error = caught.exception
            self.assertEqual((error.code, error.path), ('invalid_template', 'settings/body.yml'))
            self.assertEqual(error.input['identity'], revision)
            self.assertNotIn('typeast-git-', json.dumps(error.as_dict()))
        self.assertEqual(baseline.exception.input['role'], 'baseline')

    def test_snapshot_diagnostics_cover_config_entry_cycle_and_unresolved_revisions(self):
        from typeast.workspace import parse
        original = self.source.read_bytes()
        self.source.unlink()
        missing = self.commit()
        self.source.write_bytes(original)
        self.write('manuscripts/body.md', '[Root](layout.md){.compose}\n')
        cycle = self.commit()
        self.write('manuscripts/body.md', '---\ntitle: [broken\n---\nBody\n')
        malformed = self.commit()
        config = self.root / 'pyproject.toml'
        settings = config.read_bytes()
        config.write_text('[tool.typeast]\nplugins = false\n', encoding='utf8')
        invalid = self.commit()
        config.write_bytes(settings)
        for revision, code, path in [(missing, 'missing_source', 'manuscripts/layout.md'),
                                     (cycle, 'template_cycle', 'manuscripts/layout.md'),
                                     (malformed, 'invalid_template', 'manuscripts/body.md'),
                                     (invalid, 'invalid_workspace', 'pyproject.toml')]:
            with self.subTest(revision=revision):
                with self.assertRaises(DiagnosticError) as caught:
                    parse(self.source, input='git::' + revision)
                error = caught.exception
                self.assertEqual((error.code, error.path), (code, path))
                self.assertEqual(error.as_dict()['input'], {'provider': 'git', 'identity': revision})
                with self.assertRaises(DiagnosticError) as reviewed:
                    publish(self.source, input='git::' + self.base, overrides=review_params(base=revision))
                baseline = reviewed.exception.as_dict()
                self.assertEqual(baseline['input'].pop('role'), 'baseline')
                self.assertEqual(baseline, error.as_dict())
                if revision in (missing, invalid):
                    self.assertEqual((error.stage, error.extension), ('input', 'git'))
                for text in (str(error), repr(error), str(error.cycle), json.dumps(error.as_dict())):
                    self.assertNotIn('typeast-git-', text)
                if revision == malformed:
                    self.assertEqual(str(error).count('body.md'), 1)
                    self.assertTrue(error.message.startswith('invalid YAML'))
                if revision == cycle:
                    self.assertIn('manuscripts/layout.md -> manuscripts/body.md -> manuscripts/layout.md',
                                  error.message)
                    self.assertEqual([p.as_posix() for p in error.cycle],
                                     ['manuscripts/layout.md', 'manuscripts/body.md', 'manuscripts/layout.md'])
        with self.assertRaises(DiagnosticError) as missing:
            parse(self.source, input='git::absent-revision')
        self.assertEqual(missing.exception.as_dict()['input'], {'provider': 'git', 'selector': 'absent-revision'})

    def test_unresolved_review_baseline_never_inherits_the_target_identity(self):
        for target in (None, 'git::HEAD'):
            with self.subTest(target=target), self.assertRaises(DiagnosticError) as caught:
                publish(self.source, input=target, overrides=review_params(base='absent-name'))
            error = caught.exception
            self.assertEqual(error.input, {'provider': 'git', 'selector': 'absent-name', 'role': 'baseline'})
            self.assertEqual(error.field, 'params.hook.git-review.base')
            self.assertEqual(error.path, 'manuscripts/layout.md' if target else str(self.source))
            self.assertEqual((error.stage, error.extension), ('pre-publish', 'git-review'))
            self.assertNotIn('typeast-git-', str(error))
            self.assertNotIn(self.base, str(error))

    def test_snapshot_warnings_match_the_report_and_keep_host_output_paths(self):
        from unittest.mock import Mock
        from typeast.workspace import render_bytes
        self.write('manuscripts/body.md', 'Text ![sample](bad.png).')
        self.write('manuscripts/bad.png', 'plain text')
        revision = self.commit()
        with self.assertWarnsRegex(UserWarning, 'invalid_image') as captured:
            render_bytes(self.source, input='git::HEAD')
        self.assertIn('manuscripts/bad.png', str(captured.warning))
        self.assertNotIn('typeast-git-', str(captured.warning))
        progress = Mock()
        output = publish(self.source, input='git::HEAD', progress=progress, skip_hooks={'git-review'})
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        fields = list(report)
        self.assertLess(fields.index('stage_timings_seconds'), fields.index('input'))
        self.assertLess(fields.index('input'), fields.index('warnings'))
        self.assertLess(fields.index('warnings'), fields.index('timings_seconds'))
        warning, = report['warnings']
        self.assertEqual(warning['input'], {'provider': 'git', 'identity': revision})
        self.assertEqual(warning['path'], 'manuscripts/layout.md')
        self.assertEqual(warning['code'], 'invalid_image')
        self.assertIn('manuscripts/bad.png', warning['message'])
        events = [item.args[0] for item in progress.on_progress_event.call_args_list]
        notice, = [event for event in events if event.kind == 'warning']
        self.assertEqual(notice.diagnostic, warning)
        self.assertEqual(notice.path.as_posix(), warning['path'])
        self.assertIn(output, [event.path for event in events if event.kind == 'output'])
        for value in (report, events, progress.call_args_list):
            self.assertNotIn('typeast-git-', str(value))

    def test_history_export_reports_the_resource_base_without_changing_pandoc(self):
        from contextlib import redirect_stdout
        from hashlib import sha256
        from io import StringIO
        from typeast.workspace import parse
        from typeast.workspace.cli import main

        self.write('manuscripts/body.md', '![test](image.png)')
        image = self.write('manuscripts/image.png', 'old')
        old = self.commit()
        image.write_bytes(b'new')
        path = self.root / 'doc.json'
        with redirect_stdout(StringIO()) as out:
            main(['parse', str(self.source), '--input', 'git::HEAD', '-o', str(path), '--json'])
        info = json.loads(out.getvalue())
        self.assertEqual(info['input'], {'provider': 'git', 'identity': old})
        self.assertEqual(info['resource_base'], 'manuscripts')
        snapshot = json.loads(parse(self.source, input='git::HEAD').to_json())
        self.assertEqual(snapshot['pandoc'], json.loads(path.read_bytes()))
        self.assertEqual(snapshot['typeast']['resources'], {
            'manuscripts/image.png': {'sha256': sha256(b'old').hexdigest(), 'bytes': 3}})
        self.assertNotIn('typeast-git-', out.getvalue())

    def test_scoped_resource_diagnostics_in_git_inputs_keep_the_declaring_file(self):
        from typeast.workspace import parse

        with (self.root / 'pyproject.toml').open('a', encoding='utf8') as config:
            config.write('[[tool.typeast.plugins]]\nfactory = "catalog::Plugin"\npath = "src"\n')
        self.write('src/catalog/__init__.py', """from typeast import hook

@hook.post_parse("catalog")
def catalog(ctx):
    for hit in ctx.view.select("Div.catalog"):
        ctx.resources.add(hit.meta["file"], relative_to=hit.path, field="file")

class Plugin:
    def __init__(self, root, options): pass
    def install(self, engine): engine.register(catalog)
""")
        self.write('manuscripts/layout.md', '---\nbuild: {post-parse: [catalog]}\n---\n'
                   '[Part](items/part.md){.compose}\n')
        self.write('manuscripts/items/part.md',
                   '---\nclasses: [catalog]\nfile: https://example.invalid/data\n---\nItem')
        revision = self.commit()
        self.write('manuscripts/items/part.md', 'Different working copy')
        with self.assertRaises(DiagnosticError) as caught:
            parse(self.source, input='git::' + revision)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('invalid_resource', 'post-parse', 'catalog'))
        self.assertEqual((error.path, error.field), ('manuscripts/items/part.md', 'file'))
        self.assertEqual(error.input, {'provider': 'git', 'identity': revision})
        self.assertNotIn('typeast-git-', json.dumps(error.as_dict()))

    def test_plugin_files_inside_git_input_survive_reopening_in_a_new_directory(self):
        from hashlib import sha256
        from typeast.workspace import ParsedDocument, parse, render_bytes

        config = self.root / 'pyproject.toml'
        with config.open('a', encoding='utf8') as stream:
            stream.write('[[tool.typeast.plugins]]\nfactory = "data_files::Plugin"\npath = "src"\n')
        self.write('src/data_files/__init__.py', """from typeast import hook

@hook.post_parse("inputs")
def inputs(ctx):
    ctx.resources.add("values.csv")
    ctx.resources.add(ctx.resource_base / "colors.json")

class Plugin:
    def __init__(self, root, options): pass
    def install(self, engine): engine.register(inputs)
""")
        self.write('manuscripts/layout.md', '---\nbuild: {post-parse: [inputs]}\n---\nExample')
        values = self.write('manuscripts/values.csv', 'committed')
        colors = self.write('manuscripts/colors.json', '[]')
        revision = self.commit()
        values.write_bytes(b'uncommitted')
        colors.unlink()
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            raw = parse(self.source, input='git::' + revision).to_json()
            self.assertNotIn('typeast-git-', raw)
            state = json.loads(raw)['typeast']
            self.assertEqual(state['dependencies'], ['manuscripts/values.csv', 'manuscripts/colors.json'])
            self.assertEqual(state['absolute_resources'], {})
            self.assertEqual(state['resources']['manuscripts/values.csv']['sha256'], sha256(b'committed').hexdigest())
            restored = ParsedDocument.from_json(raw, config=config)
            self.assertEqual(restored.to_json(), raw)
            self.assertEqual(Document(BytesIO(render_bytes(restored))).paragraphs[0].text, 'Example')

    def test_baseline_warning_survives_a_second_historical_input_without_relabelling(self):
        from unittest.mock import Mock

        self.write('manuscripts/body.md', 'Old ![test](bad.png).')
        self.write('manuscripts/bad.png', 'plain text')
        old = self.commit()
        self.write('manuscripts/body.md', 'New content.')
        current = self.commit()
        for selected in (None, 'git::HEAD'):
            progress = Mock()
            output = publish(self.source, input=selected, progress=progress, overrides=review_params(base=old))
            report = json.loads(output.with_suffix('.build.json').read_bytes())
            if selected:
                self.assertEqual(report['input']['identity'], current)
            warning, = report['warnings']
            self.assertEqual(warning['input'], {'provider': 'git', 'identity': old, 'role': 'baseline'})
            self.assertEqual(warning['code'], 'invalid_image')
            self.assertEqual(warning['path'], 'manuscripts/layout.md')
            events = [item.args[0] for item in progress.on_progress_event.call_args_list]
            notice, = [event for event in events if event.kind == 'warning']
            self.assertEqual(notice.diagnostic, warning)
            messages = [call.args[0] for call in progress.call_args_list if 'invalid_image' in call.args[0]]
            self.assertEqual(messages, [notice.name])
            self.assertEqual(notice.path.as_posix(), warning['path'])
            self.assertEqual([e.name for e in events if e.kind == 'stage'],
                             ['INIT', 'LOAD', 'PARSE', 'RENDER', 'PUBLISH'])
            self.assertNotIn('typeast-git-', str((report, events)))
            with self.assertWarnsRegex(UserWarning, 'baseline.*invalid_image') as caught:
                publish(self.source, input=selected, overrides=review_params(base=old))
            self.assertEqual(len(caught.warnings), 1)

    def test_baseline_writer_diagnostics_keep_their_own_source_and_revision(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from typeast.workspace.cli import main

        self.write('manuscripts/body.md', r'$\badBaseline{x}$ and $\moreBadMath{y}$')
        old = self.commit()
        self.write('manuscripts/body.md', 'New content.')
        self.commit()
        with self.assertRaises(DiagnosticError) as caught:
            publish(self.source, input='git::HEAD', overrides=review_params(base=old))
        self.assertEqual(len(caught.exception.related), 1)
        for error in (caught.exception, *caught.exception.related):
            self.assertEqual(error.input, {'provider': 'git', 'identity': old, 'role': 'baseline'})
            self.assertEqual(error.path, 'manuscripts/body.md')
            self.assertEqual((error.stage, error.pandoc_event), ('writer', 'CouldNotConvertTeXMath'))
            self.assertNotIn('typeast-git-', str(error))
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
            main(['publish', str(self.source), '--input', 'git::HEAD', '--diff-base', old, '--quiet'])
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(err.getvalue().count('CouldNotConvertTeXMath'), 2)
        self.assertEqual(err.getvalue().count('git::' + old), 2)
        self.assertEqual(err.getvalue().count('manuscripts/body.md'), 2)
        self.assertNotIn('typeast-git-', err.getvalue())

    def test_git_input_without_review_is_available_to_all_document_commands(self):
        from typeast.workspace import parse, inspect_pipeline, render, render_bytes

        self.write('manuscripts/body.md', 'Later edits.')
        opts = dict(input='git::HEAD', skip_hooks=('git-review',))
        with patch('typeast.builtins.hooks.git_review.default_base', side_effect=AssertionError('No comparison')):
            tree = parse(self.source, **opts)
            self.assertIn('旧模型', toolkit.plain(tree['blocks']))
            self.assertNotIn('Later edits.', toolkit.plain(tree['blocks']))
            scope = read_source(self.source, tree)
            self.assertEqual(scope.select(':root')[0].path, self.source.resolve())
            self.assertEqual(scope.select('Header')[0].path, (self.root / 'manuscripts/body.md').resolve())
            plan = inspect_pipeline(self.source, **opts)
            self.assertEqual(plan['input'], {'provider': 'git', 'identity': self.base})
            self.assertNotIn('typeast-git-', str(plan))
            self.assertEqual(plan['queues']['pre-publish'], [])
            doc = Document(BytesIO(render_bytes(self.source, **opts)))
            self.assertIn('旧模型', ''.join(p.text for p in doc.paragraphs))
            for path in (render(self.source, **opts), publish(self.source, **opts)):
                self.assertTrue(path.is_relative_to(self.root.resolve()))
                self.assertIn('旧模型', ''.join(p.text for p in Document(path).paragraphs))
            report = json.loads(path.with_suffix('.build.json').read_bytes())
            self.assertEqual(report['input'], plan['input'])
            self.assertNotIn('typeast-git-', str(report))
            self.assertFalse(review_report(report))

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
        self.assertTrue(publish(self.source, overrides=review_params(base=base), input='git::' + target).is_file())
        for label in ('base', 'target'):
            self.assertTrue((self.root / 'src/fixture' / label).is_file())
        self.write('pyproject.toml', original)
        with self.assertRaisesRegex(ValueError, 'Plugin is not enabled'):
            publish(self.source, overrides=review_params(base=base), input='git::' + target)

    def test_git_input_uses_preset_from_the_host_plugin_and_yaml_from_the_snapshot(self):
        from typeast.workspace import inspect_pipeline

        config = (self.root / 'pyproject.toml').read_text(encoding='utf-8')
        self.write('pyproject.toml', config + '[[tool.typeast.plugins]]\nfactory = "kit::Plugin"\npath = "src"\n')
        self.write('src/kit/__init__.py', 'raise AssertionError("Historical code must not run")')
        self.write('src/kit/presets/report.yml', 'invalid: [')
        self.write('defaults.yml', 'include: kit::presets/report.yml\nbuild: {output-filename: historical}\n')
        revision = self.commit()
        self.write('src/kit/__init__.py', 'def Plugin(root, options): pass\n')
        self.write('src/kit/presets/report.yml', 'build: {post-parse: [blank-compact]}\n')
        self.write('defaults.yml', 'build: {output-filename: current}\n')
        plan = inspect_pipeline(self.source, input='git::' + revision)
        self.assertEqual(plan['queues']['post-parse'], ['blank-compact'])
        self.assertEqual(Path(plan['output']).name, 'historical.docx')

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
        with self.assertRaisesRegex(ValueError, r'git::[0-9a-f]+: Missing \[tool\.typeast\]'):
            publish(self.source, output=output)
        for revision, reason in [(yaml_only, 'file not found'), (no_table, r'Missing \[tool\.typeast\]')]:
            for side, base, target in [('base', revision, self.base), ('target', self.base, revision)]:
                with self.subTest(side=side, revision=revision):
                    with self.assertRaisesRegex(ValueError, rf'pyproject\.toml: git::{revision}: .*{reason}'):
                        publish(self.source, output=output, overrides=review_params(base=base), input='git::' + target)
                    self.assertEqual(output.read_text(encoding='utf-8'), 'existing output')
        self.assertTrue(publish(self.source, skip_hooks={'git-review'}).is_file())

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
                result = publish(self.source, overrides=review_params(base=base), input='git::' + target)
                self.assertEqual(result, self.root.resolve() / path)
                self.assertTrue(marked(parts(result.read_bytes())['word/document.xml']))

        custom = self.write('custom.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n')
        with self.assertRaisesRegex(ValueError, r'custom\.toml: git::[0-9a-f]+: .*file not found'):
            publish(self.source, config=custom, overrides=review_params(base=self.base))

    def test_historical_toml_uses_current_syntax_and_validation(self):
        self.write('workspace.yml', 'source-root: manuscripts\ndefaults: defaults.yml\n')
        for text, reason in [('[tool.typeast\n', 'Invalid TOML'),
                             ('[tool.typeast]\nsource-root = false\n', 'source-root'),
                             ('[tool.typeast]\nvalidator = "demo::accept"\n', 'validator has been removed'),
                             ('[[tool.typeast.plugins]]\nfactory = "demo:plugin"\n', 'module::callable')]:
            with self.subTest(text=text):
                self.write('pyproject.toml', text)
                revision = self.commit()
                self.write('pyproject.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n')
                with self.assertRaisesRegex(ValueError, f'git::{revision}: .*{reason}'):
                    publish(self.source, overrides=review_params(base=self.base), input='git::' + revision if revision else None)
        with self.assertRaisesRegex(ValueError, 'TOML'):
            publish(self.source, config=self.root / 'workspace.yml', overrides=review_params(base=self.base))

    def test_serialized_document_pins_the_resolved_revision_and_reopens_its_assets(self):
        from PIL import Image
        from typeast.workspace import ParsedDocument, parse, render_bytes

        picture = self.root / 'manuscripts/diagram.png'
        Image.new('RGB', (12, 8), 'blue').save(picture)
        self.write('manuscripts/body.md', 'First version\n\n![Diagram](diagram.png)\n')
        first = self.commit()
        expected = render_bytes(self.source, input='git::HEAD')
        doc = parse(self.source, input='git::HEAD')
        saved = doc.to_json()
        self.assertNotIn('typeast-git-', saved)
        self.assertEqual(json.loads(saved)['typeast']['input'],
                         {'provider': 'git', 'identity': first, 'selector': first})
        Image.new('RGB', (12, 8), 'red').save(picture)
        self.write('manuscripts/body.md', 'Second version\n\n![Diagram](diagram.png)\n')
        self.assertNotEqual(self.commit(), first)
        restored = ParsedDocument.from_json(saved, config=self.root / 'pyproject.toml')
        for tree in (doc, restored):
            with (patch('typeast.ParameterLoader.load', side_effect=AssertionError('unexpected LOAD')),
                  warnings.catch_warnings()):
                warnings.simplefilter('error', UserWarning)
                actual = render_bytes(tree)
            with ZipFile(BytesIO(expected)) as a, ZipFile(BytesIO(actual)) as b:
                self.assertEqual(a.read('word/document.xml'), b.read('word/document.xml'))
                media, = [name for name in a.namelist() if name.startswith('word/media/')]
                self.assertEqual(a.read(media), b.read(media))
            self.assertEqual(tree.to_json(), saved)
            image, = read_source(self.source, tree).select('Image')
            self.assertEqual(image.path, (self.root / 'manuscripts/body.md').resolve())

    def test_published_citation_property_keeps_the_git_entry_relative_path(self):
        self.write('manuscripts/layout.md', '---\nbibliography: ../refs.bib\n---\nCite [@sample].')
        self.write('refs.bib', '@book{sample,title={Committed},author={Writer},year={2025}}')
        self.commit()
        self.write('refs.bib', '@book{sample,title={Uncommitted},author={Writer},year={2025}}')
        output = publish(self.source, input='git::HEAD', skip_hooks={'git-review'})
        with ZipFile(output) as package:
            self.assertIn(b'Committed', package.read('word/document.xml'))
            props = package.read('docProps/custom.xml')
            self.assertIn(b'>../refs.bib<', props)
            self.assertNotIn(b'typeast-git-', props)

    def test_edited_snapshot_adds_resources_only_from_the_pinned_git_input(self):
        from hashlib import sha256
        from PIL import Image
        from typeast import nodes
        from typeast.workspace import ParsedDocument, parse, render_bytes

        folder = self.root / 'manuscripts'
        original, added = folder / 'old.png', folder / 'new.png'
        Image.new('RGB', (12, 8), 'blue').save(original)
        Image.new('RGB', (12, 8), 'green').save(added)
        pinned = added.read_bytes()
        self.write('manuscripts/body.md', '![Old](old.png)')
        first = self.commit()
        doc = parse(self.source, input='git::HEAD')
        Image.new('RGB', (12, 8), 'red').save(added)
        self.assertNotEqual(self.commit(), first)
        next(nodes(doc['blocks'], 'Image'))[2][0] = 'new.png'
        with patch('typeast.ParameterLoader.load', side_effect=AssertionError('Unexpected LOAD')):
            raw = doc.to_json()
        self.assertNotIn('typeast-git-', raw)
        self.assertEqual(json.loads(raw)['typeast']['resources'],
                         {'manuscripts/new.png': {'sha256': sha256(pinned).hexdigest(), 'bytes': len(pinned)}})
        with patch('typeast.builtins.git_input.snapshot', side_effect=AssertionError('Unexpected Git read')):
            self.assertEqual(doc.to_json(), raw)
            restored = ParsedDocument.from_json(raw, config=self.root / 'pyproject.toml')
            self.assertEqual(restored.to_json(), raw)
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            with ZipFile(BytesIO(render_bytes(restored))) as package:
                self.assertIn(pinned, [package.read(k) for k in package.namelist() if k.startswith('word/media/')])

    def test_snapshot_pictures_and_nested_render_stages(self):
        from unittest.mock import Mock
        from PIL import Image

        Image.new('RGB', (16, 8), 'blue').save(self.root / 'manuscripts' / 'diagram.png')
        self.write('manuscripts/body.md', '![Diagram](diagram.png)\n')
        baseline = self.commit()
        self.write('manuscripts/body.md', 'A change.\n\n![Diagram](diagram.png)\n')
        target = self.commit()
        progress = Mock()
        output = publish(self.source, overrides=review_params(base=baseline), input='git::' + target,
                         progress=progress)
        events = [call.args[0] for call in progress.on_progress_event.call_args_list]
        self.assertEqual([e.name for e in events if e.kind == 'stage'],
                         ['INIT', 'LOAD', 'PARSE', 'RENDER', 'PUBLISH'])
        with ZipFile(output) as package:
            xml = package.read('word/document.xml')
            self.assertIn(b'descr="Diagram"', xml)
            self.assertNotIn(b'diagram.png', xml)
            self.assertNotIn(b'typeast-git-', xml)

    def test_child_svg_queue_does_not_change_images_in_snapshots(self):
        self.write('manuscripts/image.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                   '<circle cx="5" cy="5" r="4" fill="blue"/></svg>')
        self.write('manuscripts/body.md', '---\nbuild: {pre-render: [svg-rasterize]}\n---\n![Image](image.svg)\n')
        for queue in ('', ', pre-render: []', ', pre-render: [svg-rasterize]'):
            self.write('defaults.yml', 'build: {pre-publish: [git-review]' + queue + '}\n')
            self.write('README.md', 'Before\n')
            baseline = self.commit()
            self.write('README.md', 'After\n')
            target = self.commit()
            for revision in (None, target):
                with self.subTest(queue=queue, revision=revision):
                    output = publish(self.source, overrides=review_params(base=baseline), input='git::' + revision if revision else None)
                    report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                    self.assertNotIn('skipped', report)
                    self.assertEqual(report['highlighted_objects'], 0)
                    self.assertEqual(report['changed_paragraphs'], 0)
                    self.assertEqual(report['comments'], 0)

    def test_working_tree_with_staged_and_untracked_files_is_unchanged(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n\n新增一段。\n')
        git(self.root, 'add', 'manuscripts/body.md')
        self.write('untracked.txt', 'preserve me')
        self.write('defaults.yml', 'build: {pre-publish: [git-review], post-publish: [open-output]}\n')
        status = git(self.root, 'status', '--porcelain=v1')
        index = git(self.root, 'diff', '--cached')
        head = git(self.root, 'rev-parse', 'HEAD')
        with patch('typeast.workspace.open_output.open_path') as opener:
            result = publish(self.source, overrides=review_params(base='HEAD'))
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
        output = publish(self.source, overrides=review_params(base=self.base), input='git::' + target)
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
        result = publish(self.source, config=project, overrides=review_params(base=self.base), input='git::' + target)
        self.assertEqual(result, self.root / 'output/layout.docx')
        self.assertIn('Revised text', [p.text for p in Document(result).paragraphs])

    def test_two_commits_ignore_later_working_edits_and_cli_works(self):
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        target = self.commit()
        self.write('manuscripts/body.md', '不应出现在提交对比中')
        result = subprocess.run([sys.executable, '-m', 'typeast', 'publish', str(self.source),
                                 '--diff-base', self.base, '--input', 'git::' + target, '--quiet'],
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
        for options in ([], ['--diff-deletions', 'comments'], ['--input', 'git::HEAD'], ['--diff-base', 'HEAD']):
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
        for options in ({'overrides': review_params(deletions='comments')}, {'overrides': review_params(deletions='strike')}, {'input': 'git::HEAD'}):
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
        for command, options, code in (
            ('build-diff', [], 2),
            ('publish', ['--diff-base'], 2),
            ('publish', ['--skip-hook', 'git-review', '--diff-base', 'HEAD'], 1),
            ('publish', ['--diff-target', 'HEAD'], 1),
            ('publish', ['--no-diff'], 2),
            ('publish', ['--skip-hook', 'git-review', '--diff-deletions', 'comments'], 1),
        ):
            with self.subTest(command=command, options=options):
                result = subprocess.run([sys.executable, '-m', 'typeast', command, str(self.source),
                                         *options, '--profile', 'draft'], cwd=self.root,
                                        capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertFalse(output.exists())

    def test_invalid_snapshots_fail_instead_of_rewriting_queues_or_skipping_review(self):
        current = self.source.read_text(encoding='utf-8')
        output = publish(self.source, skip_hooks={'git-review'})
        before = output.read_bytes()
        for metadata, reason in (
            ('postprocess: [git-review]', 'move top-level postprocess'),
            ('build: {preprocess: [blank-compact]}', 'unknown option preprocess'),
            ('build: {postprocess: [git-review]}', 'unknown option postprocess'),
            ('build: {post-parse: [svg-rasterize]}', 'belongs in build.pre-render'),
            ('build: {post-render: [git-review]}', 'belongs in build.pre-publish'),
        ):
            self.write('manuscripts/layout.md', f'---\n{metadata}\n---\n' + current)
            invalid = self.commit()
            self.write('manuscripts/layout.md', current)
            for options in ({}, {'overrides': review_params(base=invalid)}, {'overrides': review_params(base=self.base), 'input': 'git::' + invalid}):
                with self.subTest(metadata=metadata, options=options):
                    with self.assertRaisesRegex(ValueError, reason):
                        publish(self.source, **options)
                    self.assertEqual(output.read_bytes(), before)
        self.assertEqual(publish(self.source, skip_hooks={'git-review'}), output)

    def test_target_without_a_profile_suppresses_the_baseline_default(self):
        settings = ('title: Plain\nprofiles: {draft: {title: Anonymized}}\n'
                    'build: {pre-publish: [git-review]')
        self.write('defaults.yml', settings + ', profile: draft}\n')
        baseline = self.commit()
        self.write('defaults.yml', settings + '}\n')
        for target in (None, self.commit()):
            with self.subTest(target=target):
                output = publish(self.source, overrides=review_params(base=baseline), input='git::' + target if target else None)
                report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                self.assertNotIn('skipped', report)
                self.assertIsNone(report['target_profile'])
                self.assertIsNone(report['base_profile'])
                self.assertNotIn('profile_fallback', report)
                self.assertEqual(report['changed_paragraphs'], 0)
                self.assertEqual(report['comments'], 0)

    def test_missing_profile_uses_unprofiled_baseline_even_with_another_default(self):
        self.write('defaults.yml', 'title: Plain\nbuild: {pre-publish: [git-review], profile: draft}\n'
                                   'profiles: {draft: {title: Anonymized}}\n')
        baseline = self.commit()
        self.write('defaults.yml', 'title: Plain\nbuild: {pre-publish: [git-review]}\n'
                                   'profiles: {interactive: {build: {output-subdir: interactive}}}\n')
        for options in ({'profile': 'interactive', 'overrides': review_params(base=baseline)},
                        {'overrides': {'build': {'profile': 'interactive'}}}):
            with self.subTest(options=options):
                events = []
                output = publish(self.source, progress=events.append, **options)
                self.assertEqual(output.parent, self.root.resolve() / 'output/interactive')
                report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                self.assertEqual(report['target_profile'], 'interactive')
                self.assertIsNone(report['base_profile'])
                self.assertEqual(report['profile_fallback'], 'missing-in-base')
                self.assertEqual(report['changed_paragraphs'], 0)
                self.assertTrue(any("baseline has no profile 'interactive'" in event for event in events))

    def test_same_profile_name_uses_each_revisions_own_values(self):
        self.write('defaults.yml', 'build: {pre-publish: [git-review]}\nprofiles: {audit: {title: Previous}}\n')
        baseline = self.commit()
        self.write('defaults.yml', 'build: {pre-publish: [git-review], profile: audit}\n'
                                   'profiles: {audit: {title: Current}}\n')
        output = publish(self.source, overrides=review_params(base=baseline))
        report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
        self.assertEqual((report['target_profile'], report['base_profile']), ('audit', 'audit'))
        self.assertNotIn('profile_fallback', report)
        tree = parts(output.read_bytes())
        self.assertIn('Previous', ''.join(tree['word/comments.xml'].itertext()))
        self.assertIn('Current', ''.join(tree['word/document.xml'].itertext()))

    def test_target_passes_default_profile_and_overrides_to_git_baseline(self):
        from typeast.workspace.pipeline import _build

        self.write('defaults.yml', 'build: {pre-publish: [git-review]}\nprofiles: {audit: {}}\n')
        baseline = self.commit()
        self.write('manuscripts/layout.md', '---\nbuild: {profile: audit}\n---\nChanged.\n')
        for options in ({}, review_params(base=baseline)):
            with self.subTest(options=options), patch('typeast.workspace.pipeline._build',
                                                     wraps=_build) as builds:
                overrides = {'title': 'Example', **options}
                output = publish(self.source, overrides=overrides)
                self.assertTrue(output.is_file())
                self.assertEqual(builds.call_count, 2)
                self.assertEqual(builds.call_args.kwargs['overrides'], overrides)
                self.assertTrue(builds.call_args.kwargs['in_memory'])
                report = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                self.assertEqual((report['target_profile'], report['base_profile']), ('audit', 'audit'))
                self.assertNotIn('profile_fallback', report)

    def test_comparison_baseline_uses_selected_profile_and_runs_no_word(self):
        from typeast.workspace.pipeline import _build

        self.write('defaults.yml', """profiles:
  audit:
    build:
      pre-publish: [close-output, git-review, word-update]
""")
        baseline = self.commit()
        self.write('manuscripts/body.md', '# 比较样例\n\n方法采用新模型。\n')
        with patch('typeast.workspace.pipeline._build', wraps=_build) as builds, \
                patch('typeast.workspace.open_output.close_open') as close, \
                patch('typeast.workspace.word.update_with_word',
                      side_effect=lambda data, **kwargs: (data, {'status': 'passed'})) as word:
            output = publish(self.source, profile='audit', overrides=review_params(base=baseline), keep_intermediate=True)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        saved = Path(report['intermediate_output'])
        self.assertEqual(saved, self.root.resolve() / 'output/intermediate/layout.docx')
        self.assertFalse(marked(parts(saved.read_bytes())['word/document.xml']))
        self.assertEqual(list(saved.parent.glob('*.docx')), [saved])
        self.assertEqual(builds.call_count, 2)
        self.assertEqual(review_report(report)['base_profile'], 'audit')
        word.assert_called_once()
        close.assert_called_once_with(output)
        self.assertIn('新', marked(parts(output.read_bytes())['word/document.xml']))

    def test_snapshot_skips_removed_publication_hooks_and_compares_preceding_changes(self):
        from typeast import hook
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

        @hook.post_render('finish')
        def finish(ctx):
            events.append('finish')
            return ctx.data

        @hook.pre_publish('stamp')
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
                result = publish(self.source, overrides=review_params(base=revision), input='git::' + target) if revision else publish(self.source)
                self.assertEqual(events, ['finish', 'stamp', 'finish'])
                self.assertIn('Added at publication', marked(parts(result.read_bytes())['word/document.xml']))

    def test_repeated_review_keeps_the_first_comparison_and_reports_the_skip(self):
        self.write('defaults.yml', 'build: {pre-publish: [git-review, git-review]}\n')
        self.write('manuscripts/body.md', 'Revised content.')
        for options in ({}, {'overrides': review_params(base='HEAD')}):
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

    def test_skip_hook_cli_builds_current_content_without_git(self):
        from typeast.workspace.cli import main

        self.write('manuscripts/body.md', '当前工作树的新文字')
        output = self.root / 'output/preview/layout.docx'
        with patch('typeast.builtins.hooks.git_review.default_base', side_effect=AssertionError('Must skip Git discovery')), \
                patch('typeast.builtins.git_input.snapshot', side_effect=AssertionError('Must skip Git review')):
            main(['publish', str(self.source), '--skip-hook', 'git-review', '--profile', 'draft', '--quiet'])

        trees = parts(output.read_bytes())
        document = trees['word/document.xml']
        self.assertIn('当前工作树的新文字', ''.join(document.itertext()))
        self.assertEqual(marked(document), '')
        self.assertEqual(len(trees.get('word/comments.xml', [])), 0)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))

    def test_draft_skips_git_and_rejects_explicit_review_before_build(self):
        self.write('manuscripts/body.md', 'Changed content.')
        with patch('typeast.builtins.hooks.git_review.default_base') as default:
            output = publish(self.source, profile='draft')
            self.assertFalse(review_report(json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))))
            selected = publish(self.source, profile='draft', input='git::HEAD')
            self.assertFalse(review_report(json.loads(selected.with_suffix('.build.json').read_bytes())))
            for options in ({'overrides': review_params(base='HEAD')}, {'overrides': review_params(deletions='comments')}):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'git-review is not scheduled'):
                    publish(self.source, profile='draft', **options)
            default.assert_not_called()

    def test_api_can_explicitly_render_clean_output(self):
        self.write('manuscripts/body.md', '新文字')
        output = publish(self.source, skip_hooks={'git-review'}, profile='draft')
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
            publish(source, overrides=review_params(base='HEAD'))

    def test_no_repository_does_not_invoke_git(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'pyproject.toml').write_text(
                '[tool.typeast]\n'
                'source-root = "."\n'
                'output-dir = "output"\n', encoding='utf-8')
            source = root / 'entry.md'
            source.write_text('无仓库的正文', encoding='utf-8')
            with patch('typeast.builtins.git_input.git', side_effect=AssertionError('Git must not run')):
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
        with patch('typeast.builtins.git_input.shutil.which', return_value=None), \
                patch('typeast.builtins.git_input.subprocess.run', side_effect=missing_git):
            output = publish(self.source, progress=progress.append)
            for options in ({'overrides': review_params(base='HEAD')}, {'input': 'git::HEAD'}):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'Git executable not found'):
                    publish(self.source, **options)
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertFalse(review_report(report))
        self.assertIn('当前工作树内容', ''.join(p.text for p in Document(output).paragraphs))
        self.assertTrue(any('Git executable not found' in message for message in progress))

    def test_clean_worktree_uses_head_without_snapshot_or_comparison(self):
        from typeast.workspace.pipeline import _build

        self.write('output/ignored.docx', 'local output')
        for options in ({}, {'input': 'filesystem'}, {'overrides': review_params(base=self.base[:12])}):
            with self.subTest(options=options), \
                    patch('typeast.builtins.git_input.snapshot', side_effect=AssertionError('Unexpected snapshot')), \
                    patch('typeast.workspace.pipeline._build', wraps=_build) as builds, \
                    patch('typeast.builtins.compare_docx', side_effect=AssertionError('Unexpected diff')):
                output = publish(self.source, **options)
                self.assertEqual(builds.call_count, 1)
                review = review_report(json.loads(output.with_suffix('.build.json').read_bytes()))
                self.assertEqual(review['target'], 'working-tree')
                self.assertEqual(review['base_commit'], self.base)
                self.assertEqual(review['target_commit'], self.base)
                self.assertEqual(review['skipped'], 'identical-commits')
                self.assertEqual(review['changed_paragraphs'], 0)

    def test_untracked_files_prevent_reuse_even_when_status_config_hides_them(self):
        git(self.root, 'config', 'status.showUntrackedFiles', 'no')
        self.write('notes/new.md', 'Untracked input')
        with patch('typeast.builtins.compare_docx', wraps=compare_docx) as compare:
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
                    patch('typeast.builtins.git_input.snapshot', wraps=snapshot) as snapshots, \
                    patch('typeast.workspace.pipeline._build', wraps=_build) as builds, \
                    patch('typeast.builtins.compare_docx', side_effect=AssertionError('Must skip comparison')):
                output = publish(self.source, overrides=review_params(base=self.base), input='git::' + target)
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
                publish(self.source, output=output, overrides=review_params(base=revision))
        self.assertEqual(output.read_text(), 'existing output')
        new_entry = self.write('manuscripts/new.md', 'New file')
        with self.assertRaises(DiagnosticError) as caught:
            publish(new_entry, output=output, overrides=review_params(base=self.base))
        error = caught.exception
        self.assertEqual((error.code, error.path), ('missing_source', 'manuscripts/new.md'))
        self.assertEqual(error.input, {'provider': 'git', 'identity': self.base, 'role': 'baseline'})
        self.assertEqual(output.read_text(), 'existing output')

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
        output = publish(self.source, overrides=review_params(base=base))
        self.assertEqual(marked(parts(output.read_bytes())['word/document.xml']), '')


if __name__ == '__main__':
    unittest.main()
