"""A parsed workspace document is reusable data, not a running engine."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from xml.etree.ElementTree import fromstring, tostring
from zipfile import ZipFile

from docx import Document

from typeast import DiagnosticError, hook, input_provider, pandoc, parser, read_source, renderer
from typeast.builtins import parse_markdown
from typeast.workspace import ParsedDocument, init_workspace, parse, publish, render, render_bytes
from typeast.workspace.cli import main


def parts(data):
    """Compare package contents independently of ZIP timestamps and creation metadata."""
    with ZipFile(BytesIO(data)) as archive:
        contents = {key: archive.read(key) for key in archive.namelist()}
    core = fromstring(contents['docProps/core.xml'])
    for node in core:
        if node.tag.endswith(('}created', '}modified')):
            node.text = ''
    contents['docProps/core.xml'] = tostring(core)
    return contents


class ParsedDocumentTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\n')

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding='utf-8')
        return path

    def plugin(self, *handlers):
        self.write('pyproject.toml', '[tool.typeast]\nplugins = [{factory="demo::Plugin"}]\n')
        plugin = SimpleNamespace(install=lambda engine: engine.register(*handlers))
        return patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin)

    def restore(self, data):
        return ParsedDocument.from_json(data, config=self.config)

    def test_pandoc_is_exactly_the_cli_document_and_typeast_owns_only_the_extra_data(self):
        entry = self.write('main.md', """---
