"""Fingerprints belong to the resumable input, never to ordinary Pandoc JSON."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote
import warnings
from zipfile import ZipFile

from docx import Document
from PIL import Image

from typeast import DiagnosticError, hook, input_provider, nodes, pandoc, parser, toolkit
from typeast.builtins import parse_markdown
from typeast.workspace import ParsedDocument, init_workspace, inspect_pipeline, parse, publish, render, render_bytes
from typeast.workspace import _resources
from typeast.workspace.cli import main


def picture(color):
    stream = BytesIO()
    Image.new('RGB', (8, 8), color).save(stream, format='PNG', compress_level=0)
    return stream.getvalue()


def digest(data):
    return {'sha256': sha256(data).hexdigest(), 'bytes': len(data)}


def path_id(path):
    name = path.as_posix()
    return sha256((name.lower() if os.name == 'nt' else name).encode('utf8')).hexdigest()


class SnapshotResourceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.root / 'pyproject.toml'
        init_workspace('.', output_dir=self.root, no_input=True)
        self.entry = self.root / 'manuscript/main.md'
        self.entry.write_text('[Part](chapters/test.md){.compose}', encoding='utf8')
        self.part = self.entry.parent / 'chapters/test.md'
        self.part.write_text('![Sample](test%20image.png)\n', encoding='utf8')
        self.image = self.part.with_name('test image.png')
        self.image.write_bytes(picture('red'))

    def restore(self, raw):
        return ParsedDocument.from_json(raw, config=self.config)

    def plugin(self, *hooks):
        self.config.write_text('[tool.typeast]\nplugins = [{factory="demo::Plugin"}]\n', encoding='utf8')
        plugin = SimpleNamespace(install=lambda engine: engine.register(*hooks))
        return patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin)

    def test_relocated_live_input_reopens_its_own_resources_without_a_version(self):
        roots, requests, render_paths = [], [], []
        color = 'blue'

        @input_provider('mirror')
        @contextmanager
        def mirror(original, selector):
            requests.append(selector)
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                roots.append(root)
                (root / 'pyproject.toml').write_bytes(self.config.read_bytes())
                target = original.relocate(root)
                self.assertTrue(target.is_relocated)
                self.assertIsNone(target.identity)
                self.assertEqual(target.original.root, self.root)
                chapters = target.source.parent / 'chapters'
                chapters.mkdir(parents=True)
                # Subsequent opens supply resources and config only. The saved AST owns both sources.
                if len(roots) == 1:
                    target.source.write_text('---\nbuild: {post-parse: [declare], pre-render: [observe]}\n---\n'
                                             '[Part](chapters/test.md){.compose}', encoding='utf8')
                    body = '---\nclasses: [chart]\n---\n![Sample](old.png)'
                    (chapters / 'test.md').write_text(body, encoding='utf8')
                (chapters / 'old.png').write_bytes(picture('red'))
                (chapters / 'new.png').write_bytes(picture(color))
                (chapters / 'data.csv').write_bytes(b'rows')
                yield target

        @hook.post_parse('declare')
        def declare(ctx):
            hit, = ctx.view.select('Div.chart')
            ctx.resources.add(hit.path.parent / 'data.csv')

        @hook.pre_render('observe')
        def observe(ctx):
            hit, = ctx.view.select('Div.chart')
            render_paths.append(hit.path)

        origin = {'provider': 'mirror', 'identity': None, 'selector': 'draft::one:zh'}
        with self.plugin(mirror, declare, observe):
            doc = parse(self.entry, input='mirror::draft::one:zh')
            self.assertEqual(doc.entry, self.entry)
            raw = doc.to_json()
            state = json.loads(raw)['typeast']
            self.assertEqual(state['input'], origin)
            self.assertEqual(state['dependencies'], ['manuscript/chapters/data.csv'])
            self.assertEqual(state['resources']['manuscript/chapters/data.csv'], digest(b'rows'))
            self.assertNotIn(roots[0].name, raw)
            restored = self.restore(raw)
            self.assertEqual(requests, ['draft::one:zh'])
            next(nodes(restored, 'Image'))[2][0] = 'chapters/new.png'
            edited = restored.to_json()
            self.assertEqual(json.loads(edited)['typeast']['resources']['manuscript/chapters/new.png'],
                             digest(picture(color)))
            self.assertEqual(requests, ['draft::one:zh'] * 2)
            color = 'green'
            progress = Mock()
            data = render_bytes(self.restore(edited), progress=progress)
            self.assertEqual(requests, ['draft::one:zh'] * 3)
            self.assertEqual(render_paths, [roots[-1] / 'manuscript/chapters/test.md'])
            warning, = [call.args[0].diagnostic for call in progress.on_progress_event.call_args_list
                        if call.args[0].diagnostic]
            self.assertEqual((warning['code'], warning['path'], warning['input']),
                             ('resource_changed', 'manuscript/chapters/new.png', origin))
            with ZipFile(BytesIO(data)) as package:
                self.assertIn(picture(color), [package.read(p) for p in package.namelist()
                                               if p.startswith('word/media/')])
        self.assertTrue(all(not root.exists() for root in roots))

    def test_pinning_in_place_keeps_explicit_absolute_paths_and_hosts(self):
        selected = []
        dependency = self.entry.with_name('data.csv')
        dependency.write_bytes(b'pinned rows')
        self.entry.write_text('---\nbuild: {post-parse: [declare]}\n---\nLocal', encoding='utf8')

        @input_provider('edition')
        @contextmanager
        def edition(original, selector):
            selected.append(selector)
            pinned = original.pin('5', selector='fixed:5')
            self.assertFalse(pinned.is_relocated)
            self.assertEqual(pinned, pinned.relocate(self.root))
            self.assertEqual(pinned.relocate(self.root / 'book'),
                             original.relocate(self.root / 'book').pin('5', selector='fixed:5'))
            yield pinned

        @hook.post_parse('declare')
        def declare(ctx):
            ctx.resources.add(dependency)

        with self.plugin(edition, declare):
            for request in (None, 'filesystem', 'edition::current'):
                with self.subTest(request=request):
                    doc = parse(self.entry, input=request)
                    raw = doc.to_json()
                    state = json.loads(raw)['typeast']
                    self.assertEqual(state['dependencies'], [dependency.as_posix()])
                    self.assertEqual(state['absolute_resources'], {path_id(dependency): digest(b'pinned rows')})
                    self.assertEqual(state['resources'], {})
                    output = render_bytes(self.restore(raw))
                    self.assertEqual(Document(BytesIO(output)).paragraphs[0].text, 'Local')
            self.assertEqual(selected, ['current', 'fixed:5'])

    def test_parse_callbacks_share_one_file_set_with_source_relative_bases(self):
        self.entry.write_text('---\nparser: delegate\nbuild: {pre-parse: [first], post-parse: [last]}\n---\n',
                              encoding='utf8')
        self.part.write_text('---\nparser: leaf\n---\nBody', encoding='utf8')
        files = [self.entry.with_name('first.dat'), self.entry.with_name('parent.csv'),
                 self.part.with_name('#child%20.csv'), self.part.with_name('last.json')]
        for path in files:
            path.write_bytes(b'private input')

        @hook.pre_parse('first')
        def first(ctx):
            ctx.resources.add('first.dat')
            return ctx.template

        @parser('delegate')
        def delegate(ctx):
            ctx.resources.add(Path('parent.csv'))
            return ctx.parse(ctx.load_template('chapters/test.md'))

        @parser('leaf')
        def leaf(ctx):
            ctx.resources.add('#child%20.csv')
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @hook.post_parse('last')
        def last(ctx):
            ctx.resources.add('chapters/../first.dat')
            ctx.resources.add('last.json', relative_to='chapters/test.md')

        with self.plugin(first, delegate, leaf, last):
            with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
                raw = parse(self.entry).to_json()
                self.assertEqual(self.restore(raw).to_json(), raw)
                self.assertEqual([call.args[0] for call in read.call_args_list], files)
            self.entry.write_text('Unrelated document', encoding='utf8')
            self.assertEqual(json.loads(parse(self.entry).to_json())['typeast']['dependencies'], [])
        snapshot = json.loads(raw)
        expected = {p.relative_to(self.root).as_posix(): digest(p.read_bytes()) for p in files}
        self.assertEqual(snapshot['typeast']['dependencies'], list(expected))
        self.assertEqual(snapshot['typeast']['resources'], expected)
        self.assertNotIn('private input', raw)
        self.assertNotIn('parent.csv', json.dumps(snapshot['pandoc']))

    def test_scoped_declarations_and_pre_render_matches_survive_without_manuscripts(self):
        entry = self.entry.parent / 'nested/book.md'
        entry.parent.mkdir()
        entry.write_text("""---
