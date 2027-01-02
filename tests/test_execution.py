'''Document-wide hooks, explicit Pandoc Div bindings and execution records.'''
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import DiagnosticError, RenderEngine, RenderPipeline, hook, nodes, renderer, toolkit
from typeast.workspace import parse, configure_pandoc, inspect_pipeline, publish


class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.write('pyproject.toml', '[tool.typeast]\n'
                                     'source-root = "."\n'
                                     'plugins = [{ factory = "sample::plugin" }]\n')

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf-8', newline='\n')
        return path

    @contextmanager
    def install(self, *steps):
        plugin = SimpleNamespace(install=lambda engine: engine.register(*steps))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: plugin):
            yield

    def test_build_report_records_exports_per_invocation_separately_from_report(self):
        @renderer.transform('.frame', name='frame', when='leave')
        def frame(ctx):
            ctx.report['count'] = 1
            ctx.section.export({'title': '反馈', 'flags': [False, None, 3]})
            return None

        @renderer.transform('.empty', name='empty', when='leave')
        def empty(ctx):
            return None

        source = self.write('doc.md', '---\nclasses: [frame]\n---\n::: {.empty}\nBody\n:::')
        with self.install(frame, empty):
            output = publish(source, skip_hooks={'git-review'})
        data = json.loads(output.with_suffix('.build.json').read_text('utf8'))
        self.assertEqual(data['renderer']['write'], [])
        self.assertEqual(data['renderer']['layout'], [])
        record = next(r for r in data['renderer']['transform'] if r['identifier'] == 'transform::frame')
        self.assertEqual(record['exports'], {'title': '反馈', 'flags': [False, None, 3]})
        self.assertEqual(record['report'], {'count': 1})
        self.assertNotIn('exports', data['renderer']['transform'][0])

    def test_renderer_report_keeps_stage_order_and_layout_scopes_in_both_snapshots(self):
        snapshots = []

        @renderer.transform('Para', name='note')
        def transform(ctx):
            ctx.report['text'] = toolkit.plain(ctx.node)
            ctx.defer(lambda: ctx.report.update(ready=True))

        @renderer.write('Para', name='note')
        def write(ctx):
            ctx.report['text'] = ctx.native.text

        @renderer.layout(':root', name='note')
        def layout(ctx):
            ctx.report['section'] = ctx.section_index

        @hook.post_publish('snapshot')
        def snapshot(ctx):
            snapshots.append(json.loads(ctx.build_report.read_bytes()))

        entry = self.write('doc.md', '---\nbuild: {post-publish: [snapshot]}\n---\nFirst\n\nSecond')
        with self.install(transform, write, layout, snapshot):
            output = publish(entry)
        snapshots.append(json.loads(output.with_suffix('.build.json').read_bytes()))
        self.assertEqual([data['status'] for data in snapshots], ['running', 'completed'])
        for data in snapshots:
            self.assertTrue({'rules', 'layouts'}.isdisjoint(data))
        calls = snapshots[0]['renderer']
        self.assertEqual(calls, snapshots[1]['renderer'])
        self.assertEqual(list(calls), ['definitions', 'transform', 'write', 'layout'])
        definitions = calls['definitions']
        executed = {c['identifier'] for stage in ('transform', 'write') for c in calls[stage]}
        executed.update(name for scope in calls['layout'] for name in scope)
        self.assertEqual(set(definitions), executed)
        self.assertEqual(definitions['transform::note']['when'], 'enter')
        self.assertEqual(definitions['layout::note']['selector'], ':root')
        for identifier, definition in definitions.items():
            self.assertEqual(identifier, f"{definition['stage']}::{definition['name']}")
            fields = {'stage', 'name', 'key', 'plugin', 'selector'}
            if definition['stage'] == 'transform':
                fields.add('when')
            self.assertEqual(set(definition), fields)
        for stage in ('transform', 'write'):
            for record in calls[stage]:
                definition = definitions[record['identifier']]
                self.assertEqual(definition['stage'], stage)
                self.assertTrue(set(definition).isdisjoint(record))
                self.assertNotIn('id', record)
                self.assertEqual(record['status'], 'completed')
            notes = [c for c in calls[stage] if c['identifier'] == f'{stage}::note']
            self.assertEqual([c['report']['text'] for c in notes], ['First', 'Second'])
            if stage == 'transform':
                self.assertTrue(all(c['report']['ready'] and c['deferred']['count'] == 1 for c in notes))
        scope, = calls['layout']
        self.assertEqual(scope['layout::note']['sections'], [0])
        self.assertEqual(scope['layout::note']['report'], {'0': {'section': 0}})

    def test_nested_div_rules_match_recursively(self):
        source = self.write('doc.md', '''Intro

::::: {#box .style .frame kind="note"}

:::: {.ordinary}

::: {.mark}
Hello
:::

::::

:::::

::: {.other}
Untouched
:::
''')
        seen = []

        @renderer.transform('.mark', name='mark', when='leave')
        def mark(ctx):
            seen.append(('mark', toolkit.plain(ctx.node['c'][1])))
            ctx.node['c'][1][0]['c'][0]['c'] = 'New'
            return None

        @renderer.transform('.frame', name='frame', when='leave')
        def frame(ctx):
            seen.append((toolkit.plain(ctx.meta['kind']), toolkit.plain(ctx.node['c'][1])))
            return None

        with self.install(frame, mark):
            plan = inspect_pipeline(source)
            self.assertEqual({r['name'] for r in plan['rules']}, {'running-title', 'page-defaults', 'frame', 'mark'})
            self.assertEqual(seen, [])
        engine = RenderEngine(frame, mark)
        doc = engine.render(source)
        self.assertEqual(seen, [('mark', 'Hello'), ('note', 'New')])
        attrs = [attr for attr, _ in nodes(doc['blocks'], 'Div')]
        self.assertEqual(attrs, [['box', ['style', 'frame'], [['kind', 'note']]],
                                 ['', ['ordinary'], []], ['', ['mark'], []], ['', ['other'], []]])
        snapshot = engine.trace.renderer_report()
        self.assertEqual(snapshot, engine.trace.renderer_report())
        self.assertEqual(snapshot['definitions']['transform::frame']['when'], 'leave')
        mark_call, frame_call, root = snapshot['transform']
        self.assertNotIn('id', mark_call)
        self.assertEqual(frame_call['id'], 'box')
        self.assertEqual(root['index'], 0)
        self.assertNotIn('report', frame_call)
        # Publication must not strip the matches used for in-memory diagnostics.
        self.assertEqual([(r['name'], r['id']) for r in engine.trace.rules],
                         [('mark', ''), ('frame', 'box'), ('running-title', '')])

    def test_report_lists_every_occurrence_in_execution_order(self):
        self.write('leaf.md', '---\nclasses: [chapter]\n---\n'
                   ':::: {.frame}\n\n> ::: {.note}\n> Nested\n> :::\n\n::::\n\n'
                   '::: {.note}\nSibling\n:::\n')
        self.write('plain.md', 'Plain\n')
        entry = self.write('book.md', '[A](leaf.md){.compose}\n\n[B](plain.md){.compose}\n\n[C](leaf.md){.compose}\n')
        calls = []

        @renderer.transform('.chapter', name='chapter', when='leave')
        def chapter(ctx):
            calls.append('chapter')
            ctx.report['chapter'] = True
            return None

        @renderer.transform('.frame', name='frame', when='leave')
        def frame(ctx):
            calls.append('frame')
            return None

        @renderer.transform('.note', name='note', when='leave')
        def note(ctx):
            calls.append(toolkit.plain(ctx.node['c'][1]))
            ctx.report['text'] = toolkit.plain(ctx.node['c'][1])
            return None

        with self.install(chapter, frame, note):
            output = publish(entry)
        data = json.loads(output.with_suffix('.build.json').read_text(encoding='utf8'))
        self.assertEqual(calls, ['Nested', 'frame', 'Sibling', 'chapter'] * 2)
        records = data['renderer']['transform']
        expected = ['note', 'frame', 'note', 'chapter'] * 2 + ['running-title']
        self.assertEqual([row['identifier'] for row in records], ['transform::' + name for name in expected])
        notes = [row['report']['text'] for row in records if row['identifier'] == 'transform::note']
        self.assertEqual(notes, ['Nested', 'Sibling'] * 2)
        self.assertEqual(len({row['index'] for row in records}), len(records))
        self.assertNotIn('transform', data['hooks'])
        for row in records[:-1]:
            self.assertEqual(row['source'], 'leaf.md')
            self.assertEqual(row['status'], 'completed')
            if row['identifier'] == 'transform::chapter':
                self.assertEqual(row['report'], {'chapter': True})

    def test_transform_elapsed_excludes_children_and_deferred_work(self):
        source = self.write('doc.md', '---\nclasses: [outer]\n---\n::: {.inner}\nText\n:::\n')
        now = 0

        def advance(seconds):
            nonlocal now
            now += seconds

        @renderer.transform('.outer', name='outer', when='leave')
        def outer(ctx):
            advance(2)
            ctx.defer(lambda: advance(11))
            return None

        @renderer.transform('.inner', name='inner', when='leave')
        def inner(ctx):
            advance(5)
            return None

        engine = RenderEngine(outer, inner)
        with patch('typeast.engine.execution.perf_counter', new=lambda: now):
            engine.render(source)
        inner, outer, _ = engine.trace.rules
        self.assertEqual((inner['elapsed_seconds'], outer['elapsed_seconds'], now), (5, 2, 18))
        self.assertEqual(outer['deferred']['elapsed_seconds'], 11)

    def test_failed_child_preserves_tree_without_running_parent(self):
        source = self.write('doc.md', '---\nclasses: [outer]\n---\n::: {.broken}\nText\n:::\n')

        @renderer.transform('.outer', name='outer', when='leave')
        def outer(ctx):
            self.fail('unreachable')

        @renderer.transform('.broken', name='broken', when='leave')
        def broken(ctx):
            ctx.report['count'] = 1
            raise ValueError('invalid content')

        engine = RenderEngine(outer, broken)
        with self.assertRaisesRegex(ValueError, 'invalid content'):
            engine.render(source)
        child, = engine.trace.rules
        self.assertEqual(child['status'], 'failed')
        self.assertIn('invalid content', child['error'])
        self.assertEqual(child['report'], {'count': 1})
        engine.render(self.write('next.md', 'OK'))
        next_root, = engine.trace.rules
        self.assertEqual(next_root['name'], 'running-title')

    def test_nested_yaml_parameters_are_local(self):
        source = self.write('nested.md', ''':::: {.card kind="warning"}

```{.yaml .typeast-params}
tags: [important, urgent]
icon: {name: alert, size: 16}
collapsible: true
```

::: {.card}

```typeast-params
tags: [inner]
collapsible: false
```

Text

:::

::::
''')
        seen = []

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            seen.append((dict(ctx.meta), toolkit.plain(ctx.node['c'][1])))
            self.assertIsNone(ctx.meta.inject('tags', default=None))
            return None

        engine = RenderEngine(card)
        with self.install(card):
            parse(source)
            rules = inspect_pipeline(source)['rules']
            self.assertEqual(next(r['matches'] for r in rules if r['name'] == 'card'), 2)
        self.assertEqual(seen, [])
        result = engine.render(source)
        self.assertEqual(list(nodes(result['blocks'], 'CodeBlock')), [])
        self.assertEqual(seen, [
            ({'tags': ['inner'], 'collapsible': False}, 'Text'),
            ({'kind': 'warning', 'tags': ['important', 'urgent'],
              'icon': {'name': 'alert', 'size': 16}, 'collapsible': True}, 'Text'),
        ])

    def test_yaml_examples_and_unbound_or_late_parameter_blocks_remain_content(self):
        source = self.write('examples.md', '''::: {.markdown}

```yaml
ordinary: example
```

```{.yaml .typeast-params}
later: example
```

:::

::: {.ordinary}

```{.yaml .typeast-params}
unbound: example
```

:::
''')
        result = RenderEngine().render(source)
        self.assertEqual([text for _, text in nodes(result['blocks'], 'CodeBlock')],
                         ['ordinary: example', 'later: example'])

    def test_yaml_parameters_on_assembly_parts_preserve_typed_overrides(self):
        source = self.write('source.md', '''::: {#note .card kind="tip"}

```{.yaml .typeast-params}
enabled: false
tags: [example]
```

Body

:::
''')
        seen = []

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            seen.append((toolkit.plain(ctx.meta['kind']), ctx.meta['tags'],
                         ctx.meta['enabled'], toolkit.plain(ctx.node['c'][1])))
            return None

        engine = RenderEngine(card)
        parent = self.write('parent.md', '[Child](source.md){.compose}\n')
        for path in (source, parent):
            engine.render(path)
        self.assertEqual(seen, [('tip', ['example'], False, 'Body')] * 2)

    def test_selected_profile_applies_to_each_instance_without_sharing_local_edits(self):
        self.write('leaf.md', '''---
classes: [card]
look: {color: red, border: true}
items: [one]
build: {post-parse: [bad]}
profiles:
  draft:
    look: {color: blue}
    items: []
    build: {pre-render: [bad]}
---
::: {.card tag="simple"}

```{.yaml .typeast-params}
text: "**literal** [text](a)"
id-code: "001"
build: {pre-publish: [bad]}
profiles:
  draft: {tag: revised, count: 3, build: {pre-parse: [bad]}}
```

Text

:::
''')
        entry = self.write('book.md', '''---
title: Book
profiles:
  draft:
    title: Draft
    provide: {edition: Draft}
    build: {post-parse: [observe]}
---
[Child](leaf.md){.compose}

[Again](leaf.md){.compose}
''')
        seen = []

        @hook.post_parse('observe')
        def observe(ctx):
            self.assertEqual(ctx.ast['meta']['title'], 'Draft')
            first, second = ctx.sources
            self.assertIsNot(first.params, second.params)
            self.assertEqual(first.params['look'], {'color': 'blue', 'border': True})
            first.params['look']['color'] = 'green'
            first.params['items'].append('only first')

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            self.assertEqual(ctx.path, self.root / 'leaf.md')
            self.assertEqual(ctx.meta.inject('edition', default=None), 'Draft')
            self.assertIsNone(ctx.meta.inject('look', default=None))
            seen.append(ctx.meta)
            return None

        engine = RenderEngine(card, observe)
        engine.build_profile = 'draft'
        with self.install(card, observe):
            plan = inspect_pipeline(entry, profile='draft')
            self.assertEqual(plan['queues']['post-parse'], ['observe'])
            self.assertEqual(next(r['matches'] for r in plan['rules'] if r['name'] == 'card'), 4)
        engine.render(entry)
        with self.assertRaisesRegex(ValueError, "Unknown preprocessor: 'observe'"):
            RenderEngine(card).render(entry, profile='draft')
        engine.render(entry)
        nested = {'text': '**literal** [text](a)', 'id-code': '001', 'tag': 'revised', 'count': 3}
        self.assertEqual(seen, [
            nested, {'look': {'color': 'green', 'border': True}, 'items': ['only first']},
            nested, {'look': {'color': 'blue', 'border': True}, 'items': []},
        ] * 2)

    def test_manual_nested_sources_and_relative_resources_resolve_in_their_own_scope(self):
        source = self.write('root.md', ''':::: {.panel}

```{.yaml .typeast-params}
typeast: {context: {source: "sub/leaf.md"}}
```

::: {.panel}

```{.yaml .typeast-params}
typeast: {context: {source: "more/file.md"}}
```

[Link](notes.md#item) ![Pic](photo.png)

:::

::::
''')
        paths = []

        @renderer.transform('.panel', name='panel', when='leave')
        def panel(ctx):
            paths.append(ctx.path.relative_to(self.root).as_posix())
            self.assertEqual(ctx.meta, {})
            image, = nodes(ctx.node['c'][1], 'Image')
            self.assertTrue(image[2][0].endswith('/sub/more/photo.png'))
            return None

        engine = RenderEngine(panel)
        tree = engine.render(source)
        link, = nodes(tree['blocks'], 'Link')
        self.assertEqual((source.parent / link[2][0]).resolve(), self.root / 'sub/more/notes.md#item')
        self.assertEqual(paths, ['sub/more/file.md', 'sub/leaf.md'])

    def test_invalid_local_profile_and_source_fail_during_parse(self):
        for values in ('typeast: {context: {source: false}}', 'typeast: {context: []}',
                       'profiles: {draft: {renderer: other}}', 'profiles: [draft]'):
            with self.subTest(values=values):
                source = self.write('bad.md', '::: {.markdown}\n\n'
                                    f'```typeast-params\n{values}\n```\n\n:::\n')
                with self.assertRaisesRegex(ValueError, 'typeast'):
                    RenderEngine().parse(source)

    def test_yaml_type_only_edits_and_adjacent_example(self):
        source = self.write('typed.md', """---
build: {post-parse: [edit]}
---
::: {.card}

```typeast-params
number: 1
flags: [0]
size: 2
text: 'TrUe'
```

:::

::: {.card}

```typeast-params
build: {}
```

```typeast-params
example: x
```

:::
""")
        @hook.post_parse('edit')
        def edit(ctx):
            first, second = ctx.select('.card')
            first.params.update(number=True, flags=[False], size=2.0)
            first.params['copied'] = first.params['flags']

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            if 'number' in ctx.meta:
                self.assertIs(ctx.meta['number'], True)
                self.assertIs(ctx.meta['flags'][0], False)
                self.assertIs(ctx.meta['copied'][0], False)
                self.assertIsInstance(ctx.meta['size'], float)
                self.assertEqual(ctx.meta['text'], 'TrUe')
            else:
                self.assertEqual(ctx.meta, {})
                self.assertEqual(ctx.node['c'][1][0]['c'][1], 'example: x')
            return None

        engine = RenderEngine(card, edit)
        engine.render(source)

    def test_reference_definitions_keep_their_file_inside_local_source_override(self):
        for name in ('sub', 'defs'):
            (self.root / name).mkdir()
        self.write('sub/a.md', """::: {.markdown}

```typeast-params
typeast: {context: {source: more/file.md}}
```

[Local](own.md) [Remote][x] ![Remote][img]

:::
""")
        self.write('defs/b.md', '[x]: remote.md\n[img]: pic.png\n')
        source = self.write('book.md', '[A](sub/a.md){.compose}\n\n[B](defs/b.md){.compose}\n')
        engine = RenderEngine()
        blocks = engine.render(source)['blocks']
        self.assertEqual([t[0] for _, _, t in nodes(blocks, 'Link')], ['sub/more/own.md', 'defs/remote.md'])
        self.assertEqual([t[0] for _, _, t in nodes(blocks, 'Image')],
                         [toolkit.image_target(self.root.resolve() / 'defs/pic.png')])

    def test_invalid_yaml_parameters_fail_before_dispatch(self):
        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            self.fail('invalid parameters should fail before dispatch')

        with self.install(card):
            for yaml in ('kind: warning', 'classes: [markdown]', 'nested: {a: 1, a: 2}',
                         'bad: [', '- list', 'null', 'bad: !!bool wrong', 'x: !!set {a: null}', 'nested: {1: value}', 'loop: &self [*self]'):
                with self.subTest(yaml=yaml):
                    source = self.write('broken.md', '::: {.card kind="tip"}\n\n'
                                        f'```{{.yaml .typeast-params}}\n{yaml}\n```\n\n:::\n')
                    for run in (parse, inspect_pipeline, RenderEngine(card).render):
                        with self.assertRaises(DiagnosticError) as error:
                            run(source)
                        self.assertEqual(error.exception.code, 'invalid_params')
                        self.assertEqual(error.exception.field, 'typeast-params')
                        self.assertEqual(error.exception.path, str(source))
                        if '*self' in yaml:
                            self.assertIn('block line 1, column 14', error.exception.message)
                            self.assertIsNone(error.exception.line)
                            self.assertIsNone(error.exception.column)

    def test_div_rule_preserves_attributes_and_typed_params(self):
        source = self.write('source.md', '::: {#note .card kind="tip"}\n\n```{.yaml .typeast-params}\nimportant: true\n```\n\nBody\n:::\n')
        seen = []

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            seen.append((toolkit.plain(ctx.meta['kind']), ctx.meta['important']))
            return None

        engine = RenderEngine(card)
        engine.render(source)
        self.assertEqual(seen, [('tip', True)])

    def test_source_rule_reads_final_div_attributes_without_stale_metadata(self):
        self.write('leaf.md', 'Example\n')
        source = self.write('book.md', '---\nbuild: {post-parse: [first], pre-render: [second]}\n'
                            '---\n[Leaf](leaf.md){.compose}\n')
        seen = []

        @hook.post_parse('first')
        def first(ctx):
            attrs = ctx.sources[0]['c'][0]
            attrs[1].append('card')
            attrs[2].append(['kind', 'before'])

        @hook.pre_render('second')
        def second(ctx):
            ctx.sources[0]['c'][0][2][0][1] = 'after'

        @renderer.transform('.card', name='card', when='leave')
        def card(ctx):
            seen.append(toolkit.plain(ctx.meta['kind']))
            return None

        engine = RenderEngine(first, second, card)
        with patch.object(engine, '_scan', wraps=engine._scan) as scan:
            engine.render(source)
        # Parse, two AST hooks and the final tree for Write and Layout.
        self.assertEqual(scan.call_count, 4)
        tree = engine.parse(source)
        self.assertNotIn('before', str(tree['blocks']))
        self.assertNotIn('after', str(tree['blocks']))
        nested = self.write('nested.md', '[Book](book.md){.compose}\n')
        engine.render(nested)
        # A composed child cannot schedule its own AST hooks.
        self.assertEqual(seen, ['after'])

    def test_ast_metadata_replacement_reaches_next_step_and_transform(self):
        self.write('leaf.md', '---\nclasses: [leaf]\nvalue: original\n---\nBody\n')
        seen = []

        @hook.post_parse('change')
        def change(ctx):
            ctx.ast['meta'] = {**ctx.ast['meta'], 'value': 'updated', 'provide': {'value': 'updated'}}
            for source in ctx.sources:
                source.params['value'] = 'updated'

        @hook.pre_render('observe')
        def observe(ctx):
            self.assertEqual(ctx.meta['value'], 'updated')
            for source in ctx.sources:
                self.assertEqual(source.params['value'], 'updated')

        @renderer.transform('.leaf', name='leaf', when='leave')
        def leaf(ctx):
            seen.append((toolkit.plain(ctx.meta['value']), ctx.meta.inject('value', default=None)))
            return None

        engine = RenderEngine(change, observe, leaf)
        for binding, body in [('parser: composable-markdown', '[child](leaf.md){.compose}'), ('classes: [leaf]', 'Body')]:
            source = self.write('root.md', f'---\n{binding}\nvalue: original\n'
                                'build: {post-parse: [change], pre-render: [observe]}\n---\n' + body)
            engine.render(source)
        self.assertEqual(seen, [('updated', 'updated')] * 2)

    def test_invalid_replacement_parameters_fail_in_the_responsible_hook(self):
        self.write('leaf.md', 'Body')
        source = self.write('root.md', '---\nbuild: {post-parse: [invalid]}\n---\n[child](leaf.md){.compose}')

        @hook.post_parse('invalid')
        def invalid(ctx):
            ctx.sources[0].params = []

        engine = RenderEngine(invalid)
        with self.assertRaisesRegex(ValueError, 'parameters.*mapping'):
            engine.render(source)
        self.assertEqual(engine.trace.hooks['post-parse'][0]['invalid']['status'], 'failed')

    def test_custom_markdown_bound_method_and_reset_before_failed_load(self):
        class Plugin:
            @renderer.transform('.markdown', name='markdown', when='leave')
            def markdown(self, ctx):
                ctx.report['bound'] = True
                return None

        from typeast.builtins import composable_markdown
        engine = RenderPipeline(composable_markdown, Plugin().markdown)
        source = self.write('doc.md', '::: {.markdown}\nHello\n:::\n')
        engine.render(source)
        row, = engine.trace.rules
        self.assertTrue(row['report']['bound'])
        with self.assertRaises(ValueError):
            engine.render(self.root / 'missing.md')
        self.assertIsNone(engine.scopes)
        self.assertFalse(engine.trace.rules)
        self.assertFalse(engine.trace.hooks)

    def test_unmatched_nested_class_needs_no_registration(self):
        source = self.write('doc.md', ':::: outer\n\n::: {.missing}\nHello\n:::\n\n::::\n')
        with self.install():
            parse(source)
        self.assertEqual(toolkit.plain(RenderEngine().render(source)['blocks']), 'Hello')

    def test_entry_ast_steps_see_all_parts_and_share_one_svg_cache(self):
        self.write('image.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"/>')
        self.write('leaf.md', '---\nbuild: {pre-render: [svg-rasterize], post-parse: [unused]}\n---\n'
                   '![Image](image.svg)\n')
        self.write('nested.md', '[leaf](leaf.md){.compose}\n')
        root = self.write('doc.md', '---\nbuild:\n  post-parse: [stamp, stamp]\n'
                          '  pre-render: [svg-rasterize, observe]\n---\n[a](nested.md){.compose}\n\n[b](leaf.md){.compose}\n')
        calls = []

        @hook.post_parse('stamp')
        def stamp(ctx):
            self.assertFalse(hasattr(ctx, 'parts'))
            self.assertEqual(len(ctx.ast['blocks']), 2)
            self.assertIn('pandoc-api-version', ctx.ast)
            calls.append(toolkit.plain(ctx.ast['meta'].get('stamp')))
            ctx.ast['meta']['stamp'] = str(len(calls))
            ctx.report['n'] = len(calls)

        @hook.pre_render('observe')
        def observe(ctx):
            self.assertEqual(toolkit.plain(ctx.ast['meta']['stamp']), '2')
            self.assertTrue(all(t[0].startswith('data:image/png') for _, _, t in nodes(ctx.ast, 'Image')))

        with self.install(stamp, observe):
            output = publish(root)
        self.assertEqual(calls, ['', '1'])
        hooks = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))['hooks']
        self.assertEqual([step['stamp']['report']['n'] for step in hooks['post-parse']], [1, 2])
        self.assertEqual(hooks['pre-render'][0]['svg-rasterize']['report'],
                         {'references': 2, 'converted': 1, 'cache_hits': 1,
                          'images': [{'source': 'image.svg', 'width': 20, 'height': 10, 'settings': 'intrinsic'}]})
        self.assertNotIn('pre-parse', hooks)

    def test_logs_and_reports_are_scoped_to_invocations(self):
        source = self.write('doc.md', '''---
build:
  pre-parse: [prepare]
  post-render: [formatting, formatting]
  pre-publish: [review]
  post-publish: [inspect, inspect]
---

::: {.box}
One
:::

::: {.box}
Two
:::
''')
        logs = []

        @hook.pre_parse('prepare')
        def prepare(ctx):
            ctx.report['characters'] = len(ctx.template.body)
            ctx.log.info('ready')
            return ctx.template

        @renderer.transform('.box', name='box', when='leave')
        def box(ctx):
            ctx.report['text'] = toolkit.plain(ctx.node['c'][1])
            ctx.log.warning('example')
            return None

        @hook.post_render('formatting')
        def formatting(ctx):
            self.assertFalse(ctx.report)
            ctx.report['bytes'] = len(ctx.data)
            import logging
            self.assertIsInstance(ctx.log, logging.Logger)
            ctx.log.debug('%s', 'formatted')
            return ctx.data

        @hook.pre_publish('review')
        def review(ctx):
            self.assertFalse(hasattr(ctx, 'build_fields'))
            ctx.report['ready'] = True
            return ctx.data

        @hook.post_publish('inspect')
        def inspect(ctx):
            self.assertFalse(ctx.report)
            ctx.report['bytes'] = ctx.docx.stat().st_size
            ctx.log.info('saved')

        with self.install(prepare, box, formatting, review, inspect):
            output = publish(source, progress=logs.append)
        data = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertNotIn('legacy', data)
        boxes = [row for row in data['renderer']['transform'] if row['identifier'] == 'transform::box']
        self.assertEqual([row['report']['text'] for row in boxes], ['One', 'Two'])
        self.assertNotIn('report', data['renderer']['transform'][-1])
        self.assertEqual(len(data['hooks']['post-render']), 2)
        self.assertEqual(len(data['hooks']['post-publish']), 2)
        self.assertTrue(data['hooks']['pre-publish'][0]['review']['report']['ready'])
        for stages in data['hooks'].values():
            for step in stages:
                entry, = step.values()
                self.assertEqual(list(entry)[:2], ['status', 'elapsed_seconds'])
                self.assertEqual(entry['status'], 'completed')
                self.assertGreaterEqual(entry['elapsed_seconds'], 0)
                self.assertTrue(entry['report'])
        self.assertIn('[transform box] WARNING: example', logs)
        self.assertIn('[post-render formatting] DEBUG: formatted', logs)
        self.assertIn('[post-publish inspect] INFO: saved', logs)