title: 组合样例
classes: [book]
flags: [0, false, null, "", 0.25, "0", [true, 2]]
docx: {}
provide: {ink: blue}
params: {transform: {note: {size: 9}}}
build: {post-parse: [numbered-references]}
---
[First](parts/part.md){.compose #first}

[Second](parts/part.md){.compose #second}
""")
        self.write('parts/part.md', """---
classes: [chapter]
provide: {ink: green}
---
::: {.note label="author"}
~~~typeast-params
typeast: {context: {source: detail.md}}
params: {transform: {note: {size: 12}}}
~~~

See [](#energy).

:::

<div id="energy">

$$
E=mc^2
$$

</div>
""")
        original = parse(entry)
        self.assertIsInstance(original, ParsedDocument)
        data = original.to_json()
        self.assertNotIn('detail.md', json.dumps(json.loads(data)['pandoc']))
        self.assertNotIn(self.root.as_posix(), data)
        envelope = json.loads(data)
        self.assertEqual(set(envelope), {'pandoc', 'typeast'})
        output = self.root / 'standard.json'
        with redirect_stdout(StringIO()):
            main(['parse', str(entry), '-o', str(output)])
        standard = envelope['pandoc']
        self.assertEqual(standard, json.loads(output.read_bytes()))
        plain = pandoc(['-f', 'json', '-t', 'plain'], self.root, json.dumps(standard).encode())
        self.assertIn(b'Equation 2', plain)
        self.assertEqual(set(standard['meta']), {'title', 'flags'})
        self.assertNotIn('组合样例', json.dumps(envelope['typeast'], ensure_ascii=False))
        restored = self.restore(data.encode())
        self.assertEqual(restored, original)
        self.assertEqual(restored.to_json(), data)
        self.assertEqual([type(x) for x in restored['meta']['flags']], [int, bool, type(None), str, float, str, list])
        view = read_source(entry, restored)
        self.assertEqual(view.parameters, read_source(entry, original).parameters)
        a, b = view.select('Div.note')
        self.assertIsNot(a.node, b.node)
        self.assertEqual(a.node['c'][0][2], [['label', 'author']])
        for hit in (a, b):
            self.assertEqual(hit.path, self.root / 'parts/detail.md')
            self.assertEqual(hit.meta_for('transform', 'note').param('size'), 12)
            self.assertEqual(hit.meta.inject('ink', default=None), 'green')

    def test_moved_source_and_typed_div_in_a_table_footnote_keep_their_scopes(self):
        entry = self.write('main.md', """---
build: {post-parse: [move]}
---
| Note |
| ---- |
| Inline^[Footnote] |

[Child](part.md){.compose}
""")
        child = self.write('part.md', """---
provide: {ink: gold}
---
::: details
~~~typeast-params
params: {transform: {style: {weight: 2}}}
~~~

Body

:::
""")

        @hook.post_parse('move')
        def move(ctx):
            note, = ctx.select('Table Note')
            note['c'].append(ctx.ast['blocks'].pop())
            ctx.ast['summary'] = {'notes': 1}

        with self.plugin(move):
            original = parse(entry)
            data = original.to_json()
            self.assertNotIn('summary', json.loads(data)['pandoc'])
            restored = self.restore(data)
            self.assertEqual(restored['summary'], {'notes': 1})
            self.assertEqual(restored.to_json(), data)
            view = read_source(entry, restored)
            hit, = view.select('Table Note Div.details Para')
            self.assertEqual(hit.path, child)
            self.assertEqual(hit.meta.inject('ink', default=None), 'gold')
            self.assertEqual(hit.meta_for('transform', 'style').param('weight'), 2)
            self.assertEqual(parts(render_bytes(restored)), parts(render_bytes(entry)))

    def test_resume_binds_only_render_steps_and_rebuilds_scopes_and_rule_state_once(self):
        calls = []
        entry = self.write('main.md', """---
profiles: {draft: {provide: {ink: green}}}
build:
  post-parse: [normalize]
  pre-render: [stamp, omit, stamp]
  post-render: [finish]
  output-subdir: preview
  output-filename: result.docx
---
[First](chapters/part.md){.compose #first}

[Second](chapters/part.md){.compose #second}
""")
        child = self.write('chapters/part.md', """---
classes: [chapter, section]
---
::: {.note}
~~~typeast-params
params: {transform: {label: {size: 12}}}
~~~

Example

:::
""")

        @hook.post_parse('normalize')
        def normalize(ctx):
            calls.append('normalize')
            ctx.ast['meta']['visible'] = len(ctx.sources)

        @hook.pre_render('stamp')
        def stamp(ctx):
            calls.append('stamp')
            self.assertEqual(ctx.meta['visible'], 2)
            self.assertEqual([node.source_path for node in ctx.sources], [child, child])
            ctx.ast['blocks'].append({'t': 'Para', 'c': [dict(t='Str', c='Hook')]})

        @hook.pre_render('omit')
        def omit(ctx):
            self.fail('A skipped hook must not reappear on restoration')

        @renderer.transform('Div.note > Para', name='label')
        def label(ctx):
            calls.append('label')
            self.assertEqual(ctx.path, child)
            self.assertEqual(ctx.local, {})
            self.assertEqual(ctx.meta.param('size'), 12)
            self.assertEqual(ctx.meta.param('suffix'), '!')
            self.assertEqual(ctx.meta.inject('ink', default=None), 'green')
            ctx.local['suffix'] = ctx.meta.param('suffix')
            ctx.defer(lambda: ctx.node['c'].append(dict(t='Str', c=ctx.local['suffix'])))

        @renderer.write('Div.note > Para')
        def bold(ctx):
            calls.append('bold')
            self.assertEqual(ctx.local['suffix'], '!')
            ctx.native.runs[0].bold = True

        @renderer.layout('Div.chapter')
        def chapter(ctx):
            calls.append('chapter')

        @hook.post_render('finish')
        def finish(ctx):
            calls.append('finish')
            doc = Document(BytesIO(ctx.data))
            doc.add_paragraph(str(ctx.meta['visible']))
            stream = BytesIO()
            doc.save(stream)
            return stream.getvalue()

        options = dict(profile='draft', skip_hooks=('omit',),
                       overrides={'params': {'transform': {'label': {'suffix': '!'}}}})
        with self.plugin(normalize, stamp, omit, label, bold, chapter, finish):
            expected = render_bytes(entry, **options)
            wanted = calls[1:]
            self.assertEqual(wanted.count('stamp'), 2)
            self.assertEqual(wanted.count('chapter'), 2)
            self.assertEqual(wanted[-1], 'finish')
            calls.clear()
            original = parse(entry, **options)
            self.assertEqual(calls, ['normalize'])
            data = original.to_json()
            restored = self.restore(data)
            self.assertEqual(restored.profile, 'draft')
            # The input may no longer be readable. RENDER still uses its directory for resources.
            child.unlink()
            entry.unlink()
            with patch('typeast.ParameterLoader.load', side_effect=AssertionError('unexpected LOAD')), \
                    patch('typeast.engine.pipeline.RenderPipeline._parse_input', side_effect=AssertionError('reparse')):
                for doc in (original, restored, restored):
                    calls.clear()
                    progress = Mock()
                    actual = render_bytes(doc, progress=progress)
                    self.assertEqual(calls, wanted)
                    events = [call.args[0] for call in progress.on_progress_event.call_args_list]
                    self.assertEqual([e.name for e in events if e.kind == 'stage'], ['INIT', 'RENDER'])
                    self.assertEqual(parts(expected), parts(actual))
                    self.assertEqual(doc.to_json(), data)
                path = render(restored)
                self.assertEqual(path, self.root / 'output/preview/result.docx')
                self.assertEqual(parts(path.read_bytes()), parts(expected))
        self.assertEqual([p.text for p in Document(BytesIO(expected)).paragraphs if p.text],
                         ['Example!', 'Example!', 'Hook', 'Hook', '2'])

    def test_load_freezes_one_plan_while_title_and_body_remain_editable(self):
        entry = self.write('main.md', """---
title: Before
profiles:
  draft:
    build:
      pre-render: [start, omit, start]
      post-render: [finish]
      output-filename: original.docx
      read-only: false
build: {profile: draft}
---
Body
""")
        calls = []

        @hook.pre_render('start')
        def start(ctx):
            calls.append(('start', ctx.meta['title']))

        @hook.pre_render('omit')
        def omit(ctx):
            self.fail('A skipped step was scheduled again')

        @hook.post_render('finish')
        def finish(ctx):
            calls.append(('finish', ctx.meta['title']))
            return ctx.data

        with self.plugin(start, omit, finish):
            original = parse(entry, skip_hooks=('omit',), overrides={'build': {'output-subdir': 'draft'}})
            raw = original.to_json()
            envelope = json.loads(raw)
            state = envelope['typeast']
            self.assertEqual(state['schema_version'], 5)
            self.assertEqual(state['input'], {'provider': 'filesystem', 'identity': None, 'selector': None})
            self.assertEqual(state['dependencies'], [])
            self.assertNotIn('build', state['parameters'])
            self.assertNotIn('build', envelope['pandoc']['meta'])
            self.assertNotIn('pre_render', state)
            self.assertNotIn('profile', state)
            self.assertEqual(state['plan']['profile'], 'draft')
            self.assertEqual(state['plan']['build'], {
                'pre-render': ['start', 'start'], 'post-render': ['finish'],
                'output-filename': 'original.docx', 'output-subdir': 'draft', 'read-only': False,
            })
            for doc in (original, self.restore(raw)):
                self.assertEqual(doc.to_json(), raw)
                with self.assertRaises(AttributeError):
                    doc.profile = 'changed'
                with self.assertRaises(AttributeError):
                    doc.plan = None
                with self.assertRaises(AttributeError):
                    doc.plan.pre_render = ()
                doc.plan.settings()['post-render'].clear()
                self.assertEqual(doc.to_json(), raw)
                doc['meta']['title'] = 'After'
                doc['meta']['custom'] = {'nested': [0, False, None]}
                doc['blocks'][0]['c'][0]['c'] = 'Edited'
                restored = self.restore(doc.to_json())
                self.assertEqual(restored['meta'], doc['meta'])
                self.assertEqual(restored.plan, doc.plan)
                for item in (doc, restored):
                    calls.clear()
                    data = render_bytes(item)
                    self.assertEqual(calls, [('start', 'After'), ('start', 'After'), ('finish', 'After')])
                    self.assertEqual([p.text for p in Document(BytesIO(data)).paragraphs], ['After', 'Edited'])
            self.assertEqual(render(restored), self.root / 'output/draft/original.docx')
            explicit = self.root / 'explicit.docx'
            self.assertEqual(render(restored, output=explicit), explicit)
            self.assertEqual(restored.plan.settings()['output-filename'], 'original.docx')

    def test_frozen_fields_fail_before_resuming_or_serializing_a_mutated_document(self):
        entry = self.write('main.md', """---
build:
  pre-render: [start]
  post-render: [finish]
  pre-publish: [git-review]
  output-subdir: draft
  output-filename: original.docx
  read-only: true
---
Text
""")

        @hook.pre_render('start')
        def start(ctx):
            self.fail('Validate the saved plan before running a hook')

        @hook.post_render('finish')
        def finish(ctx):
            self.fail('The edited queue must never run')

        with self.plugin(start, finish):
            original = parse(entry)
            for field, change in [
                ('build.pre-render', lambda m: m['build'].update({'pre-render': []})),
                ('build.post-render', lambda m: m['build']['post-render'].clear()),
                ('build.pre-publish', lambda m: m['build']['pre-publish'].append('other')),
                ('build.output-subdir', lambda m: m['build'].pop('output-subdir')),
                ('build.output-filename', lambda m: m['build'].update({'output-filename': 'edited.docx'})),
                ('build.read-only', lambda m: m['build'].update({'read-only': 1})),
                ('build', lambda m: m.pop('build')),
                ('build.profile', lambda m: m['build'].update(profile='other')),
                ('profiles', lambda m: m.update(profiles={})),
                ('include', lambda m: m.update(include='other.yml')),
                ('parser', lambda m: m.update(parser='other')),
            ]:
                for doc in (deepcopy(original), self.restore(original.to_json())):
                    change(doc['meta'])
                    for action in (ParsedDocument.to_json, render_bytes, render):
                        with self.subTest(field=field, action=action.__name__), self.assertRaises(DiagnosticError) as err:
                            action(doc)
                        self.assertEqual((err.exception.code, err.exception.field), ('frozen_entry_config', field))
                        self.assertEqual(Path(err.exception.path), entry)
            self.assertFalse((self.root / 'output').exists())

    def test_aliases_fail_with_the_same_lexical_source_before_json_and_render(self):
        entry = self.write('book.md', '[Nested](chapters/child.md){.compose}')
        child = self.write('chapters/child.md', '::: note\n\nA **word**.\n\n:::\n')
        original = parse(entry)
        for shallow in (False, True):
            for doc in (deepcopy(original), self.restore(original.to_json())):
                body = read_source(entry, doc).select('Div.note')[0].node['c'][1]
                body.append(dict(body[0]) if shallow else body[0])
                for action in (ParsedDocument.to_json, render_bytes, render):
                    with self.subTest(shallow=shallow, action=action.__name__), self.assertRaises(DiagnosticError) as err:
                        action(doc)
                    self.assertEqual((err.exception.code, err.exception.field), ('ambiguous_node', 'blocks'))
                    self.assertEqual(Path(err.exception.path), child)
        self.assertFalse((self.root / 'output').exists())
        body = read_source(entry, original).select('Div.note')[0].node['c'][1]
        body.append(deepcopy(body[0]))
        expected = render_bytes(original)
        self.assertEqual([p.text for p in Document(BytesIO(expected)).paragraphs], ['A word.', 'A word.'])
        self.assertEqual(parts(expected), parts(render_bytes(self.restore(original.to_json()))))

    def test_consuming_a_local_parameter_fence_cannot_hide_an_alias(self):
        original = parse(self.write('main.md', 'Body'))
        fence = {'t': 'CodeBlock', 'c': [['', ['typeast-params'], []], 'typeast: {context: {source: part.md}}']}
        node = {'t': 'Div', 'c': [['', [], []], [fence]]}
        for alias in (node, {'t': 'Div', 'c': [['', [], []], [fence]]}, dict(node)):
            doc = deepcopy(original)
            doc['blocks'] = [node, alias]
            for action in (ParsedDocument.to_json, render_bytes, render):
                with self.subTest(action=action.__name__), self.assertRaises(DiagnosticError) as err:
                    action(doc)
                self.assertEqual(err.exception.code, 'ambiguous_node')
                self.assertEqual(Path(err.exception.path), self.root / 'part.md')
        original['blocks'] = [node, deepcopy(node)]
        self.assertEqual(parts(render_bytes(original)), parts(render_bytes(self.restore(original.to_json()))))
        self.assertEqual(node['c'][1], [fence])

    def test_new_schedule_is_rejected_even_when_load_has_no_build_settings(self):
        doc = parse(self.write('main.md', 'Text'))
        doc['meta']['build'] = {'post-render': []}
        for action in (ParsedDocument.to_json, render_bytes):
            with self.assertRaises(DiagnosticError) as error:
                action(doc)
            self.assertEqual(error.exception.code, 'frozen_entry_config')
            self.assertEqual(error.exception.field, 'build.post-render')

    def test_parser_native_markup_survives_a_temporary_post_parse_edit(self):
        entry = self.write('input.md', '---\nparser: special\n'
                           'build: {post-parse: [shorten], pre-render: [restore]}\n---\nText')

        @parser('special')
        def special(ctx):
            tree = parse_markdown(ctx.template.body, self.root)
            tree['meta']['title'] = dict(t='MetaInlines', c=[dict(t='Emph', c=[dict(t='Str', c='Original')])])
            return tree

        @hook.post_parse('shorten')
        def shorten(ctx):
            ctx.ast['meta']['title'] = 'Temporary'

        @hook.pre_render('restore')
        def restore(ctx):
            ctx.ast['meta']['title'] = 'Original'

        with self.plugin(special, shorten, restore):
            tree = parse(entry)
            self.assertEqual(json.loads(tree.to_json())['pandoc']['meta']['title']['c'], 'Temporary')
            expected = render_bytes(entry)
            actual = render_bytes(self.restore(tree.to_json()))
        self.assertEqual(parts(actual), parts(expected))
        self.assertTrue(Document(BytesIO(actual)).paragraphs[0].runs[0].italic)

    def test_fresh_process_relocates_the_combined_starter_without_loading_sources(self):
        first = init_workspace('.', output_dir=self.root / 'first', starter='combined', lang='zh-CN')
        second = init_workspace('.', output_dir=self.root / 'second', starter='combined', lang='zh-CN')
        entry = first / 'manuscript/main.md'
        expected = render_bytes(entry)
        payload = parse(entry).to_json().encode()
        self.assertNotIn(str(first).encode(), payload)
        (second / 'manuscript/defaults.yml').write_text('invalid: [', encoding='utf-8')
        (second / 'manuscript/main.md').write_text('Different document', encoding='utf-8')
        code = """
from pathlib import Path
import sys
from typeast import read_source
from typeast.workspace import ParsedDocument, render_bytes

tree = ParsedDocument.from_json(sys.stdin.buffer.read())
assert tree.entry == Path('manuscript/main.md').resolve()
view = read_source(tree.entry, tree)
assert any(path == Path('manuscript/chapters/overview.md').resolve() for path, _ in view.parameters)
assert not {'typeast.engine.docx_writer', 'typeast.workspace.word', 'docx'} & sys.modules.keys()
sys.stdout.buffer.write(render_bytes(tree))
"""
        result = subprocess.run([sys.executable, '-I', '-B', '-c', code], input=payload, cwd=second,
                                capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual(parts(result.stdout), parts(expected))

    def test_wrong_schema_broken_scopes_and_plain_pandoc_are_not_accepted(self):
        entry = self.write('book.md', '---\ntitle: Original\n---\n[Child](child.md){.compose}')
        self.write('child.md', 'Text')
        payload = parse(entry).to_json()
        ordinary = json.loads(payload)['pandoc']
        cases = [
            lambda x: x['typeast'].update(schema_version=True),
            lambda x: x['typeast'].update(schema_version=999),
            lambda x: x['typeast'].update(schema_version=1),
            lambda x: x['typeast'].update(schema_version=2),
            lambda x: x['typeast'].update(schema_version=3),
            lambda x: x['typeast'].update(schema_version=4),
            lambda x: x['typeast'].update(input=None),
            lambda x: x['typeast']['input'].update(provider=None),
            lambda x: x['typeast']['input'].update(provider='archive::other'),
            lambda x: x['typeast']['input'].update(selector=' '),
            lambda x: x['typeast']['input'].update(identity='without-selector'),
            lambda x: x['typeast']['input'].update(selector='pin', identity=False),
            lambda x: x['typeast'].pop('dependencies'),
            lambda x: x['typeast'].pop('plan'),
            lambda x: x['typeast']['plan'].update(profile=[]),
            lambda x: x['typeast']['plan']['build'].update({'pre-render': 'step'}),
            lambda x: x['typeast']['plan']['build'].update({'post-render': [None]}),
            lambda x: x['typeast']['plan']['build'].update({'post-parse': ['late']}),
            lambda x: x['typeast']['plan']['build'].update({'output-filename': '../outside'}),
            lambda x: x['typeast']['parameters'].update(build={}),
            lambda x: x['typeast']['parameters'].update(title='Different'),
            lambda x: x['typeast']['meta_order'].append('title'),
            lambda x: x['typeast']['native_meta'].update(title={'t': 'MetaBool', 'c': 'true'}),
            lambda x: x['typeast'].update(input={'provider': 'abc'}),
            lambda x: x['typeast']['plan'].update(rule_overrides=[['after', 'note']]),
            lambda x: x['typeast'].update(entry='C:/external.md'),
            lambda x: x['typeast']['scopes'].append(None),
            lambda x: x['typeast']['scopes'][0].update(params=None),
            lambda x: x['typeast']['scopes'][0].update(source='/outside.md'),
            lambda x: x['typeast']['extra'].update(blocks=[]),
            lambda x: x['pandoc']['blocks'][0].update(t='bad'),
        ]
        with patch('typeast.workspace.pipeline.initialize_workspace', side_effect=AssertionError('must not run')):
            for edit in cases:
                with self.subTest(edit=edit):
                    data = json.loads(payload)
                    edit(data)
                    with self.assertRaises(DiagnosticError) as caught:
                        self.restore(json.dumps(data))
                    self.assertTrue(caught.exception.field)
            for data in (b'\xff', '{"pandoc": {}, "pandoc": {}}', '[]', json.dumps(ordinary)):
                with self.subTest(data=data), self.assertRaises(DiagnosticError) as caught:
                    self.restore(data)
                self.assertEqual(caught.exception.code, 'invalid_parsed_document')
            with self.assertRaises(DiagnosticError):
                render_bytes(ordinary)

    def test_old_snapshot_explains_versions_and_how_to_regenerate(self):
        entry = self.write('main.md', '# Same source')
        data = json.loads(parse(entry).to_json())
        expected = data['typeast']['schema_version']
        data['typeast']['schema_version'] = expected - 1
        with self.assertRaises(DiagnosticError) as caught:
            self.restore(json.dumps(data))
        error = caught.exception
        self.assertEqual((error.code, error.field), ('invalid_parsed_document', 'typeast.schema_version'))
        self.assertIn(f'expected {expected}', error.message)
        self.assertIn(f'got {expected - 1}', error.message)
        self.assertIn('parse(', error.hint)
        self.assertIn('to_json()', error.hint)
        self.assertEqual(self.restore(parse(entry).to_json())['blocks'][0]['t'], 'Header')

    def test_edited_live_ast_is_validated_before_reading_output_settings(self):
        doc = parse(self.write('main.md', 'Text'))
        del doc['meta']
        for invalid in (None, 42):
            if invalid is not None:
                doc['meta'] = invalid
            with self.subTest(meta=invalid), self.assertRaises(DiagnosticError) as raised:
                render(doc)
            self.assertEqual(raised.exception.code, 'invalid_ast')
            self.assertEqual(raised.exception.field, 'meta')
        self.assertFalse((self.root / 'output').exists())

    def test_unrepresentable_source_location_is_rejected_before_export(self):
        child = self.write('child.md', 'Text')
        doc = parse(self.write('main.md', '[Child](child.md){.compose}'))
        # On Windows relpath falls back to an absolute name for another drive.
        with patch('typeast.workspace.document.source_name',
                   side_effect=lambda path, root: 'X:/child.md' if path == child else 'main.md'):
            with self.assertRaises(DiagnosticError) as error:
                doc.to_json()
        self.assertEqual(error.exception.code, 'invalid_parsed_document')
        self.assertEqual(error.exception.field, 'typeast.scopes[0].source')

    def test_lossy_or_non_json_fields_are_diagnosed_on_serialization(self):
        doc = parse(self.write('main.md', 'Text'))
        for value in (object(), (1, 2), {1: True}, float('nan'), float('inf')):
            with self.subTest(value=value):
                doc['meta']['custom'] = value
                with self.assertRaises(DiagnosticError) as caught:
                    doc.to_json()
                self.assertEqual(caught.exception.code, 'invalid_parsed_document')
                self.assertIn('custom', caught.exception.field)

    def test_restore_cannot_change_parse_options_or_silently_publish(self):
        doc = self.restore(parse(self.write('main.md', 'Text')).to_json())
        for kwargs in [dict(profile='draft'), dict(input='git::HEAD'), dict(skip_hooks=['other']),
                       dict(overrides={'title': 'changed'}), dict(config=self.config)]:
            with self.subTest(kwargs=kwargs), self.assertRaises(DiagnosticError) as error:
                render_bytes(doc, **kwargs)
            self.assertEqual(error.exception.code, 'invalid_parsed_options')
        for command in (parse, publish):
            with self.subTest(command=command), self.assertRaises(DiagnosticError) as error:
                command(doc)
            self.assertEqual(error.exception.code, 'invalid_parsed_document')
        self.assertFalse((self.root / 'output').exists())

    def test_missing_hook_when_rebinding_fails_before_writing_a_docx(self):
        entry = self.write('main.md', '---\nbuild: {pre-render: [required]}\n---\nText')

        @hook.pre_render('required')
        def required(ctx):
            self.fail('Parse must stop before pre-render')

        with self.plugin(required):
            data = parse(entry).to_json()
        self.write('pyproject.toml', '[tool.typeast]\n')
        with self.assertRaises(DiagnosticError) as error:
            render(self.restore(data))
        self.assertEqual(error.exception.field, 'build.pre-render')
        self.assertEqual(Path(error.exception.path), entry)
        self.assertIn('required', error.exception.message)
        self.assertFalse((self.root / 'output').exists())

    def test_edited_snapshot_rejects_new_files_from_a_different_provider_revision(self):
        entry = self.write('entry.md', 'Text')
        calls = []

        @input_provider('archive')
        @contextmanager
        def archive(host, name):
            calls.append(name)
            if len(calls) == 1:
                yield host.pin('first')
            else:
                # Reject the wrong version before opening its config or reading files.
                yield host.relocate(self.root / 'missing').pin('different')

        with self.plugin(archive):
            doc = parse(entry, input='archive::latest')
            raw = doc.to_json()
            doc['meta']['bibliography'] = 'new.bib'
            with patch('typeast.workspace._resources._fingerprint', side_effect=AssertionError('wrong input')):
                with self.assertRaises(DiagnosticError) as failure:
                    doc.to_json()
            self.assertEqual(failure.exception.code, 'input_mismatch')
            self.assertEqual(failure.exception.input, {'provider': 'archive', 'identity': 'different'})
            del doc['meta']['bibliography']
            self.assertEqual(doc.to_json(), raw)
            self.assertEqual(calls, ['latest', 'latest'])

    def test_provider_can_reopen_by_selector_but_must_return_the_same_identity(self):
        entry = self.write('entry.md', 'Text')
        identities = ['edition-5', 'edition-5', 'edition-6']
        selectors = []

        @input_provider('archive')
        @contextmanager
        def archive(host, name):
            selectors.append(name)
            yield host.pin(identities.pop(0))

        with self.plugin(archive):
            saved = parse(entry, input='archive::current').to_json()
            restored = self.restore(saved)
            self.assertEqual(Document(BytesIO(render_bytes(restored))).paragraphs[0].text, 'Text')
            with self.assertRaises(DiagnosticError) as raised:
                render_bytes(restored)
            self.assertEqual(raised.exception.code, 'input_mismatch')
        self.assertEqual(selectors, ['current'] * 3)
