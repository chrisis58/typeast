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

from typeast import DiagnosticError, hook, nodes, pandoc, toolkit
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
        for target in (self.image.as_posix().replace(' ', '%20'), self.image.as_uri()):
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
        self.assertEqual(len(state['typeast']['absolute_resources']), 5)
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

    def test_absolute_slots_follow_edited_targets_and_validate_without_reading(self):
        other = self.entry.with_name('second.png')
        other.write_bytes(picture('blue'))
        self.entry.write_text(f'![One]({self.image.as_uri()})\n\n![Two]({other.as_uri()})', encoding='utf8')
        doc = parse(self.entry)
        one, two = digest(self.image.read_bytes()), digest(other.read_bytes())
        doc['blocks'].reverse()
        other.write_bytes(picture('green'))
        with patch.object(_resources, '_fingerprint', side_effect=AssertionError('unexpected file read')):
            snap = json.loads(doc.to_json())
            self.assertEqual(snap['typeast']['absolute_resources'], [two, one])
            for bad in ([], {}, [one], [one, two, two], [dict(one, bytes=False), two], [one, '/entry']):
                snap['typeast']['absolute_resources'] = bad
                with self.subTest(bad=bad), self.assertRaises(DiagnosticError) as failure:
                    self.restore(json.dumps(snap))
                self.assertEqual(failure.exception.code, 'invalid_parsed_document')
                self.assertTrue(failure.exception.field.startswith('typeast.absolute_resources'))
        doc['blocks'].pop()
        restored = self.restore(doc.to_json())
        with self.assertWarnsRegex(UserWarning, 'resource_changed.*second.png'):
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
