"""Named DOCX/Word postprocessing honors the effective entry queue."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from docx import Document
from typeast import DiagnosticError, RenderEngine, hook, toolkit
from typeast.workspace import publish, render_bytes, WorkspaceEngine
from typeast.builtins.git_input import snapshot as git_snapshot
from typeast.workspace.word import update_with_word


class PostprocessQueueTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'plugins = [{ factory = "example::plugin" }]\n')

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf-8', newline='\n')
        return path

    def baseline(self):
        self.write('entry.md', 'Previous content.')
        for args in (('init', '-q'), ('add', 'entry.md', 'pyproject.toml'),
                     ('-c', 'user.name=Synthetic', '-c', 'user.email=fixture@example.invalid',
                      'commit', '-qm', 'Synthetic baseline')):
            subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)

    def plugin(self, *callbacks):
        return patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options:
                     SimpleNamespace(install=lambda engine: engine.register(*callbacks)))

    def test_profiles_merge_config_and_replace_pipeline_lists(self):
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\ndefaults = "defaults.yml"\n')
        self.write('defaults.yml', """build:
  output-filename: Default
  post-parse: [blank-compact]
  pre-publish: [git-review]
profiles:
  selected:
    build:
      output-filename: 'Named [profile]'
""")
        source = self.write('entry.md', """---
profiles:
  draft:
    build:
      output-filename: Draft
    parser: composable-markdown
  selected:
    build:
      post-parse: []
      pre-publish: []
    parser: composable-markdown
