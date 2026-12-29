"""The effective entry is shared by the engine, workspace commands and publication hooks."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from docx import Document

from typeast import DiagnosticError, RenderEngine, hook, parser, render_docx, renderer, toolkit
from typeast.builtins import parse_markdown
from typeast.workspace import WorkspaceEngine, parse, inspect_pipeline, publish, render_bytes
from typeast.workspace.cli import main


class EntryOptionsTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.write('pyproject.toml', '[tool.typeast]\ndefaults = "defaults.yml"\n'
                                      'plugins = [{factory = "sample::Plugin"}]\n')
        self.write('defaults.yml', '{}\n')
        self.extensions = []
        plugin = SimpleNamespace(install=lambda engine: engine.register(*self.extensions),
                                 prepare_markdown=lambda *_: self.fail('Implicit plugin method ran'))
        loader = patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin)
        loader.start()
        self.addCleanup(loader.stop)

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_default_profile_and_entry_snapshot_agree_across_consumers(self):
        seen = []

        @hook.pre_parse('normalize')
        def normalize(ctx):
            return replace(ctx.template, params={**ctx.template.params, 'label': 'normalized'})

        @parser('custom')
        def custom(ctx):
            seen.append(('parser', ctx.profile))
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @hook.post_parse('stamp')
        def stamp(ctx):
            ctx.ast['meta']['details'] = {'status': 'parsed'}
            ctx.ast['blocks'].append({'t': 'Para', 'c': [{'t': 'Str', 'c': 'Stamp'}]})

        @hook.pre_render('ready')
        def ready(ctx):
            ctx.ast['meta']['details']['status'] = 'ready'

        @renderer.transform('.note', name='note', when='leave')
        def note(ctx):
            self.assertEqual(ctx.meta['label'], 'normalized')
            self.assertEqual(ctx.meta['details']['status'], 'ready')
            self.assertEqual(ctx.meta.inject('theme', default=None), 'local')
            return None

        @hook.pre_publish('observe')
        def observe(ctx):
            self.assertEqual(ctx.meta.inject('theme', default=None), 'local')
            seen.append(('before', ctx.profile, dict(ctx.meta)))
            # A later hook must get its own copy, including nested containers.
            ctx.meta['details'].clear()
            return ctx.data

        @hook.post_publish('audit')
        def audit(ctx):
            seen.append(('after', ctx.profile))

        self.extensions += [normalize, custom, stamp, ready, note, observe, audit]
        self.write('defaults.yml', """profiles:
  draft:
    label: default
    provide: {theme: default}
    build: {output-subdir: default, post-publish: []}
""")
        src = self.write('source.md', """---
build: {profile: draft}
profiles:
  draft:
    parser: custom
    classes: [note]
    label: original
    provide: {theme: local}
    build:
      output-subdir: preview
      pre-parse: [normalize]
      post-parse: [stamp]
      pre-render: [ready]
      pre-publish: [observe, observe]
      post-publish: [audit]