classes: [chart]
data_file: ../entry.csv
build: {post-parse: [declare], pre-render: [charts]}
---
[Part](../chapters/test.md){.compose}

::: {.chart}
~~~typeast-params
typeast: {context: {source: ../inline/note.md}}
data_file: rows.csv
~~~

Inline.

:::
""", encoding='utf8')
        self.part.write_text('---\nclasses: [chart]\ndata_file: rows.csv\n---\nChapter.', encoding='utf8')
        files = [self.entry.with_name('entry.csv'), self.part.with_name('rows.csv'),
                 self.entry.parent / 'inline/rows.csv']
        files[-1].parent.mkdir()
        for path in files:
            path.write_bytes(path.parent.name.encode())
        observed = []

        @hook.post_parse('declare')
        def declare(ctx):
            for hit in ctx.view.select('Div.chart'):
                ctx.resources.add(hit.meta['data_file'], relative_to=hit.path, field='data_file')

        @hook.pre_render('charts')
        def charts(ctx):
            self.assertEqual(ctx.resource_base, entry.parent)
            observed.extend((hit.path.parent / hit.meta['data_file']).resolve()
                            for hit in ctx.view.select('Div.chart'))
            fragment = parse_markdown('<table><tr><td>Generated</td></tr></table>', ctx.resource_base)
            ctx.ast['blocks'].extend(fragment['blocks'])

        with self.plugin(declare, charts):
            raw = parse(entry).to_json()
            state = json.loads(raw)['typeast']
            expected = {p.relative_to(self.root).as_posix(): digest(p.read_bytes()) for p in files}
            self.assertEqual(state['dependencies'], list(expected))
            self.assertEqual(state['resources'], expected)
            entry.unlink()
            entry.parent.rmdir()
            self.part.unlink()
            files[-1].write_bytes(b'updated')
            with self.assertWarnsRegex(UserWarning, 'resource_changed'):
                doc = Document(BytesIO(render_bytes(self.restore(raw))))
        self.assertEqual(doc.tables[0].cell(0, 0).text, 'Generated')
        self.assertFalse(entry.parent.exists())
        self.assertEqual(observed, files)

    def test_explicit_dependency_survives_ast_removal_and_checks_before_pre_render(self):
        self.entry.write_text('---\nbuild: {post-parse: [declare], pre-render: [read]}\n---\n'
                              '[Part](chapters/test.md){.compose}', encoding='utf8')
        original = self.image.read_bytes()
        calls = []

        @hook.post_parse('declare')
        def declare(ctx):
            part, = ctx.sources
            calls.append(part.source_path)
            ctx.resources.add('test image.png', relative_to=part.source_path)

        @hook.pre_render('read')
        def read(ctx):
            self.assertFalse(hasattr(ctx, 'resources'))
            ctx.ast['blocks'] = parse_markdown('Rendered', ctx.resource_base)['blocks']

        with self.plugin(declare, read):
            with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as fingerprint:
                doc = parse(self.entry)
                doc['blocks'] = []
                raw = doc.to_json()
                fingerprint.assert_called_once_with(self.image)
            self.image.write_bytes(b'changed')
            for target in (doc, self.restore(raw)):
                progress = Mock()
                data = render_bytes(target, progress=progress)
                event, = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
                self.assertEqual((event.path, event.diagnostic['code']), (self.image, 'resource_changed'))
                self.assertEqual(event.diagnostic['expected_sha256'], digest(original)['sha256'])
                self.assertEqual(event.diagnostic['actual_sha256'], digest(b'changed')['sha256'])
                self.assertEqual(Document(BytesIO(data)).paragraphs[0].text, 'Rendered')
                self.assertEqual(target.to_json(), raw)
            self.image.unlink()
            with self.assertWarnsRegex(UserWarning, 'resource_missing'):
                render_bytes(self.restore(raw))
            self.assertEqual(calls, [self.part])

    def test_declarations_are_lazy_for_standard_json_and_ordinary_builds(self):
        self.entry.write_text('---\nbuild: {post-parse: [declare]}\n---\nBody', encoding='utf8')
        extra = self.entry.with_name('optional.dat')
        output = self.root / 'ast.json'

        @hook.post_parse('declare')
        def declare(ctx):
            ctx.resources.add(extra.name)

        with self.plugin(declare):
            with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
                with redirect_stdout(StringIO()):
                    main(['parse', str(self.entry), '-o', str(output), '--json'])
                inspect_pipeline(self.entry)
                inspect_pipeline(self.entry, final=True)
                render_bytes(self.entry)
                publish(self.entry)
            with self.assertWarnsRegex(UserWarning, 'resource_missing'):
                doc = parse(self.entry)
            extra.write_bytes(b'now present')
            snapshot = json.loads(doc.to_json())
            self.assertEqual(snapshot['typeast']['resources'], {'manuscript/optional.dat': digest(extra.read_bytes())})
            self.assertEqual(snapshot['pandoc'], json.loads(output.read_bytes()))

    def test_moved_declarations_rebind_only_relative_files_in_a_fresh_process(self):
        self.entry.write_text('---\nbuild: {post-parse: [declare]}\n---\nBody', encoding='utf8')
        data = self.entry.with_name('extra #1.dat')
        data.write_bytes(b'original')

        @hook.post_parse('declare')
        def declare(ctx):
            ctx.resources.add(data.name)
            ctx.resources.add(data.as_uri())

        with self.plugin(declare), patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            snapshot = json.loads(parse(self.entry).to_json())
            read.assert_called_once_with(data)
        self.assertEqual(snapshot['typeast']['absolute_resources'], {path_id(data): digest(data.read_bytes())})
        self.assertEqual(snapshot['typeast']['dependencies'], ['manuscript/extra #1.dat', data.as_posix()])
        moved = init_workspace('.', output_dir=self.root / 'other', no_input=True)
        other = moved / data.relative_to(self.root)
        other.write_bytes(b'new')
        (moved / 'manuscript/main.md').unlink()
        code = """
from unittest.mock import Mock
import json, sys
from typeast.workspace import ParsedDocument, render_bytes
tree = ParsedDocument.from_json(sys.stdin.buffer.read())
events = Mock()
render_bytes(tree, progress=events)
print(json.dumps([[c.args[0].path.as_posix(), c.args[0].diagnostic['code']]
                  for c in events.on_progress_event.call_args_list if c.args[0].kind == 'warning']))