---
文 字
""")
        draft = publish(source, profile='draft')
        self.assertEqual(draft.name, 'Draft.docx')
        self.assertEqual(Document(draft).paragraphs[0].text, '文字')
        output = publish(source, profile='selected', skip_hooks={'git-review'})
        self.assertEqual(output.name, 'Named [profile].docx')
        self.assertEqual(Document(output).paragraphs[0].text, '文 字')
        draft_report = json.loads(draft.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertEqual(Path(draft_report['output']), draft)

    def test_profile_configuration_errors_precede_document_processing(self):
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\n')
        for config, options, expected in (
            ('profiles: {}', {'profile': 'missing'}, 'unknown build profile'),
            ('profiles: [draft]', {}, 'profiles must be a mapping'),
            ('profiles: {draft: false}', {}, 'profiles.draft must be a mapping'),
            ('preprocess: []', {}, 'move top-level preprocess to build.pre-parse'),
            ('postprocess: []', {}, 'move top-level postprocess to build.post-render'),
            ('profiles: {draft: {build: {post-render: [missing]}}}',
             {'profile': 'draft'}, 'unknown postprocessor'),
            ('profiles: {draft: {build: {pre-parse: [missing]}}}',
             {'profile': 'draft'}, 'Unknown preprocessor'),
        ):
            with self.subTest(config=config):
                source = self.write('entry.md', f'---\n{config}\n---\n[Missing](missing.md){{.compose}}')
                with self.assertRaisesRegex(ValueError, expected):
                    publish(source, skip_hooks={'git-review'}, **options)

    def test_registered_order_does_not_control_byte_and_word_handoffs(self):
        events = []

        def byte(name, declaration=hook.pre_publish):
            @declaration(name)
            def run(ctx):
                events.append(name)
                return ctx.data + name.encode()
            return run

        document = object()

        def word(name):
            @hook.pre_publish(name, requires_word=True)
            def run(ctx):
                self.assertIs(ctx.document, document)
                ctx.report['name'] = name
                events.append(name)
                return ctx.data + name.encode()
            return run

        @hook.pre_publish('layout', requires_word=True, layout=True)
        def layout(ctx):
            self.assertIsNone(ctx.document)
            ctx.report['pages'] = 42
            events.append('layout-factory')
            self.assertTrue(ctx.data.endswith(b'plain-aonce-aonce-bplain-b'))
            def stable(saved, document):
                events.append('layout-pass')
                return None
            return stable

        def update(data, *, actions=(), pagination=None, refresh=True, **kwargs):
            if pagination is not None:
                self.assertTrue(refresh)
                self.assertFalse(actions)
                self.assertIsNone(pagination(data, None))
                self.assertIsNone(pagination(data, None))
                return data + b'layout', {'status': 'passed', 'pagination': 'passed', 'pages': 41}
            self.assertFalse(refresh)
            events.append(f'open-{len(actions)}')
            for action in actions:
                data = action(data, document)
            return data, {'status': 'not-applicable', 'word_actions': len(actions), 'timings_seconds': {'start': 1}}

        entry = self.write('entry.md', '---\nbuild:\n  post-render: [plain-a]\n  pre-publish: [once-a, once-b, plain-b, layout, final]\nprofiles: {draft: {build: {pre-publish: [once-a, plain-b]}}}\n---\nEntry')
        handlers = [byte('final'), layout, byte('plain-b'),
                    word('once-b'), word('once-a'), byte('plain-a', hook.post_render)]
        with self.plugin(*handlers), patch('typeast.workspace.word.update_with_word', side_effect=update):
            output = publish(entry, skip_hooks={'git-review'})
            self.assertEqual(events, ['plain-a', 'open-2', 'once-a', 'once-b', 'plain-b',
                                      'layout-factory', 'layout-pass', 'layout-pass', 'final'])
            self.assertTrue(output.read_bytes().endswith(b'plain-aonce-aonce-bplain-blayoutfinal'))
            report = json.loads(output.with_suffix('.build.json').read_bytes())
            steps = report['hooks']['pre-publish']
            self.assertEqual([next(iter(step)) for step in steps], ['once-a', 'once-b', 'plain-b', 'layout', 'final'])
            first, second = steps[0]['once-a'], steps[1]['once-b']
            self.assertEqual(first['report'], {'name': 'once-a'})
            self.assertEqual(second['report'], {'name': 'once-b'})
            self.assertEqual(first['word_session']['word_actions'], 2)
            self.assertEqual(first['word_session']['timings_seconds'], {'start': 1})
            self.assertNotIn('word_session', second)
            self.assertEqual(steps[3]['layout']['report'], {'pages': 42, 'status': 'passed', 'pagination': 'passed'})
            events.clear()
            output = publish(entry, profile='draft', skip_hooks={'git-review'})
            self.assertEqual(events, ['plain-a', 'open-1', 'once-a', 'plain-b'])
            self.assertTrue(output.read_bytes().endswith(b'plain-aonce-aplain-b'))

    def test_only_entry_queue_runs_and_empty_list_disables_defaults_and_legacy_word(self):
        events = []

        @hook.post_render('parent')
        def parent(ctx):
            events.append('parent')
            return ctx.data

        @hook.post_render('child')
        def child(ctx):
            events.append('child')
            return ctx.data

        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'defaults = "defaults.yml"\n'
                                     'plugins = [{ factory = "example::plugin" }]\n')
        self.write('defaults.yml', 'build:\n  post-render: [parent]\n')
        self.write('child.md', '---\nbuild:\n  post-render: [child]\n---\nChild')
        with self.plugin(child, parent), patch('typeast.workspace.word.update_with_word') as word:
            entry = self.write('entry.md', '[Child](child.md){.compose}')
            publish(entry, skip_hooks={'git-review'})
            self.assertEqual(events, ['parent'])
            events.clear()
            self.write('child.md', '---\nbuild:\n  post-render: [not-registered-here]\n---\nChild')
            entry = self.write('entry.md', '---\nbuild:\n  post-render: []\n'
                               '---\n[Child](child.md){.compose}')
            publish(entry, skip_hooks={'git-review'})
            self.assertEqual(events, [])
            with self.assertRaisesRegex(ValueError, "unknown postprocessor 'not-registered-here'"):
                publish(self.root / 'child.md', skip_hooks={'git-review'})
            word.assert_not_called()

    def test_unknown_and_malformed_queue_are_reported_before_word(self):
        for queue, expected in [('unknown', 'post-render must be a list'),
                                ('[true]', 'post-render item 1 must be nonempty text'),
                                ('[unregistered]', "unknown postprocessor 'unregistered'")]:
            with self.subTest(queue=queue), self.plugin(), patch('typeast.workspace.word.update_with_word') as word:
                source = self.write('entry.md', f'---\nbuild:\n  post-render: {queue}\n---\nText')
                with self.assertRaisesRegex(ValueError, expected):
                    publish(source, skip_hooks={'git-review'})
                word.assert_not_called()

    def test_explicit_git_review_runs_at_selected_position(self):
        calls = []

        @hook.post_render('before')
        def before(ctx):
            calls.append('before')
            return ctx.data + b'before'

        @hook.pre_publish('after')
        def after(ctx):
            calls.append('after')
            self.assertTrue(ctx.data.endswith(b'before-review'))
            return ctx.data

        def compare(baseline, data, **kwargs):
            calls.append('compare')
            self.assertTrue(data.endswith(b'before'))
            return data + b'-review', {}

        self.baseline()
        entry = self.write('entry.md', '---\nbuild:\n  post-render: [before]\n  pre-publish: [git-review, after]\n---\nEntry')
        with self.plugin(after, before), patch('typeast.builtins.compare_docx', side_effect=compare):
            publish(entry, overrides={'params': {'hook': {'git-review': {'base': 'HEAD'}}}})
        self.assertEqual(calls, ['before', 'compare', 'after'])

    def test_git_review_receives_preceding_word_output(self):
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\n')
        self.baseline()
        source = self.write('entry.md', '---\nbuild: {pre-publish: [word-update, git-review]}\n---\nText')
        with patch('typeast.workspace.word.update_with_word',
                   side_effect=lambda data, **kw: (data + b'word', {'status': 'passed'})), \
                patch('typeast.builtins.compare_docx', side_effect=lambda base, data, **kw: (data, {})) as compare:
            publish(source, overrides={'params': {'hook': {'git-review': {'base': 'HEAD'}}}})
        self.assertTrue(compare.call_args.args[1].endswith(b'word'))

    def test_default_registration_scopes_do_not_schedule_steps(self):
        entry = self.write('entry.md', 'Text')
        render = RenderEngine()
        workspace = WorkspaceEngine(self.root, entry, config={})
        for engine in (render, workspace):
            self.assertIn('running-title', [r.declaration.name for r in engine.rules])
        self.assertEqual(set(render._hooks), {'blank-compact', 'numbered-references', 'svg-rasterize'})
        self.assertEqual(workspace._hooks.keys() - render._hooks.keys(),
                         {'git-review', 'word-update', 'close-output', 'export-pdf', 'open-output'})
        workspace._load(entry)
        self.assertEqual(workspace.post_render + workspace.pre_publish + workspace.post_publish, ())

    def test_memory_render_stops_at_post_render_without_writing(self):
        entry = self.write('entry.md', '---\nbuild: {post-render: [finish], pre-publish: [unknown], '
                           'post-publish: [missing]}\n---\nText')

        @hook.post_render('finish')
        def finish(ctx):
            return ctx.data + b'finished'

        with self.plugin(finish):
            self.assertTrue(render_bytes(entry).endswith(b'finished'))
        self.assertFalse((self.root / 'output').exists())

    def test_docx_hooks_isolate_inputs_and_local_reports(self):
        entry = self.write('entry.md', '''---
settings: {color: blue}
build:
  post-render: [start]
  pre-publish: [observe, write, write]
---
Text
''')
        calls = []
        writes = []

        @hook.post_render('start')
        def start(ctx):
            self.assertIsInstance(ctx.data, bytes)
            public = {key for key in vars(ctx) if not key.startswith('_')}
            self.assertEqual(public, {'data', 'log', 'report', 'meta'})
            self.assertTrue(callable(ctx.warn))
            ctx.report['count'] = 1
            return ctx.data

        @hook.pre_publish('observe', read_only=True)
        def observe(ctx):
            self.assertEqual(ctx.writers, ('write', 'write'))
            self.assertEqual(ctx.meta['settings'], {'color': 'blue'})
            calls.append(ctx.destination)
            return ctx.data

        @hook.pre_publish('write')
        def write(ctx):
            self.assertIsNone(ctx.document)
            self.assertEqual(ctx.meta['settings'], {'color': 'blue'})
            self.assertFalse(ctx.report)
            ctx.meta['settings'].clear()
            self.assertFalse(hasattr(ctx, 'build_fields'))
            writes.append(ctx.entry)
            ctx.report['n'] = len(writes)
            return ctx.data

        with self.plugin(start, observe, write):
            output = publish(entry, skip_hooks={'git-review'})
        self.assertEqual(calls, [output])
        report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf8'))
        self.assertNotIn('count', report)
        self.assertEqual(report['hooks']['post-render'][0]['start']['report']['count'], 1)
        records = report['hooks']['pre-publish']
        self.assertEqual([r['write']['report']['n'] for r in records[1:]], [1, 2])

    def test_read_only_hook_declaration_is_enforced(self):
        @hook.pre_publish('observe', read_only=True)
        def observe(ctx):
            return ctx.data + b'unexpected'

        source = self.write('entry.md', '---\nbuild: {pre-publish: [observe]}\n---\nText')
        with self.plugin(observe), self.assertRaisesRegex(DiagnosticError, 'read_only=True') as caught:
            publish(source)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension), ('read_only_violation', 'pre-publish', 'observe'))
        self.assertFalse((self.root / 'output').exists())
        with self.assertRaisesRegex(ValueError, 'only byte hooks'):
            hook.pre_publish('unsafe', requires_word=True, read_only=True)

    def test_empty_named_queue_skips_automatic_git_diff_and_rejects_explicit_request(self):
        def git(*args):
            return subprocess.run(['git', '-C', str(self.root), *args],
                                  check=True, capture_output=True)

        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')
        source = self.write('entry.md', '---\nbuild:\n  post-render: []\n---\nHistorical text.')
        git('init', '-q')
        git('add', 'entry.md', 'pyproject.toml')
        git('-c', 'user.name=Synthetic', '-c', 'user.email=fixture@example.invalid',
            'commit', '-qm', 'Synthetic baseline')
        self.write('entry.md', '---\nbuild:\n  post-render: []\n---\nCurrent text.')
        with patch('typeast.builtins.git_input.snapshot', wraps=git_snapshot) as snapshot:
            output = publish(source)
            report = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
            self.assertNotIn('git_diff', report)
            self.assertEqual(Document(output).paragraphs[0].text, 'Current text.')
            with self.assertRaisesRegex(ValueError, 'git-review is not scheduled'):
                publish(source, overrides={'params': {'hook': {'git-review': {'base': 'HEAD'}}}})
            self.write('entry.md', '---\nbuild:\n  pre-publish: [git-review]\n  finalize-with-word: false\n---\n[Missing](missing.md){.compose}')
            with self.assertRaisesRegex(ValueError, 'unknown option finalize-with-word'):
                publish(source, overrides={'params': {'hook': {'git-review': {'base': 'HEAD'}}}})
            snapshot.assert_not_called()

    def test_named_word_action_does_not_bypass_word_on_plain_document(self):
        data = BytesIO()
        Document().save(data)
        with patch('typeast.workspace.word.os.name', 'posix'):
            with self.assertRaisesRegex(RuntimeError, 'requires Windows desktop Word'):
                update_with_word(data.getvalue(), refresh=False, actions=(lambda saved, document: None,))

    def test_entry_metadata_does_not_depend_on_which_hooks_run(self):
        seen = []

        @hook.pre_publish('observe')
        def observe(ctx):
            meta = ctx.meta
            self.assertNotIn('docx', meta)
            seen.append(toolkit.plain(meta['custom']))
            return ctx.data

        source = self.write('entry.md', '---\nbuild: {pre-publish: [observe]}\n'
                            'custom: base\nprofiles: {edition: {custom: override}}\n'
                            'docx: {page-size: A4}\n---\n[Child](child.md){.compose}')
        self.write('child.md', '---\ncustom: child\n---\nText.')
        plugin = SimpleNamespace(install=lambda engine: engine.register(observe))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *args: plugin):
            publish(source, profile='edition', skip_hooks={'git-review'})
        self.assertEqual(seen, ['override'])