---
Text
""")
        snapshots = []
        for profile in (None, 'draft'):
            with self.subTest(profile=profile):
                plan = inspect_pipeline(src, profile=profile)
                self.assertEqual(plan['profile'], 'draft')
                self.assertEqual(plan['queues']['post-publish'], ['audit'])
                self.assertEqual(plan['queues']['post-parse'], ['stamp'])
                with redirect_stdout(StringIO()) as console:
                    main(['parse', str(src), '--json'] + (['--profile', profile] if profile else []))
                self.assertEqual(json.loads(console.getvalue())['profile'], 'draft')
                seen.clear()
                docx = publish(src, skip_hooks={'git-review'}, profile=profile)
                self.assertEqual(docx.parent, self.root / 'output/preview')
                self.assertEqual([p.text for p in Document(docx).paragraphs], ['Text', 'Stamp'])
                report = json.loads(docx.with_suffix('.build.json').read_bytes())
                self.assertEqual(report['build_profile'], 'draft')
                self.assertEqual(seen.pop(0), ('parser', 'draft'))
                self.assertEqual([(s, p) for s, p, *_ in seen],
                                 [('before', 'draft'), ('before', 'draft'), ('after', 'draft')])
                for _, _, meta in seen[:2]:
                    self.assertEqual(meta['label'], 'normalized')
                    self.assertEqual(meta['details'], {'status': 'ready'})
                    self.assertNotIn('provide', meta)
                    self.assertNotIn('profiles', meta)
                    self.assertNotIn('typeast', meta)
                    snapshots.append(meta)
        self.assertTrue(all(meta == snapshots[0] for meta in snapshots))

    def test_selector_sees_all_profile_names_once_and_can_force_base_settings(self):
        self.write('defaults.yml', 'build: {profile: draft}\nprofiles: {draft: {title: Draft}}\n')
        self.write('config.yml', 'profiles: {final: {title: Final}}\n')
        self.write('part.md', '---\nprofiles: {part: {}}\n---\nContent')
        entry = self.write('entry.md', '---\ninclude: config.yml\ntitle: Plain\nprofiles: {entry: {}}\n'
                           '---\n[Part](part.md){.compose}')
        overrides = {'profiles': {'other': {'title': 'Other'}}, 'build': {'profile': 'other'}}
        for selected, title in ((None, 'Plain'), ('final', 'Final'), ('other', 'Other')):
            seen = []

            def choose(available):
                self.assertIsInstance(available, frozenset)
                seen.append(available)
                return selected

            with self.subTest(selected=selected):
                data = render_bytes(entry, profile=choose, overrides=overrides)
                self.assertEqual(seen, [{'draft', 'final', 'entry', 'other'}])
                self.assertEqual(Document(BytesIO(data)).paragraphs[0].text, title)
        self.assertEqual(inspect_pipeline(entry, overrides=overrides)['profile'], 'other')
        self.assertEqual(inspect_pipeline(entry)['profile'], 'draft')

    def test_selector_does_not_relax_validation_or_enable_snapshot_options(self):
        entry = self.write('entry.md', 'Text')
        for selection, code in [('absent', 'unknown_profile'), (' ', 'invalid_profile'), (False, 'invalid_profile')]:
            with self.subTest(selection=selection), self.assertRaises(DiagnosticError) as caught:
                parse(entry, profile=lambda available: selection)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaisesRegex(TypeError, 'historical'):
            render_bytes(entry, historical=True)

    def test_defaults_include_profile_and_cli_merge_once_at_the_entry(self):
        self.write('defaults.yml', 'build: {profile: draft, read-only: true}\n'
                                   'profiles: {draft: {title: draft}, final: {title: final}}\n'
                                   'article: {items: [default], defaults: 1}\n')
        self.write('included.yml', 'article: {shared: included, defaults: 2}\n')
        seen = []

        @renderer.transform('.sample', name='sample', when='leave')
        def sample(ctx):
            seen.append(dict(ctx.meta))
            return None

        self.extensions.append(sample)
        self.write('leaf.md', '---\nclasses: [sample]\ntitle: local\nbuild: {profile: other}\n'
                              'profiles: {final: {tag: local}}\n---\nBody')
        entry = self.write('entry.md', '---\ninclude: included.yml\narticle: {shared: entry}\n'
                           'profiles:\n  final:\n    article: {shared: final}\n---\n[Leaf](leaf.md){.compose}')
        self.assertEqual(inspect_pipeline(entry)['profile'], 'draft')
        args = {'build': {'profile': 'final', 'read-only': False, 'post-render': []},
                'classes': ['sample'], 'title': 'cli', 'article': {'items': [], 'ok': False, 'v': 0}}
        before = deepcopy(args)
        tree = parse(entry, overrides=args)
        self.assertEqual(tree['meta']['title'], 'cli')
        self.assertEqual(tree['meta']['article']['shared'], 'final')
        self.assertFalse(seen)
        self.assertEqual(inspect_pipeline(entry, profile='draft', overrides=args)['profile'], 'draft')
        self.assertTrue(render_bytes(entry, overrides=args).startswith(b'PK'))
        self.assertEqual(seen[0], {'title': 'local', 'tag': 'local'})
        self.assertEqual(seen[1], {'title': 'cli', 'article': {'defaults': 2, 'shared': 'final',
                                                               'items': [], 'ok': False, 'v': 0}})
        self.assertEqual(args, before)
        seen.clear()
        flags = ['--set', 'build.profile=final', '--set', 'build.read-only=false', '--set', 'classes=[sample]',
                 '--set', 'title=old', '--set', 'title=cli', '--set', 'article.items=[]',
                 '--set', 'article.ok=false', '--set', 'article.v=0']
        with redirect_stdout(StringIO()) as output:
            main(['inspect', 'pipeline', str(entry), '--json', *flags])
        plan = json.loads(output.getvalue())
        self.assertEqual((plan['profile'], plan['output_read_only'], plan['classes']), ('final', False, ['sample']))
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main(['render', str(entry), *flags])
        self.assertEqual(seen[1]['article'], {'defaults': 2, 'shared': 'final', 'items': [], 'ok': False, 'v': 0})
        self.assertEqual(seen[1]['title'], 'cli')
        self.assertEqual(inspect_pipeline(entry)['profile'], 'draft')

    def test_parse_stops_before_ast_hooks_and_keeps_pending_queues(self):
        events = []

        @hook.pre_parse('source')
        def transform(ctx):
            events.append('source')
            return replace(ctx.template, body='Changed')

        @hook.post_parse('append')
        def append(ctx):
            events.append('append')
            ctx.ast['blocks'].append({'t': 'Para', 'c': [{'t': 'Str', 'c': 'Tail'}]})

        @hook.pre_render('finish')
        def finish(ctx):
            events.append('finish')

        self.extensions += [transform, append, finish]
        source = self.write('source.md', '---\nbuild:\n  pre-parse: [source]\n  post-parse: [append]\n'
                            '  pre-render: [finish]\n---\nBody')
        engine = WorkspaceEngine(self.root, source)
        tree = engine.parse(source, overrides={'title': 'Editor'}, source_base=self.root.parent)
        self.assertEqual(toolkit.plain(tree['blocks']), 'Changed')
        self.assertEqual(events, ['source'])
        self.assertEqual(toolkit.plain(tree['meta']['title']), 'Editor')
        context = tree['meta']['typeast']['c']['context']['c']
        self.assertEqual(toolkit.plain(context['source']), source.relative_to(self.root.parent).as_posix())
        build = tree['meta']['build']['c']
        self.assertNotIn('pre-parse', build)
        self.assertEqual(toolkit.plain(build['post-parse']), 'append')
        self.assertEqual(toolkit.plain(build['pre-render']), 'finish')
        self.write('defaults.yml', 'build: {profile: edit}\nprofiles: {edit: {build: {output-subdir: changed}}}')
        path = publish(source, overrides={'title': 'Editor'}, skip_hooks={'git-review'})
        self.assertEqual(path.parent.name, 'changed')
        self.assertEqual([p.text for p in Document(path).paragraphs], ['Editor', 'Changed', 'Tail'])
        self.assertEqual(events, ['source', 'source', 'append', 'finish'])

    def test_parse_and_workspace_progress_use_the_selected_profile(self):
        source = self.write('source.md', '---\nprofiles: {compact: {build: {post-parse: [blank-compact]}}}\n'
                                         '---\n示 例\n')
        tree = RenderEngine().parse(source, profile='compact', overrides={'title': 'One=Two'})
        self.assertEqual(toolkit.plain(tree['meta']['build']['c']['post-parse']), 'blank-compact')
        self.assertEqual(toolkit.plain(tree['blocks']), '示 例')
        self.assertEqual(toolkit.plain(tree['meta']['title']), 'One=Two')
        for mode in ('rich', 'plain'):
            with self.subTest(mode=mode), redirect_stderr(StringIO()) as log, redirect_stdout(StringIO()):
                main(['publish', str(source), '--skip-hook', 'git-review', '--progress', mode,
                      '--set', 'build.profile=compact', '--set', 'build.output-filename=sample'])
                self.assertIn('compact', log.getvalue())
        self.assertEqual(Document(self.root / 'output/sample.docx').paragraphs[0].text, '示例')

    def test_cli_and_api_match_for_nested_yaml_and_explicit_runtime_options(self):
        self.write('config.yml', 'build: {profile: default}\nprofiles: {default: {}, proof: {title: Draft}}\n')
        source = self.write('doc.md', '---\ninclude: config.yml\nbuild: {profile: proof}\n---\nContent')
        self.assertEqual(inspect_pipeline(source)['profile'], 'proof')
        expected = {'label': 'false', 'date': '2026-01-01', 'items': [1, False, None], 'meta': {'deep': 'yes'}}
        calls = []

        @renderer.transform('.typed', name='typed', when='leave')
        def typed(ctx):
            self.assertEqual(ctx.meta['custom'], expected)
            calls.append(ctx.meta['title'])
            return None

        @hook.pre_publish('record')
        def record(ctx):
            opt = ctx.meta
            self.assertNotIn('build', opt)
            self.assertEqual(opt['custom'], expected)
            self.assertEqual(ctx.profile, 'proof')
            return ctx.data

        self.extensions += [typed, record]
        flags = ['--set', 'classes=[typed]', '--set', 'custom.label="false"', '--set', 'custom.date=2026-01-01',
                 '--set', 'custom.items=[1, false, null]', '--set', 'custom.meta={deep: yes}',
                 '--set', 'build.pre-publish=[git-review, record]', '--set', 'build.output-filename=ignored']
        with redirect_stdout(StringIO()) as check_json:
            main(['parse', str(source), '--json', *flags])
        self.assertEqual(json.loads(check_json.getvalue())['profile'], 'proof')
        dest = self.root / 'selected.docx'
        with redirect_stdout(StringIO()) as plan_json:
            main(['inspect', 'pipeline', str(source), '--json', '--skip-hook', 'git-review', '-o', str(dest), *flags])
        plan = json.loads(plan_json.getvalue())
        self.assertEqual(plan['queues']['pre-publish'], ['record'])
        self.assertEqual(plan['output'], str(dest))
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main(['publish', str(source), '-o', str(dest), '--skip-hook', 'git-review', *flags])
        self.assertTrue(dest.is_file())
        opts = {'custom': expected, 'classes': ['typed'], 'build': {'pre-publish': ['git-review', 'record']}}
        publish(source, skip_hooks={'git-review'}, overrides=opts)
        self.assertTrue(render_docx(source, engine=RenderEngine(typed), overrides=opts).startswith(b'PK'))
        self.assertEqual(calls, ['Draft'] * 3)
        self.assertEqual(opts['build']['pre-publish'], ['git-review', 'record'])

    def test_invalid_options_fail_with_structured_diagnostics(self):
        entry = self.write('entry.md', 'Body')
        for arg in ('empty', 'a..b=false', '=1', 'a=[', 'x={a: 1, a: 2}', 'x=!!binary a'):
            with self.subTest(arg=arg), redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit):
                main(['parse', str(entry), '--json', '--set', arg])
            self.assertEqual(json.loads(out.getvalue())['diagnostics'][0]['code'], 'invalid_override')
        for value in (False, '', 1, None):
            with self.subTest(value=value), self.assertRaises(DiagnosticError) as raised:
                parse(entry, overrides={'build': {'profile': value}})
            self.assertEqual(raised.exception.code, 'invalid_profile')
        for arg in ('nope', {1: 2}, {'nested': {1: 3}}):
            with self.subTest(arg=arg), self.assertRaises(DiagnosticError):
                parse(entry, overrides=arg)
        with self.assertRaisesRegex(DiagnosticError, 'unknown build profile'):
            parse(entry, overrides={'build': {'profile': 'absent'}})
        bad = self.write('bad.md', '---\nprofiles: {draft: {build: {profile: final}}}\n---\nText')
        with self.assertRaises(DiagnosticError) as err:
            parse(bad)
        self.assertEqual(err.exception.field, 'profiles.draft.build.profile')

    def test_direct_overrides_are_isolated_and_select_parser(self):
        @parser('test')
        def custom(ctx):
            return parse_markdown(ctx.template.params['text'], ctx.template.path.parent)

        src = self.write('entry.md', '---\nprofiles: {one: {text: One}}\n---\nBody')
        engine = RenderEngine(custom)
        opts = {'parser': 'test', 'build': {'profile': 'one'}}
        self.assertEqual(toolkit.plain(engine.render(src, overrides=opts)['blocks']), 'One')
        self.assertEqual(toolkit.plain(engine.parse(src, overrides={**opts, 'text': 'Two'})['blocks']), 'Two')
        self.assertEqual(toolkit.plain(engine.render(src)['blocks']), 'Body')
        self.assertIsNone(engine.effective_profile)

    def test_scheduling_fields_cannot_be_changed_after_loading(self):
        @hook.post_render('first')
        def first(ctx):
            return ctx.data

        def change(params):
            params['build']['post-render'].append('first')

        @hook.pre_parse('rewrite')
        def rewrite(ctx):
            params = dict(ctx.template.params)
            change(params)
            return replace(ctx.template, params=params)

        @parser('alter')
        def alter(ctx):
            change(ctx.template.params)
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @hook.post_parse('reschedule')
        def reschedule(ctx):
            ctx.ast['meta']['build']['read-only'] = 1

        @hook.pre_render('replace')
        def replace_all(ctx):
            ctx.ast['meta'] = {'label': 'oops'}

        @hook.pre_render('add-profile')
        def add_profile(ctx):
            ctx.ast['meta']['profiles'] = {'other': {}}

        self.extensions += [first, rewrite, alter, reschedule, replace_all, add_profile]
        for stage, name, field in [('pre-parse', 'rewrite', 'build.post-render'),
                                   ('parser', 'alter', 'build.post-render'),
                                   ('post-parse', 'reschedule', 'build.read-only'),
                                   ('pre-render', 'replace', 'build'),
                                   ('pre-render', 'add-profile', 'profiles')]:
            with self.subTest(stage=stage, name=name):
                selector = 'parser: alter\n' if stage == 'parser' else ''
                queue = '' if selector else f'  {stage}: [{name}]\n'
                path = self.write('source.md', f'---\n{selector}build:\n{queue}'
                                  '  post-render: [first]\n  read-only: true\n---\nBody')
                with self.assertRaises(DiagnosticError) as caught:
                    render_bytes(path)
                self.assertEqual(caught.exception.code, 'frozen_entry_config')
                self.assertEqual(caught.exception.field, field)
                self.assertIn(name, str(caught.exception))
                self.assertEqual(caught.exception.path, str(path))