"""
        result = subprocess.run([sys.executable, '-I', '-B', '-c', code], input=json.dumps(snapshot, sort_keys=True).encode(),
                                cwd=moved, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual(json.loads(result.stdout), [[other.as_posix(), 'resource_changed']])

    def test_invalid_declarations_report_the_parse_callback_without_opening_targets(self):
        self.entry.write_text('---\nbuild: {post-parse: [declare]}\n---\nBody', encoding='utf8')

        @hook.post_parse('declare')
        def declare(ctx):
            ctx.resources.add(target, relative_to=owner)

        with self.plugin(declare), patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
            for target, owner in [(None, None), ('', None), ('\0', None), ('https://example.invalid', None),
                                  ('data:text/plain,hello', None), ('file://server/file', None),
                                  (r'\/server/share/x', None), ('file:/%5Cshare/file', None),
                                  ('file:Z%3Asecret', None), ('../v2.0:rows.txt', None),
                                  ('data.csv', 'https://example.invalid/source.md'), ('a', 2)]:
                with self.subTest(target=target, owner=owner), self.assertRaises(DiagnosticError) as caught:
                    parse(self.entry)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension, error.field, error.path),
                                 ('invalid_resource', 'post-parse', 'declare', 'resources', str(self.entry)))

    def test_resource_errors_use_the_declaring_scope_and_field_in_api_and_cli(self):
        self.entry.write_text('---\nbuild: {post-parse: [declare]}\n---\n'
                              '[Part](chapters/test.md){.compose}', encoding='utf8')
        self.part.write_text('---\nclasses: [catalog]\nfile: https://example.invalid/data.csv\n---\nItem',
                             encoding='utf8')

        @hook.post_parse('declare')
        def declare(ctx):
            item, = ctx.view.select('Div.catalog')
            ctx.resources.add(item.meta['file'], relative_to=item.path, field='file')

        with self.plugin(declare), patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
            for call in (parse, inspect_pipeline, render_bytes):
                with self.subTest(call=call.__name__), self.assertRaises(DiagnosticError) as caught:
                    call(self.entry)
                error = caught.exception
                self.assertEqual((error.code, error.stage, error.extension, error.path, error.field),
                                 ('invalid_resource', 'post-parse', 'declare', str(self.part), 'file'))
                self.assertTrue(error.hint)
            output = StringIO()
            with redirect_stdout(output), self.assertRaises(SystemExit):
                main(['parse', str(self.entry), '--json'])
            problem, = json.loads(output.getvalue())['diagnostics']
            self.assertEqual((problem['code'], problem['field'], Path(problem['path'])),
                             ('invalid_resource', 'file', self.part))
            for command in ('render', 'publish'):
                stderr = StringIO()
                with self.subTest(command=command), redirect_stderr(stderr), self.assertRaises(SystemExit) as stopped:
                    main([command, str(self.entry), '--quiet'])
                self.assertEqual(stopped.exception.code, 1)
                self.assertIn('post-parse declare', stderr.getvalue())
                self.assertIn(str(self.part), stderr.getvalue())
                self.assertIn("'file'", stderr.getvalue())
                self.assertIn('Hint:', stderr.getvalue())

    def test_invalid_resource_base_falls_back_to_the_callback_source(self):
        self.entry.write_text('---\nbuild: {pre-parse: [before]}\n---\nSample', encoding='utf8')

        @hook.pre_parse('before')
        def before(ctx):
            ctx.resources.add('local.csv', relative_to='https://example.invalid/source.md', field='data.input')
            return ctx.template

        with self.plugin(before), self.assertRaises(DiagnosticError) as caught:
            parse(self.entry)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension, error.path, error.field),
                         ('invalid_resource', 'pre-parse', 'before', str(self.entry), 'data.input'))
        self.assertIn('relative_to', error.message)

    def test_empty_or_non_text_resource_fields_report_the_default_field(self):
        self.entry.write_text('---\nbuild: {pre-parse: [before]}\n---\nSample', encoding='utf8')

        @hook.pre_parse('before')
        def before(ctx):
            ctx.resources.add('rows.csv', field=field)
            return ctx.template

        with self.plugin(before):
            for field in ('', '   ', None, 42):
                with self.subTest(field=field), self.assertRaises(DiagnosticError) as caught:
                    parse(self.entry)
                error = caught.exception
                self.assertEqual((error.code, error.field, error.path),
                                 ('invalid_resource', 'resources', str(self.entry)))

    def test_bad_declaration_records_are_rejected_without_file_io(self):
        snapshot = json.loads(parse(self.entry).to_json())
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
            for invalid in [None, {}, [1], [''], ['data.csv', 'data.csv'], ['a/../b'], ['a\\b'], ['\0'],
                            ['https://example.invalid'], ['file:///tmp/input.dat'], ['//server/file'],
                            ['sub/name:rows.csv']]:
                snapshot['typeast']['dependencies'] = invalid
                with self.subTest(invalid=invalid), self.assertRaises(DiagnosticError) as caught:
                    self.restore(json.dumps(snapshot))
                self.assertTrue(caught.exception.field.startswith('typeast.dependencies'))

    def test_capture_uses_post_parse_targets_and_deduplicates_a_file_uri(self):
        self.entry.write_text('---\nbuild: {post-parse: [swap]}\n---\n![Old](unused.png)\n\n'
                              '![Same](chapters/test%20image.png)', encoding='utf8')

        @hook.post_parse('swap')
        def swap(ctx):
            first = next(nodes(ctx.ast, 'Image'))
            first[2][0] = self.image.as_uri()

        with self.plugin(swap), patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            with warnings.catch_warnings():
                warnings.simplefilter('error', UserWarning)
                snap = json.loads(parse(self.entry).to_json())
        read.assert_called_once_with(self.image)
        self.assertEqual(snap['typeast']['resources'], {'manuscript/chapters/test image.png': digest(self.image.read_bytes())})
        self.assertEqual(next(nodes(snap['pandoc'], 'Image'))[2][0], self.image.as_uri())

    def test_capture_once_after_composition_and_only_for_reusable_input(self):
        self.entry.write_text('[A](chapters/test.md){.compose}\n\n[B](chapters/test.md){.compose}', encoding='utf8')
        self.part.write_text(r"""![A](test%20image.png)

