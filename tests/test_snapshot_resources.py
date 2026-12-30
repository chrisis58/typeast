"""Fingerprints belong to the resumable input, never to ordinary Pandoc JSON."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import warnings
from zipfile import ZipFile

from docx import Document
from PIL import Image

from typeast import DiagnosticError, hook, nodes, pandoc
from typeast.workspace import ParsedDocument, init_workspace, parse, publish, render, render_bytes
from typeast.workspace import _resources
from typeast.workspace.cli import main


def picture(color):
    stream = BytesIO()
    Image.new('RGB', (8, 8), color).save(stream, format='PNG', compress_level=0)
    return stream.getvalue()


def digest(data):
    return {'sha256': sha256(data).hexdigest(), 'bytes': len(data)}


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