![B](test%20image.png?cache=2#pixel)

![Remote](https://example.invalid/test.png)

![Network](//example.invalid/image)

![Embedded](data:image/png;base64,AA==)

[Download](local.pdf)

$\sqrt{x}$""", encoding='utf8')
        destination = self.root / 'out.json'
        with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as fingerprint:
            with redirect_stdout(StringIO()):
                main(['parse', str(self.entry)])
                main(['parse', str(self.entry), '-o', str(destination), '--json'])
            fingerprint.assert_not_called()
            doc = parse(self.entry)
            snapshot = doc.to_json()
            self.assertEqual(self.restore(snapshot).to_json(), snapshot)
            fingerprint.assert_called_once_with(self.image)
        envelope = json.loads(snapshot)
        self.assertEqual(envelope['typeast']['resources'], {'manuscript/chapters/test image.png': digest(self.image.read_bytes())})
        standard = json.loads(destination.read_bytes())
        self.assertEqual(standard, envelope['pandoc'])
        self.assertEqual(list(nodes(standard, 'Math')), [[{'t': 'InlineMath'}, r'\sqrt{x}']] * 2)
        self.assertEqual(json.loads(pandoc(['-f', 'json', '-t', 'json'], self.root, destination.read_bytes())), standard)
        self.assertNotIn('sha256', destination.read_text(encoding='utf8'))

    def test_native_title_image_is_recorded_without_touching_the_metadata(self):
        self.entry.write_text('% Title ![Sample](chapters/test%20image.png)\n\nText', encoding='utf8')
        snapshot = json.loads(parse(self.entry).to_json())
        resources = snapshot['typeast']['resources']
        self.assertEqual(resources, {'manuscript/chapters/test image.png': digest(self.image.read_bytes())})
        image, = nodes(snapshot['pandoc']['meta'], 'Image')
        self.assertEqual(image[2], ['chapters/test%20image.png', ''])
        self.image.write_bytes(picture('blue'))
        with self.assertWarnsRegex(UserWarning, 'resource_changed'):
            render_bytes(self.restore(json.dumps(snapshot)))

    def test_ordinary_build_never_hashes_images(self):
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected resource scan')):
            render_bytes(self.entry)
            render(self.entry)
            publish(self.entry)

    def test_reuse_does_not_refresh_the_baseline_and_writes_current_media(self):
        old = self.image.read_bytes()
        parsed = parse(self.entry)
        stamp = self.image.stat().st_mtime_ns
        new = picture('blue')
        self.assertEqual(len(old), len(new))
        self.image.write_bytes(new)
        os.utime(self.image, ns=(stamp, stamp))
        raw = parsed.to_json()
        restored = self.restore(raw)
        for doc in (parsed, restored):
            progress = Mock()
            data = render_bytes(doc, progress=progress)
            events = [c.args[0] for c in progress.on_progress_event.call_args_list]
            warning, = [e for e in events if e.kind == 'warning']
            self.assertEqual(warning.path, self.image)
            self.assertEqual(warning.diagnostic['code'], 'resource_changed')
            self.assertEqual(warning.diagnostic['expected_sha256'], digest(old)['sha256'])
            self.assertEqual(warning.diagnostic['actual_sha256'], digest(new)['sha256'])
            self.assertEqual(doc.to_json(), raw)
            with ZipFile(BytesIO(data)) as z:
                self.assertIn(new, [z.read(k) for k in z.namelist() if k.startswith('word/media/')])
        with self.assertWarnsRegex(UserWarning, 'resource_changed'):
            self.assertTrue(render(restored).is_file())
        self.image.write_bytes(old)
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            render_bytes(restored)

    def test_missing_resource_warns_before_pre_render_can_repair_it(self):
        self.entry.write_text('---\nbuild: {pre-render: [repair]}\n---\n[Part](chapters/test.md){.compose}', encoding='utf8')

        @hook.pre_render('repair')
        def repair(ctx):
            self.assertEqual(len(caught), 1)
            self.assertIn('resource_missing', str(caught[0].message))
            self.image.write_bytes(picture('blue'))

        with self.plugin(repair):
            doc = self.restore(parse(self.entry).to_json())
            self.image.unlink()
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                data = render_bytes(doc)
                self.assertTrue(data.startswith(b'PK'))

    def test_plugin_manages_temporary_files_and_missing_targets_are_not_rebound(self):
        self.entry.write_text('---\nbuild: {post-parse: [attach]}\n---\n![Plot](plot.png)\n', encoding='utf8')
        self.entry.with_name('plot.png').write_bytes(picture('red'))

        @hook.post_parse('attach')
        def attach(ctx):
            next(nodes(ctx.ast, 'Image'))[2][0] = toolkit.image_target(generated)

        with self.plugin(attach):
            with TemporaryDirectory(dir=self.root) as folder:
                generated = Path(folder) / 'plot.png'
                generated.write_bytes(picture('blue'))
                saved = parse(self.entry).to_json()
                self.assertEqual(json.loads(saved)['typeast']['absolute_resources'],
                                 {path_id(generated): digest(generated.read_bytes())})

            restored = self.restore(saved)
            with self.assertWarnsRegex(UserWarning, 'resource_missing'), self.assertRaises(DiagnosticError) as caught:
                render_bytes(restored)
            self.assertEqual(caught.exception.pandoc_event, 'CouldNotFetchResource')
            self.assertFalse(generated.exists())
            self.assertEqual(next(nodes(restored, 'Image'))[2][0], toolkit.image_target(generated))

    def test_reference_doc_is_tracked_and_an_unreadable_fingerprint_is_nonfatal(self):
        template = self.entry.parent / 'base #1.docx'
        Document().save(template)
        self.entry.write_text('---\ndocx: {reference-doc: "base #1.docx"}\n---\nHello', encoding='utf8')
        snap = parse(self.entry).to_json()
        self.assertEqual(json.loads(snap)['typeast']['resources'], {'manuscript/base #1.docx': digest(template.read_bytes())})
        updated = Document()
        updated.core_properties.title = 'Revised'
        updated.save(template)
        with self.assertWarnsRegex(UserWarning, 'resource_changed'):
            render_bytes(self.restore(snap))
        with patch.object(_resources, '_fingerprint', side_effect=PermissionError('cannot read')):
            with self.assertWarnsRegex(UserWarning, 'resource_unreadable'):
                render_bytes(self.restore(snap))

    def test_post_render_sees_the_relative_bibliography_selected_by_pre_render(self):
        self.entry.write_text('---\nbibliography: old.bib\n'
                              'build: {pre-render: [choose-library], post-render: [check-properties]}\n'
                              '---\nSee [@sample].', encoding='utf8')
        self.entry.with_name('old.bib').write_bytes(b'@book{sample,title={Initial},author={Writer},year={2025}}')
        self.part.with_name('new.bib').write_bytes(b'@book{sample,title={Selected},author={Writer},year={2026}}')
        seen = []

        @hook.pre_render('choose-library')
        def choose(ctx):
            ctx.ast['meta']['bibliography'] = './chapters/new.bib'

        @hook.post_render('check-properties')
        def check(ctx):
            with ZipFile(BytesIO(ctx.data)) as package:
                seen.append(package.read('docProps/custom.xml'))
            return ctx.data

        with self.plugin(choose, check):
            saved = parse(self.entry).to_json()
            restored = self.restore(saved)
            data = render_bytes(restored)
        self.assertEqual(restored.to_json(), saved)
        props, = seen
        self.assertIn(b'>./chapters/new.bib<', props)
        with ZipFile(BytesIO(data)) as package:
            self.assertIn(b'Selected', package.read('word/document.xml'))
            self.assertEqual(package.read('docProps/custom.xml'), props)

    def test_local_citeproc_inputs_are_fingerprinted_and_reused_by_pandoc(self):
        folder = self.entry.parent
        resources = {
            'sample.bib': b'@article{sample, title={Original}, author={Sample, Writer},date={2025}}',
            'other list.bib': b'@article{other, title={Other}, author={Sample, Writer},date={2026}}',
            'style.csl': pandoc(['--print-default-data-file=default.csl'], folder),
            'short.json': b'{"default":{"container-title":{}}}',
        }
        for path, data in resources.items():
            (folder / path).write_bytes(data)
        self.entry.write_text('---\nbibliography: [sample.bib, "other list.bib"]\ncsl: style.csl\n'
                              'citation-abbreviations: short.json\n---\nSee [@sample] and [@other].', encoding='utf8')
        snap = parse(self.entry).to_json()
        self.assertEqual(json.loads(snap)['typeast']['resources'],
                         {f'manuscript/{key}': digest(data) for key, data in resources.items()})
        (folder / 'sample.bib').write_bytes(resources['sample.bib'].replace(b'Original', b'Revised'))
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*sample.bib'):
            docx = render_bytes(self.restore(snap))
        with ZipFile(BytesIO(docx)) as package:
            self.assertIn(b'Revised', package.read('word/document.xml'))
            self.assertNotIn(self.root.name.encode(), package.read('docProps/custom.xml'))

    def test_only_known_local_inputs_are_scanned_and_root_paths_can_be_relocated(self):
        self.entry.write_text('---\nbibliography: notes.bib\ncsl: https://example.invalid/style.csl\n'
                              'extra: private.txt\n---\n![Image](chapters/test%20image.png)', encoding='utf8')
        library = self.entry.with_name('notes.bib')
        library.write_text('@article{note, title={Sample}}', encoding='utf8')
        with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            snapshot = parse(self.entry).to_json()
        self.assertCountEqual([c.args[0] for c in read.call_args_list], [self.image, library])
        moved = self.root / 'other'
        init_workspace('.', output_dir=moved, no_input=True)
        for path in (self.image, library):
            (moved / path.relative_to(self.root)).write_bytes(path.read_bytes())
        restored = ParsedDocument.from_json(snapshot, config=moved / 'pyproject.toml')
        del restored['meta']['csl']
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            render_bytes(restored)

    def test_save_after_edit_retains_existing_digests_and_tracks_only_new_files(self):
        self.entry.write_text('![First](chapters/test%20image.png)\n\n![Second](obsolete.png)', encoding='utf8')
        original = self.image.read_bytes()
        obsolete = self.entry.with_name('obsolete.png')
        obsolete.write_bytes(picture('green'))
        doc = parse(self.entry)
        self.image.write_bytes(picture('blue'))
        added = self.entry.with_name('new file.png')
        added.write_bytes(picture('yellow'))
        second = list(nodes(doc['blocks'], 'Image'))[1]
        second[2][0] = 'new%20file.png'
        library = self.entry.with_name('refs.bib')
        library.write_text('@article{ref, title={Original}, author={Author}}', encoding='utf8')
        doc['meta']['bibliography'] = ['refs.bib', 'refs.bib']
        old_digest = digest(added.read_bytes())
        with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            raw = doc.to_json()
            self.assertCountEqual([c.args[0] for c in read.call_args_list], [added, library])
            self.assertEqual(json.loads(raw)['typeast']['resources'], {
                'manuscript/chapters/test image.png': digest(original),
                'manuscript/new file.png': old_digest,
                'manuscript/refs.bib': digest(library.read_bytes()),
            })
            added.write_bytes(picture('purple'))
            self.assertEqual(doc.to_json(), raw)
            restored = self.restore(raw)
            self.assertEqual(restored.to_json(), raw)
            self.assertEqual(read.call_count, 2)
        for variant in (doc, restored):
            progress = Mock()
            result = render_bytes(variant, progress=progress)
            events = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
            self.assertCountEqual([e.path for e in events], [self.image, added])
            self.assertTrue(all(e.diagnostic['code'] == 'resource_changed' for e in events))
            with ZipFile(BytesIO(result)) as package:
                self.assertIn(added.read_bytes(), [package.read(k) for k in package.namelist() if k.startswith('word/media/')])
        restored['blocks'].clear()
        del restored['meta']['bibliography']
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('stale resource')):
            self.assertEqual(json.loads(restored.to_json())['typeast']['resources'], {})
        self.assertEqual(doc.to_json(), raw)

    def test_first_image_and_reference_doc_added_to_a_restored_document(self):
        self.entry.write_text('No files initially', encoding='utf8')
        doc = self.restore(parse(self.entry).to_json())
        doc['blocks'] = parse(self.part)['blocks']
        # The child parser emits targets relative to its own directory.
        next(nodes(doc, 'Image'))[2][0] = 'chapters/test%20image.png'
        ref = self.entry.with_name('added.docx')
        Document().save(ref)
        doc['meta']['docx'] = {'reference-doc': ref.name}
        snap = doc.to_json()
        self.assertEqual(json.loads(snap)['typeast']['resources'], {
            'manuscript/chapters/test image.png': digest(self.image.read_bytes()),
            'manuscript/added.docx': digest(ref.read_bytes()),
        })
        self.image.write_bytes(picture('green'))
        with self.assertWarnsRegex(UserWarning, 'resource_changed'):
            render_bytes(self.restore(snap))

    def test_unavailable_resource_can_gain_a_baseline_on_a_later_save(self):
        doc = parse(self.entry)
        next(nodes(doc['blocks'], 'Image'))[2][0] = 'later.png'
        later = self.entry.with_name('later.png')
        with self.assertWarnsRegex(UserWarning, 'resource_missing.*later.png'):
            missing = doc.to_json()
        self.assertEqual(json.loads(missing)['typeast']['resources'], {})
        later.write_bytes(picture('blue'))
        raw = doc.to_json()
        self.assertEqual(json.loads(raw)['typeast']['resources'], {'manuscript/later.png': digest(later.read_bytes())})
        later.unlink()
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('do not refresh a saved digest')):
            self.assertEqual(doc.to_json(), raw)

    def test_explicit_absolute_images_keep_their_binding_after_relocation(self):
        moved = self.root / 'other'
        init_workspace('.', output_dir=moved, no_input=True)
        other = moved / self.image.relative_to(self.root)
        other.write_bytes(picture('orange'))
        for target in (quote(self.image.as_posix(), safe='/:'), self.image.as_uri()):
            with self.subTest(target=target):
                original = picture('red')
                self.image.write_bytes(original)
                self.entry.write_text(f'![Source]({target})', encoding='utf8')
                raw = parse(self.entry).to_json()
                current = picture('blue')
                self.image.write_bytes(current)
                with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
                    doc = ParsedDocument.from_json(raw, config=moved / 'pyproject.toml')
                    saved = doc.to_json()
                self.assertEqual(json.loads(saved)['pandoc'], json.loads(raw)['pandoc'])
                for variant in (doc, ParsedDocument.from_json(saved, config=moved / 'pyproject.toml')):
                    progress = Mock()
                    result = render_bytes(variant, progress=progress)
                    warning, = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
                    self.assertEqual(warning.path, self.image)
                    self.assertEqual(warning.diagnostic['code'], 'resource_changed')
                    self.assertEqual(warning.diagnostic['expected_sha256'], digest(original)['sha256'])
                    self.assertEqual(warning.diagnostic['actual_sha256'], digest(current)['sha256'])
                    with ZipFile(BytesIO(result)) as package:
                        media, = [package.read(k) for k in package.namelist() if k.startswith('word/media/')]
                        self.assertEqual(media, current)

    def test_aliases_are_read_once_then_checked_separately_if_they_diverge(self):
        self.entry.write_text(f'![Absolute]({self.image.as_uri()})\n\n'
                              '![Relative](chapters/test%20image.png)\n\n'
                              f'![Duplicate]({self.image.as_uri()})', encoding='utf8')
        with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            raw = parse(self.entry).to_json()
            read.assert_called_once_with(self.image)
        moved = self.root / 'moved'
        init_workspace('.', output_dir=moved, no_input=True)
        other = moved / self.image.relative_to(self.root)
        self.image.write_bytes(picture('blue'))
        other.write_bytes(picture('green'))
        doc = ParsedDocument.from_json(raw, config=moved / 'pyproject.toml')
        doc['blocks'].reverse()
        for variant in (doc, ParsedDocument.from_json(doc.to_json(), config=moved / 'pyproject.toml')):
            progress = Mock()
            with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
                render_bytes(variant, progress=progress)
            self.assertCountEqual([c.args[0] for c in read.call_args_list], [self.image, other])
            warnings_seen = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
            self.assertCountEqual([e.path for e in warnings_seen], [self.image, other])
            self.assertTrue(all(e.diagnostic['expected_sha256'] == digest(picture('red'))['sha256']
                                for e in warnings_seen))

    def test_moved_aliases_that_converge_check_each_baseline_with_one_read(self):
        moved = self.root / 'destination'
        init_workspace('.', output_dir=moved, no_input=True)
        other = moved / self.image.relative_to(self.root)
        other.write_bytes(picture('blue'))
        self.entry.write_text(f'![Keep]({other.as_uri()})\n\n![Move](chapters/test%20image.png)', encoding='utf8')
        raw = parse(self.entry).to_json()
        doc = ParsedDocument.from_json(raw, config=moved / 'pyproject.toml')
        for blocks in (doc['blocks'], list(reversed(doc['blocks']))):
            doc['blocks'] = blocks
            progress = Mock()
            with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
                render_bytes(doc, progress=progress)
            read.assert_called_once_with(other)
            warning, = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
            self.assertEqual(warning.path, other)
            self.assertEqual(warning.diagnostic['expected_sha256'], digest(self.image.read_bytes())['sha256'])
            self.assertEqual(warning.diagnostic['actual_sha256'], digest(other.read_bytes())['sha256'])

    def test_relative_svg_file_uri_uses_the_fingerprinted_file_not_the_working_directory(self):
        name = 'Plot%20 #蓝.SVG'
        target = 'file:' + quote(name) + '?version=1'
        self.entry.write_text(f'---\nbuild: {{pre-render: [svg-rasterize]}}\n---\n![Plot]({target})', encoding='utf8')

        def svg(color):
            return (f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
                    f'<rect width="16" height="16" fill="{color}"/></svg>').encode()

        def pixel(data):
            with ZipFile(BytesIO(data)) as package:
                media, = [package.read(k) for k in package.namelist() if k.startswith('word/media/')]
            with Image.open(BytesIO(media)) as png:
                return png.convert('RGB').getpixel((8, 8))

        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        (self.root / name).write_bytes(svg('blue'))
        self.entry.with_name(name).write_bytes(svg('red'))
        saved = parse(self.entry).to_json()
        snapshot = json.loads(saved)
        self.assertEqual(snapshot['typeast']['resources'], {'manuscript/' + name: digest(svg('red'))})
        self.assertEqual(next(nodes(snapshot['pandoc'], 'Image'))[2][0], target)
        self.assertEqual(pixel(render_bytes(self.entry)), (255, 0, 0))
        self.assertEqual(pixel(render_bytes(self.restore(saved))), (255, 0, 0))

        moved = init_workspace('.', output_dir=self.root / 'copy', no_input=True)
        (moved / 'manuscript' / name).write_bytes(svg('lime'))
        restored = ParsedDocument.from_json(saved, config=moved / 'pyproject.toml')
        with self.assertWarnsRegex(UserWarning, 'resource_changed') as changed:
            self.assertEqual(pixel(render_bytes(restored)), (0, 255, 0))
        self.assertEqual(len(changed.warnings), 1)
        self.assertEqual(restored.to_json(), saved)

    def test_resume_without_creating_the_entry_directory_in_a_fresh_process(self):
        host = self.root / 'empty'
        init_workspace('.', output_dir=host, no_input=True)
        entry = self.entry.parent / 'nested/book.md'
        entry.parent.mkdir()
        entry.write_text('---\nlang: zh-CN\ndocx: {page-size: A4}\n---\nRestored without source.', encoding='utf8')
        saved = parse(entry).to_json()
        self.assertEqual(json.loads(saved)['typeast']['resources'], {})
        target = host / entry.relative_to(self.root)
        code = """from pathlib import Path
import sys
from typeast.workspace import ParsedDocument, render_bytes
doc = ParsedDocument.from_json(sys.stdin.buffer.read(), config=Path("pyproject.toml"))
sys.stdout.buffer.write(render_bytes(doc))
"""
        result = subprocess.run([sys.executable, '-I', '-c', code], input=saved.encode(),
                                cwd=host, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        doc = Document(BytesIO(result.stdout))
        self.assertEqual(doc.paragraphs[0].text, 'Restored without source.')
        self.assertAlmostEqual(doc.sections[0].page_width.cm, 21, places=1)
        self.assertFalse(target.parent.exists())

    def test_resumed_writer_uses_moved_resources_even_without_the_entry_directory(self):
        host = self.root / 'moved #1 %20'
        init_workspace('.', output_dir=host, no_input=True)
        entry = self.entry.parent / 'nested/book.md'
        entry.parent.mkdir()
        entry.write_text('---\ndocx: {reference-doc: "../assets/paper%20A.docx"}\n'
                         'bibliography: ["../assets/books%20A.bib"]\ncsl: file:../assets/style.csl\n'
                         'citation-abbreviations: ../assets/abbr.json\n---\n'
                         'See [@book].\n\n![Plot](../assets/plot%2520A.png)\n\n[Notes](../notes.md)',
                         encoding='utf8')
        folder = entry.parent.parent / 'assets'
        folder.mkdir(exist_ok=True)
        reference = Document()
        reference.sections[0].header.paragraphs[0].text = 'Portable reference'
        reference.save(folder / 'paper%20A.docx')
        files = {
            'books%20A.bib': b'@article{book,title={Right Title},author={Author},year={2025}}',
            'style.csl': pandoc(['--print-default-data-file=default.csl'], folder),
            'abbr.json': b'{"default":{"container-title":{}}}',
            'plot%20A.png': picture('blue'),
        }
        for name, data in files.items():
            (folder / name).write_bytes(data)
        saved = parse(entry).to_json()
        state = json.loads(saved)['typeast']
        self.assertEqual(len(state['resources']), 5)
        # Only the recorded files move. The original inputs and decoded aliases are decoys.
        for key, info in state['resources'].items():
            source, target = self.root / key, host / key
            self.assertEqual(info, digest(source.read_bytes()))
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(source.read_bytes())
            source.write_bytes(b'Stale input')
            if '%20' in target.name:
                target.with_name(target.name.replace('%20', ' ')).write_bytes(b'Wrong input')
        restored = ParsedDocument.from_json(saved, config=host / 'pyproject.toml')
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            data = render_bytes(restored)
        doc = Document(BytesIO(data))
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, 'Portable reference')
        self.assertIn('Right Title', '\n'.join(p.text for p in doc.paragraphs))
        with ZipFile(BytesIO(data)) as z:
            self.assertIn(files['plot%20A.png'], [z.read(k) for k in z.namelist() if k.startswith('word/media/')])
            self.assertIn(b'../notes.md', z.read('word/_rels/document.xml.rels'))
            props = z.read('docProps/custom.xml')
            self.assertIn(b'>file:../assets/style.csl<', props)
            self.assertIn(b'>../assets/abbr.json<', props)
            self.assertNotIn(host.name.encode(), props)
            self.assertNotIn(self.root.name.encode(), props)
        self.assertEqual(restored.to_json(), saved)
        self.assertFalse(restored.entry.parent.exists())

    def test_writer_keeps_literal_percent_escapes_in_bibliographies_and_reference_docs(self):
        folder = self.entry.parent
        ref = folder / 'paper%20copy.docx'
        bib = folder / 'books%23A.bib'

        def write_book(path, title):
            path.write_text(f'@article{{id,title={{{title}}},author={{Author}},year={{2025}}}}', encoding='utf8')

        def check(data, title):
            doc = Document(BytesIO(data))
            self.assertEqual(doc.sections[0].header.paragraphs[0].text, 'Selected')
            self.assertIn(title, '\n'.join(p.text for p in doc.paragraphs))

        for path, label in [(ref, 'Selected'), (folder / 'paper copy.docx', 'Decoy')]:
            template = Document()
            template.sections[0].header.paragraphs[0].text = label
            template.save(path)
        write_book(folder / 'books#A.bib', 'Decoy')

        for mode, filename in [('path', lambda p: p.name), ('relative URI', lambda p: 'file:' + quote(p.name)),
                               ('absolute URI', lambda p: p.as_uri())]:
            with self.subTest(mode=mode):
                write_book(bib, 'Selected')
                self.entry.write_text(f'---\ndocx: {{reference-doc: "{filename(ref)}"}}\n'
                                      f'bibliography: ["{filename(bib)}"]\n---\nSee [@id].', encoding='utf8')
                saved = parse(self.entry).to_json()
                snapshot = json.loads(saved)
                state = snapshot['typeast']
                self.assertEqual(toolkit.from_meta(snapshot['pandoc']['meta']['bibliography']), [filename(bib)])
                if mode == 'absolute URI':
                    expected = {path_id(p): digest(p.read_bytes()) for p in (ref, bib)}
                    self.assertEqual(state['absolute_resources'], expected)
                else:
                    expected = {'manuscript/' + p.name: digest(p.read_bytes()) for p in (ref, bib)}
                    self.assertEqual(state['resources'], expected)

                check(render_bytes(self.entry), 'Selected')
                restored = self.restore(saved)
                write_book(bib, 'Revised')
                with self.assertWarnsRegex(UserWarning, 'resource_changed.*books%23A.bib') as changed:
                    check(render_bytes(restored), 'Revised')
                self.assertEqual(len(changed.warnings), 1)
                self.assertEqual(restored.to_json(), saved)

    def test_bibliography_list_distinguishes_a_literal_escape_from_an_encoded_space(self):
        files = {'data%20set.bib': 'Literal', 'data set.bib': 'Space'}
        for name, key in files.items():
            self.entry.with_name(name).write_text(
                f'@article{{{key},title={{{key}}},author={{Writer}},year={{2026}}}}', encoding='utf8')
        for literal in ('data%20set.bib', 'file:data%2520set.bib'):
            with self.subTest(literal=literal):
                self.entry.write_text(f'---\nbibliography: ["{literal}", "file:data%20set.bib"]\n'
                                      '---\n\n[@Literal; @Space].', encoding='utf8')
                saved = parse(self.entry).to_json()
                self.assertCountEqual(json.loads(saved)['typeast']['resources'], ['manuscript/' + f for f in files])
                with warnings.catch_warnings():
                    warnings.simplefilter('error', UserWarning)
                    doc = Document(BytesIO(render_bytes(self.restore(saved))))
                refs = '\n'.join(p.text for p in doc.paragraphs)
                for title in files.values():
                    self.assertIn(title, refs)

    def test_citeproc_auxiliary_files_are_the_same_ones_as_in_the_snapshot(self):
        folder = self.entry.parent
        (folder / 'books.bib').write_bytes(b'@article{id,title={Checked},author={Author},year={2025}}')
        for key, name, data in [('csl', 'style%20A.csl', pandoc(['--print-default-data-file=default.csl'], folder)),
                                ('citation-abbreviations', 'abbr%20A.json', b'{"default":{"container-title":{}}}')]:
            with self.subTest(key=key):
                (folder / name).write_bytes(data)
                (folder / name.replace('%20', ' ')).write_bytes(b'Invalid decoy')
                self.entry.write_text(f'---\nbibliography: books.bib\n{key}: "{name}"\n---\nSee [@id].', encoding='utf8')
                saved = parse(self.entry).to_json()
                self.assertEqual(json.loads(saved)['typeast']['resources']['manuscript/' + name], digest(data))
                with ZipFile(BytesIO(render_bytes(self.restore(saved)))) as package:
                    self.assertIn(b'Checked', package.read('word/document.xml'))

    def test_file_uris_in_titles_and_writer_metadata_use_the_files_that_were_hashed(self):
        folder = self.entry.parent
        ref = folder / 'Template 新.docx'
        template = Document()
        template.sections[0].header.paragraphs[0].text = 'Reference header'
        template.save(ref)
        bib = folder / 'My books.bib'
        bib.write_text('@article{ref,title={Original},author={Author},year={2024}}', encoding='utf8')
        style = folder / 'Citation style.csl'
        style.write_bytes(pandoc(['--print-default-data-file=default.csl'], folder))
        abbr = folder / 'Abbreviations list.json'
        abbr.write_text('{"default":{"container-title":{}}}', encoding='utf8')
        self.entry.write_text('---\n'
                              f'docx: {{reference-doc: "{ref.as_uri()}"}}\n'
                              f'bibliography: ["{bib.as_uri()}"]\ncsl: "{style.as_uri()}"\n'
                              f'citation-abbreviations: "{abbr.as_uri()}"\n'
                              f'---\n% Title ![Test]({self.image.as_uri()})\n\nSee [@ref].', encoding='utf8')
        raw = parse(self.entry).to_json()
        state = json.loads(raw)
        self.assertEqual(state['typeast']['absolute_resources'], {
            path_id(p): digest(p.read_bytes()) for p in (self.image, ref, bib, style, abbr)
        })
        self.assertEqual(next(nodes(state['pandoc']['meta']['title'], 'Image'))[2][0], self.image.as_uri())
        # Absolute paths live in the original references. The extra records contain no paths.
        self.assertNotIn(str(self.root), json.dumps(state['typeast']['absolute_resources']))
        exported = self.root / 'out.json'
        with redirect_stdout(StringIO()):
            main(['parse', str(self.entry), '-o', str(exported)])
        self.assertEqual(json.loads(exported.read_bytes()), state['pandoc'])
        moved = self.root / 'moved'
        init_workspace('.', output_dir=moved, no_input=True)
        restored = ParsedDocument.from_json(raw, config=moved / 'pyproject.toml')
        bib.write_bytes(bib.read_bytes().replace(b'Original', b'Revised'))
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*My books.bib') as caught:
            data = render_bytes(restored)
        self.assertEqual(len(caught.warnings), 1)
        self.assertEqual(restored.to_json(), raw)
        with ZipFile(BytesIO(data)) as package:
            self.assertIn(b'Revised', package.read('word/document.xml'))
            self.assertIn(self.image.read_bytes(), [package.read(k) for k in package.namelist() if k.startswith('word/media/')])
            self.assertIn(b'Reference header', package.read('word/header1.xml'))

    def test_relative_file_uri_belongs_to_the_composed_chapter_after_a_move(self):
        self.part.write_text('![Local](file:test%20image.png?v=1)', encoding='utf8')
        moved = self.root / 'moved'
        init_workspace('.', output_dir=moved, no_input=True)
        # A namesake at the entry must not replace the chapter's picture.
        for root in (self.root, moved):
            (root / 'manuscript/test image.png').write_bytes(picture('yellow'))
        current = picture('navy')
        (moved / self.image.relative_to(self.root)).write_bytes(current)
        raw = parse(self.entry).to_json()
        self.assertEqual(json.loads(raw)['typeast']['resources'],
                         {'manuscript/chapters/test image.png': digest(self.image.read_bytes())})
        doc = ParsedDocument.from_json(raw, config=moved / 'pyproject.toml')
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*chapters/test image.png'):
            data = render_bytes(doc)
        with ZipFile(BytesIO(data)) as package:
            media, = [package.read(k) for k in package.namelist() if k.startswith('word/media/')]
            self.assertEqual(media, current)

    def test_local_queries_and_fragments_are_not_part_of_the_filename(self):
        sample = self.image.with_name('Plot 50% #蓝.png')
        sample.write_bytes(picture('navy'))
        encoded = toolkit.image_target(sample)
        suffix = '?revision=2#detail'
        relative = encoded.rsplit('/', 1)[1]
        targets = [relative, encoded, sample.as_uri().replace('file:///', 'file://localhost/')]
        if os.name == 'nt':
            targets += [encoded[2:], 'file://' + encoded[2:]]
        self.part.write_text('\n\n'.join(f'![Chart]({t}{suffix})' for t in targets), encoding='utf8')
        with patch.object(_resources, '_fingerprint', wraps=_resources._fingerprint) as read:
            parsed = parse(self.entry)
            # file: without a leading slash is relative to the entry.
            next(nodes(parsed, 'Image'))[2][0] = 'file:chapters/' + relative + suffix
            saved = parsed.to_json()
            read.assert_called_once_with(sample)
        raw = json.loads(saved)['pandoc']
        self.assertTrue(all(item[2][0].endswith(suffix) for item in nodes(raw, 'Image')))
        doc = self.restore(saved)
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            with ZipFile(BytesIO(render_bytes(doc))) as package:
                media = [package.read(k) for k in package.namelist() if k.startswith('word/media/')]
                self.assertEqual(media, [sample.read_bytes()])
        self.assertEqual(doc.to_json(), saved)

    def test_failed_save_does_not_adopt_an_edited_baseline(self):
        doc = parse(self.entry)
        original = doc.to_json()
        next(nodes(doc['blocks'], 'Image'))[2][0] = 'another.png'
        added = self.entry.with_name('another.png')
        added.write_bytes(picture('green'))
        doc['extra'] = object()
        with self.assertRaisesRegex(DiagnosticError, 'finite JSON'):
            doc.to_json()
        del doc['extra']
        added.write_bytes(picture('yellow'))
        self.image.write_bytes(picture('navy'))
        next(nodes(doc['blocks'], 'Image'))[2][0] = 'chapters/test%20image.png'
        self.assertEqual(doc.to_json(), original)
        next(nodes(doc['blocks'], 'Image'))[2][0] = 'another.png'
        self.assertEqual(json.loads(doc.to_json())['typeast']['resources'],
                         {'manuscript/another.png': digest(added.read_bytes())})

    def test_absolute_fingerprints_survive_json_key_sorting_in_nested_native_metadata(self):
        other = self.entry.with_name('second.png')
        other.write_bytes(picture('blue'))
        self.entry.write_text('---\nparser: artwork\n---\nText', encoding='utf8')

        def image(path):
            return {'t': 'MetaInlines', 'c': [
                {'t': 'Image', 'c': [['', [], []], [], [path.as_uri(), '']]},
            ]}

        @parser('artwork')
        def artwork(ctx):
            tree = parse_markdown(ctx.template.body, ctx.template.path.parent)
            tree['meta']['gallery'] = {'t': 'MetaMap', 'c': {'z': image(self.image), 'a': image(other)}}
            return tree

        original = {p: p.read_bytes() for p in (self.image, other)}
        with self.plugin(artwork):
            saved = json.loads(parse(self.entry).to_json())
            ordered = json.dumps(saved, sort_keys=True)
            self.assertEqual(json.loads(ordered), saved)
            with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected read')):
                restored = self.restore(ordered)
                self.assertEqual(json.loads(restored.to_json()), saved)
            with warnings.catch_warnings():
                warnings.simplefilter('error', UserWarning)
                render_bytes(restored)

            # Exchanging the bytes used to hide both changes when the keys were sorted.
            self.image.write_bytes(original[other])
            other.write_bytes(original[self.image])
            progress = Mock()
            render_bytes(self.restore(ordered), progress=progress)
            events = [c.args[0] for c in progress.on_progress_event.call_args_list if c.args[0].kind == 'warning']
            self.assertCountEqual([e.path for e in events], original)
            for event in events:
                detail = event.diagnostic
                self.assertEqual(detail['code'], 'resource_changed')
                self.assertEqual(detail['expected_sha256'], digest(original[event.path])['sha256'])
                self.assertEqual(detail['actual_sha256'], digest(event.path.read_bytes())['sha256'])

    def test_absolute_ids_follow_edited_targets_and_validate_without_reading(self):
        other = self.entry.with_name('second.png')
        other.write_bytes(picture('blue'))
        self.entry.write_text(f'![One]({self.image.as_uri()})\n\n![Two]({other.as_uri()})', encoding='utf8')
        doc = parse(self.entry)
        one, two = digest(self.image.read_bytes()), digest(other.read_bytes())
        left, right = path_id(self.image), path_id(other)
        expected = {left: one, right: two}
        doc['blocks'].reverse()
        other.write_bytes(picture('green'))
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected file read')):
            snap = json.loads(doc.to_json())
            self.assertEqual(snap['typeast']['absolute_resources'], expected)
            for bad in ([two, one], {}, {left: one}, {left: one, '0' * 64: two},
                        {**expected, 'unknown': two}, {left: dict(one, bytes=False), right: two},
                        {left: one, right: '/entry'}):
                snap['typeast']['absolute_resources'] = bad
                with self.subTest(bad=bad), self.assertRaises(DiagnosticError) as failure:
                    self.restore(json.dumps(snap))
                self.assertEqual(failure.exception.code, 'invalid_parsed_document')
                self.assertTrue(failure.exception.field.startswith('typeast.absolute_resources'))
        doc['blocks'].pop()
        raw = doc.to_json()
        self.assertEqual(json.loads(raw)['typeast']['absolute_resources'], {right: two})
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*second.png'):
            render_bytes(self.restore(raw))

    def test_absolute_ids_distinguish_identical_files_and_coalesce_path_aliases(self):
        other = self.entry.with_name('副本.png')
        other.write_bytes(self.image.read_bytes())
        uri = self.image.as_uri()
        alias = toolkit.image_target(self.image)
        if os.name == 'nt':
            alias = alias.swapcase()
        self.entry.write_text(f'![A]({uri})\n\n![B]({other.as_uri()})\n\n![A]({alias}?v=2#test)', encoding='utf8')
        raw = parse(self.entry).to_json()
        record = digest(self.image.read_bytes())
        ids = {path_id(self.image): record, path_id(other): record}
        self.assertEqual(json.loads(raw)['typeast']['absolute_resources'], ids)
        doc = self.restore(raw)
        doc['blocks'].reverse()
        self.assertEqual(json.loads(doc.to_json())['typeast']['absolute_resources'], ids)
        other.write_bytes(picture('yellow'))
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*副本') as caught:
            render_bytes(doc)
        self.assertEqual(len(caught.warnings), 1)

    def test_missing_absolute_target_gets_the_same_id_when_it_becomes_readable(self):
        doc = parse(self.entry)
        later = self.entry.with_name('later.png')
        next(nodes(doc['blocks'], 'Image'))[2][0] = later.as_uri()
        with self.assertWarnsRegex(UserWarning, 'resource_missing'):
            raw = doc.to_json()
        self.assertEqual(json.loads(raw)['typeast']['absolute_resources'], {path_id(later): None})
        restored = self.restore(raw)
        later.write_bytes(picture('navy'))
        self.assertEqual(json.loads(restored.to_json())['typeast']['absolute_resources'],
                         {path_id(later): digest(later.read_bytes())})

    def test_bad_records_are_rejected_and_unreferenced_paths_are_never_opened(self):
        snap = json.loads(parse(self.entry).to_json())
        record = digest(b'abc')
        for entry in [[], {'x': {}}, {'x': dict(record, bytes=True)}, {'x': dict(record, bytes=-1)},
                      {'x': dict(record, sha256='a' * 63)}, {'x': dict(record, sha256='Q' * 64)},
                      {'/drive': record}, {'C:/drive': record}, {'a\\b': record}]:
            snap['typeast']['resources'] = entry
            with self.subTest(entry=entry), self.assertRaises(DiagnosticError) as err:
                self.restore(json.dumps(snap))
            self.assertEqual(err.exception.code, 'invalid_parsed_document')
            self.assertTrue(err.exception.field.startswith('typeast.resources'))
        snap['typeast']['resources'] = {'unused.txt': record}
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unreferenced path')):
            render_bytes(self.restore(json.dumps(snap)))
