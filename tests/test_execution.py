'''Document-wide hooks, explicit Pandoc Div bindings and execution records.'''
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import (RenderEngine, edit_bindings, expanded_markdown, plain, post_parse, post_publish,
                     post_render, pre_parse, pre_publish, pre_render, renderer)
from typeast.workspace.inspection import inspect_pipeline
from typeast.workspace import check, configure_pandoc, publish
from typeast.engine import RenderPipeline, image_target, nodes
from typeast.engine.diagnostics import DiagnosticError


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
        @renderer('frame', section=True)
        def frame(ctx):
            ctx.report['count'] = 1
            ctx.section.export({'title': '反馈', 'flags': [False, None, 3]})
            return ctx.blocks

        @renderer('empty')
        def empty(ctx):
            return ctx.blocks

        source = self.write('doc.md', '---\nrenderer: frame\n---\n::: {renderer="empty"}\nBody\n:::')
        with self.install(frame, empty):
            output = publish(source, skip_hooks={'git-review'})
        data = json.loads(output.with_suffix('.build.json').read_text('utf8'))
        record = data['renderers'][0]['frame']
        self.assertEqual(record['exports'], {'title': '反馈', 'flags': [False, None, 3]})
        self.assertEqual(record['report'], {'count': 1})
        self.assertEqual(record['children'][0]['empty']['exports'], {})

    def test_div_bindings_are_explicit_recursive_and_survive_export(self):
        source = self.write('doc.md', '''Intro

::::: {#box .style renderer="frame" kind="note"}

:::: {.ordinary}

::: {renderer="mark"}
Hello
:::

::::

:::::

::: {.mark}
Untouched
:::
''')
        seen = []

        @renderer('mark')
        def mark(ctx):
            seen.append(('mark', plain(ctx.blocks)))
            ctx.blocks[0]['c'][0]['c'] = 'New'
            return ctx.blocks

        @renderer('frame')
        def frame(ctx):
            seen.append((plain(ctx.meta['kind']), plain(ctx.blocks)))
            return ctx.blocks

        with self.install(frame, mark):
            plan = inspect_pipeline(source)
            self.assertEqual([b['renderer'] for b in plan['bindings']], ['frame', 'mark'])
            self.assertEqual(seen, [])
        engine = RenderEngine(frame, mark)
        copy_path = self.write('expanded.md', expanded_markdown(source, self.root, engine=engine).decode('utf-8'))
        for path in (source, copy_path):
            seen.clear()
            doc = engine.render(path)
            self.assertEqual(seen, [('mark', 'Hello'), ('note', 'New')])
            attrs = [attr for attr, _ in nodes(doc['blocks'], 'Div')]
            self.assertEqual(attrs, [['box', ['style'], [['kind', 'note']]],
                                     ['', ['ordinary'], []], ['', ['mark'], []]])
            root, = engine.trace.renderers
            frame_node, = root['markdown']['children']
            mark_node, = frame_node['frame']['children']
            self.assertEqual(frame_node['frame']['div_id'], 'box')
            self.assertEqual(mark_node['mark']['div_id'], '')
            self.assertNotIn('children', mark_node['mark'])

    def test_report_forest_follows_parts_and_nearest_bound_ancestor(self):
        self.write('leaf.md', '---\nrenderer: chapter\n---\n'
                   ':::: {renderer="frame"}\n\n> ::: {renderer="note"}\n> Nested\n> :::\n\n::::\n\n'
                   '::: {renderer="note"}\nSibling\n:::\n')
        self.write('plain.md', 'Plain\n')
        entry = self.write('book.md', '[A](leaf.md){.compose}\n\n[B](plain.md){.compose}\n\n[C](leaf.md){.compose}\n')
        calls = []

        @renderer('chapter')
        def chapter(ctx):
            calls.append('chapter')
            ctx.report['chapter'] = True
            return ctx.blocks

        @renderer('frame')
        def frame(ctx):
            calls.append('frame')
            return ctx.blocks

        @renderer('note')
        def note(ctx):
            calls.append(plain(ctx.blocks))
            ctx.report['text'] = plain(ctx.blocks)
            return ctx.blocks

        with self.install(chapter, frame, note):
            output = publish(entry)
        data = json.loads(output.with_suffix('.build.json').read_text(encoding='utf8'))
        self.assertEqual(calls, ['Nested', 'frame', 'Sibling', 'chapter'] * 2)
        root, = data['renderers']
        children = root['markdown']['children']
        self.assertEqual([list(item) for item in children], [['chapter'], ['markdown'], ['chapter']])
        self.assertNotIn('children', children[1]['markdown'])
        self.assertNotIn('renderer', data['hooks'])
        for index in (0, 2):
            record = children[index]['chapter']
            self.assertEqual(record['report'], {'chapter': True})
            frame_node, sibling = record['children']
            nested, = frame_node['frame']['children']
            self.assertEqual(nested['note']['report']['text'], 'Nested')
            self.assertEqual(sibling['note']['report']['text'], 'Sibling')
            for node in (record, frame_node['frame'], nested['note'], sibling['note']):
                self.assertEqual(node['source'], 'leaf.md')
                self.assertNotIn('part_index', node)
                self.assertEqual(node['status'], 'completed')

    def test_renderer_elapsed_excludes_children_and_deferred_work(self):
        source = self.write('doc.md', '---\nrenderer: outer\n---\n::: {renderer="inner"}\nText\n:::\n')
        now = 0

        def advance(seconds):
            nonlocal now
            now += seconds

        @renderer('outer')
        def outer(ctx):
            advance(2)
            ctx.defer(lambda: advance(11))
            return ctx.blocks

        @renderer('inner')
        def inner(ctx):
            advance(5)
            return ctx.blocks

        engine = RenderEngine(outer, inner)
        with patch('typeast.engine.execution.perf_counter', new=lambda: now):
            engine.render(source)
        root, = engine.trace.renderers
        child, = root['outer']['children']
        self.assertEqual((child['inner']['elapsed_seconds'], root['outer']['elapsed_seconds'], now), (5, 2, 18))
        self.assertEqual(root['outer']['deferred']['elapsed_seconds'], 11)

    def test_failed_child_preserves_tree_without_running_parent(self):
        source = self.write('doc.md', '---\nrenderer: outer\n---\n::: {renderer="broken"}\nText\n:::\n')

        @renderer('outer')
        def outer(ctx):
            self.fail('unreachable')

        @renderer('broken')
        def broken(ctx):
            ctx.report['count'] = 1
            raise ValueError('invalid content')

        engine = RenderEngine(outer, broken)
        with self.assertRaisesRegex(ValueError, 'invalid content'):
            engine.render(source)
        root, = engine.trace.renderers
        child, = root['outer']['children']
        self.assertEqual(root['outer']['status'], 'failed')
        self.assertEqual(root['outer']['elapsed_seconds'], 0)
        self.assertEqual(root['outer']['report'], {})
        self.assertEqual(child['broken']['status'], 'failed')
        self.assertEqual(child['broken']['error'], 'invalid content')
        self.assertEqual(child['broken']['report'], {'count': 1})
        engine.render(self.write('next.md', 'OK'))
        next_root, = engine.trace.renderers
        self.assertNotIn('children', next_root['markdown'])

    def test_nested_yaml_parameters_are_local_and_survive_export(self):
        source = self.write('nested.md', ''':::: {renderer="card" kind="warning"}

```{.yaml .typeast-params}
tags: [important, urgent]
icon: {name: alert, size: 16}
collapsible: true
```

::: {renderer="card"}

```typeast-params
tags: [inner]
collapsible: false
```

Text

:::

::::
''')
        seen = []

        @renderer('card')
        def card(ctx):
            seen.append((dict(ctx.meta), plain(ctx.blocks)))
            self.assertIsNone(ctx.meta.inject('tags', default=None))
            return ctx.blocks

        engine = RenderEngine(card)
        copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode('utf8'))
        with self.install(card):
            check(source)
            self.assertEqual(len(inspect_pipeline(source)['bindings']), 2)
        self.assertEqual(seen, [])
        for path in (source, copy_path):
            result = engine.render(path)
            self.assertEqual(list(nodes(result['blocks'], 'CodeBlock')), [])
        self.assertEqual(seen, [
            ({'tags': ['inner'], 'collapsible': False}, 'Text'),
            ({'kind': 'warning', 'tags': ['important', 'urgent'],
              'icon': {'name': 'alert', 'size': 16}, 'collapsible': True}, 'Text'),
        ] * 2)

    def test_yaml_examples_and_unbound_or_late_parameter_blocks_remain_content(self):
        source = self.write('examples.md', '''::: {renderer="markdown"}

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
                         ['ordinary: example', 'later: example', 'unbound: example'])

    def test_yaml_parameters_on_assembly_parts_preserve_typed_overrides(self):
        source = self.write('source.md', '''::: {#note renderer="card" kind="tip"}

```{.yaml .typeast-params}
enabled: false
tags: [example]
```

Body

:::
''')
        seen = []

        @renderer('card')
        def card(ctx):
            seen.append((plain(ctx.meta['kind']), ctx.meta['tags'],
                         ctx.meta['enabled'], plain(ctx.blocks)))
            return ctx.blocks

        engine = RenderEngine(card)
        copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode('utf8'))
        parent = self.write('parent.md', '[Child](exported.md){.compose}\n')
        for path in (source, copy_path, parent):
            engine.render(path)
        self.assertEqual(seen, [('tip', ['example'], False, 'Body')] * 3)

    def test_selected_profile_applies_to_each_instance_and_renders_without_child(self):
        self.write('leaf.md', '''---
renderer: card
look: {color: red, border: true}
items: [one]
build: {post-parse: [bad]}
profiles:
  draft:
    look: {color: blue}
    items: []
    build: {pre-render: [bad]}
---
::: {renderer="card" tag="simple"}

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

        @post_parse('observe')
        def observe(ctx):
            with edit_bindings(ctx) as bindings:
                self.assertEqual(ctx.ast['meta']['title'], 'Draft')
                self.assertEqual(bindings[0][1]['look'], {'color': 'blue', 'border': True})
                bindings[0][1]['look']['color'] = 'green'
                bindings[0][1]['items'].append('only first')

        @renderer('card')
        def card(ctx):
            self.assertEqual(ctx.path, self.root / 'leaf.md')
            self.assertEqual(ctx.meta.inject('edition', default=None), 'Draft')
            self.assertIsNone(ctx.meta.inject('look', default=None))
            seen.append(ctx.meta)
            return ctx.blocks

        engine = RenderEngine(card, observe)
        engine.build_profile = 'draft'
        with self.install(card, observe):
            plan = inspect_pipeline(entry, profile='draft')
            self.assertEqual(plan['queues']['post-parse'], ['observe'])
            self.assertEqual([b['renderer'] for b in plan['bindings']], ['card'] * 4)
        engine.render(entry)
        copy_path = self.write('expanded.md', expanded_markdown(entry, self.root, engine=engine).decode())
        self.assertIn('renderer="card"', copy_path.read_text('utf8'))
        self.assertIn('.typeast-params', copy_path.read_text('utf8'))
        (self.root / 'leaf.md').unlink()
        with self.assertRaisesRegex(ValueError, "Unknown preprocessor: 'observe'"):
            RenderEngine(card).render(copy_path)
        RenderEngine(card, observe).render(copy_path)
        engine.build_profile = None
        engine.render(copy_path)
        nested = {'text': '**literal** [text](a)', 'id-code': '001', 'tag': 'revised', 'count': 3}
        self.assertEqual(seen, [
            nested, {'look': {'color': 'green', 'border': True}, 'items': ['only first']},
            nested, {'look': {'color': 'blue', 'border': True}, 'items': []},
        ] * 3)

    def test_manual_nested_sources_and_relative_resources_survive_relocation(self):
        source = self.write('root.md', ''':::: {renderer="panel"}

```{.yaml .typeast-params}
typeast: {context: {source: "sub/leaf.md"}}
```

::: {renderer="panel"}

```{.yaml .typeast-params}
typeast: {context: {source: "more/file.md"}}
```

[Link](notes.md#item) ![Pic](photo.png)

:::

::::
''')
        paths = []

        @renderer('panel')
        def panel(ctx):
            paths.append(ctx.path.relative_to(self.root).as_posix())
            self.assertEqual(ctx.meta, {})
            image, = nodes(ctx.blocks, 'Image')
            self.assertTrue(image[2][0].endswith('/sub/more/photo.png'))
            return ctx.blocks

        engine = RenderEngine(panel)
        directory = self.root / 'copies'
        directory.mkdir()
        copy_path = directory / 'copy.md'
        copy_path.write_bytes(expanded_markdown(source, directory, engine=engine))
        for path in (source, copy_path):
            tree = engine.render(path)
            link, = nodes(tree['blocks'], 'Link')
            self.assertEqual((path.parent / link[2][0]).resolve(), self.root / 'sub/more/notes.md#item')
        self.assertEqual(paths, ['sub/more/file.md', 'sub/leaf.md'] * 2)

    def test_invalid_local_profile_and_source_fail_during_check(self):
        for values in ('typeast: {context: {source: false}}', 'typeast: {context: []}',
                       'profiles: {draft: {renderer: other}}', 'profiles: [draft]'):
            with self.subTest(values=values):
                source = self.write('bad.md', '::: {renderer="markdown"}\n\n'
                                    f'```typeast-params\n{values}\n```\n\n:::\n')
                with self.assertRaisesRegex(ValueError, 'typeast'):
                    RenderEngine().expand(source)

    def test_yaml_type_only_edits_and_adjacent_example_survive_export(self):
        source = self.write('typed.md', """---
build: {post-parse: [edit]}
---
::: {renderer="card"}

```typeast-params
number: 1
flags: [0]
size: 2
text: 'TrUe'
```

:::

::: {renderer="card"}

```typeast-params
build: {}
```

```typeast-params
example: x
```

:::
""")
        @post_parse('edit')
        def edit(ctx):
            with edit_bindings(ctx) as bindings:
                bindings[0][1].update(number=True, flags=[False], size=2.0)
                bindings[0][1]['copied'] = bindings[0][1]['flags']

        @renderer('card')
        def card(ctx):
            if 'number' in ctx.meta:
                self.assertIs(ctx.meta['number'], True)
                self.assertIs(ctx.meta['flags'][0], False)
                self.assertIs(ctx.meta['copied'][0], False)
                self.assertIsInstance(ctx.meta['size'], float)
                self.assertEqual(ctx.meta['text'], 'TrUe')
            else:
                self.assertEqual(ctx.meta, {})
                self.assertEqual(ctx.blocks[0]['c'][1], 'example: x')
            return ctx.blocks

        engine = RenderEngine(card, edit)
        engine.render(source)
        copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode())
        engine.render(copy_path)

    def test_reference_definitions_keep_their_file_inside_local_source_override(self):
        for name in ('sub', 'defs'):
            (self.root / name).mkdir()
        self.write('sub/a.md', """::: {renderer="markdown"}

```typeast-params
typeast: {context: {source: more/file.md}}
```

[Local](own.md) [Remote][x] ![Remote][img]

:::
""")
        self.write('defs/b.md', '[x]: remote.md\n[img]: pic.png\n')
        source = self.write('book.md', '[A](sub/a.md){.compose}\n\n[B](defs/b.md){.compose}\n')
        engine = RenderEngine()
        copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode())
        for path in (source, copy_path):
            blocks = engine.render(path)['blocks']
            self.assertEqual([t[0] for _, _, t in nodes(blocks, 'Link')], ['sub/more/own.md', 'defs/remote.md'])
            self.assertEqual([t[0] for _, _, t in nodes(blocks, 'Image')],
                             [image_target(self.root.resolve() / 'defs/pic.png')])

    def test_invalid_yaml_parameters_fail_before_dispatch(self):
        @renderer('card')
        def card(ctx):
            self.fail('invalid parameters should fail before dispatch')

        with self.install(card):
            for yaml in ('kind: warning', 'renderer: markdown', 'nested: {a: 1, a: 2}',
                         'bad: [', '- list', 'null', 'bad: !!bool wrong', 'x: !!set {a: null}', 'nested: {1: value}', 'loop: &self [*self]'):
                with self.subTest(yaml=yaml):
                    source = self.write('broken.md', '::: {renderer="card" kind="tip"}\n\n'
                                        f'```{{.yaml .typeast-params}}\n{yaml}\n```\n\n:::\n')
                    for run in (check, inspect_pipeline, RenderEngine(card).render):
                        with self.assertRaises(DiagnosticError) as error:
                            run(source)
                        self.assertEqual(error.exception.code, 'invalid_renderer_params')
                        self.assertEqual(error.exception.field, 'typeast-params')
                        self.assertEqual(error.exception.path, str(source))

    def test_explicit_binding_on_serialized_part_preserves_attributes_and_typed_params(self):
        source = self.write('source.md', '::: {#note renderer="card" kind="tip"}\n\n```{.yaml .typeast-params}\nimportant: true\n```\n\nBody\n:::\n')
        seen = []

        @renderer('card')
        def card(ctx):
            seen.append((plain(ctx.meta['kind']), ctx.meta['important']))
            return ctx.blocks

        engine = RenderEngine(card)
        copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode('utf-8'))
        for path in (source, copy_path):
            engine.render(path)
        self.assertEqual(seen, [('tip', True)] * 2)

    def test_part_binding_reads_final_div_attributes_without_stale_metadata(self):
        self.write('leaf.md', 'Example\n')
        source = self.write('book.md', '---\nbuild: {post-parse: [first], pre-render: [second]}\n'
                            '---\n[Leaf](leaf.md){.compose}\n')
        seen = []

        @post_parse('first')
        def first(ctx):
            ctx.ast['blocks'][0]['c'][0][2][:] = [['renderer', 'card'], ['kind', 'before']]

        @pre_render('second')
        def second(ctx):
            ctx.ast['blocks'][0]['c'][0][2][1][1] = 'after'

        @renderer('card')
        def card(ctx):
            seen.append(plain(ctx.meta['kind']))
            return ctx.blocks

        engine = RenderEngine(first, second, card)
        with patch.object(engine, '_scan', wraps=engine._scan) as scan:
            engine.render(source)
        # The initial binding plan plus one refresh after each mutating hook.
        self.assertEqual(scan.call_count, 3)
        copy_path = self.root / 'expanded.md'
        copy_path.write_bytes(expanded_markdown(source, self.root, engine=engine))
        self.assertNotIn(b'before', copy_path.read_bytes())
        self.assertNotIn(b'after', copy_path.read_bytes())
        engine.render(copy_path)
        nested = self.write('nested.md', '[Expanded](expanded.md){.compose}\n')
        engine.render(nested)
        # A composed child cannot schedule its own AST hooks.
        self.assertEqual(seen, ['after'] * 2)

    def test_ast_metadata_replacement_reaches_next_step_renderer_and_export(self):
        self.write('leaf.md', '---\nrenderer: leaf\nvalue: original\n---\nBody\n')
        seen = []

        @post_parse('change')
        def change(ctx):
            with edit_bindings(ctx) as bindings:
                ctx.ast['meta'] = {'value': 'updated', 'provide': {'value': 'updated'}}
                if len(ctx.ast['blocks']) and ctx.ast['blocks'][0]['t'] == 'Div':
                    bindings[0][1]['value'] = 'updated'

        @pre_render('observe')
        def observe(ctx):
            with edit_bindings(ctx) as bindings:
                self.assertEqual(plain(bindings[0][1]['value']), 'updated')

        @renderer('leaf')
        def leaf(ctx):
            seen.append((plain(ctx.meta['value']), ctx.meta.inject('value', default=None)))
            return ctx.blocks

        engine = RenderEngine(change, observe, leaf)
        for binding, body in [('parser: markdown', '[child](leaf.md){.compose}'), ('renderer: leaf', 'Body')]:
            source = self.write('root.md', f'---\n{binding}\nvalue: original\n'
                                'build: {post-parse: [change], pre-render: [observe]}\n---\n' + body)
            engine.render(source)
            copy_path = self.write('exported.md', expanded_markdown(source, self.root, engine=engine).decode('utf-8'))
            engine.render(copy_path)
        self.assertEqual(seen, [('updated', 'updated')] * 4)

    def test_invalid_replacement_parameters_fail_in_the_responsible_hook(self):
        self.write('leaf.md', 'Body')
        source = self.write('root.md', '---\nbuild: {post-parse: [invalid]}\n---\n[child](leaf.md){.compose}')

        @post_parse('invalid')
        def invalid(ctx):
            ctx.ast['blocks'][0]['c'][1][0]['c'][1] = '[]'

        engine = RenderEngine(invalid)
        with self.assertRaisesRegex(ValueError, 'typeast-params.*mapping'):
            engine.render(source)
        self.assertEqual(engine.trace.hooks['post-parse'][0]['invalid']['status'], 'failed')

    def test_custom_markdown_bound_method_and_reset_before_failed_load(self):
        class Plugin:
            @renderer('markdown')
            def markdown(self, ctx):
                ctx.report['bound'] = True
                return ctx.blocks

        from typeast.builtins import markdown
        engine = RenderPipeline(markdown, Plugin().markdown)
        source = self.write('doc.md', '::: {renderer="markdown"}\nHello\n:::\n')
        engine.render(source)
        self.assertTrue(engine.bindings)
        root, = engine.trace.renderers
        child, = root['markdown']['children']
        self.assertTrue(root['markdown']['report']['bound'])
        self.assertTrue(child['markdown']['report']['bound'])
        with self.assertRaises(ValueError):
            engine.render(self.root / 'missing.md')
        self.assertFalse(engine.bindings)
        self.assertFalse(engine.trace.renderers)
        self.assertFalse(engine.trace.hooks)

    def test_check_rejects_unknown_nested_renderer_without_invoking_it(self):
        source = self.write('doc.md', ':::: outer\n\n::: {renderer="missing"}\nHello\n:::\n\n::::\n')
        with self.install(), self.assertRaisesRegex(ValueError, 'missing'):
            check(source)

    def test_entry_ast_steps_see_all_parts_and_share_one_svg_cache(self):
        self.write('image.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"/>')
        self.write('leaf.md', '---\nbuild: {pre-render: [svg-rasterize], post-parse: [unused]}\n---\n'
                   '![Image](image.svg)\n')
        self.write('nested.md', '[leaf](leaf.md){.compose}\n')
        root = self.write('doc.md', '---\nbuild:\n  post-parse: [stamp, stamp]\n'
                          '  pre-render: [svg-rasterize, observe]\n---\n[a](nested.md){.compose}\n\n[b](leaf.md){.compose}\n')
        calls = []

        @post_parse('stamp')
        def stamp(ctx):
            self.assertFalse(hasattr(ctx, 'parts'))
            self.assertEqual(len(ctx.ast['blocks']), 2)
            self.assertIn('pandoc-api-version', ctx.ast)
            calls.append(plain(ctx.ast['meta'].get('stamp')))
            ctx.ast['meta']['stamp'] = str(len(calls))
            ctx.report['n'] = len(calls)

        @pre_render('observe')
        def observe(ctx):
            self.assertEqual(plain(ctx.ast['meta']['stamp']), '2')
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

::: {renderer="box"}
One
:::

::: {renderer="box"}
Two
:::
''')
        logs = []

        @pre_parse('prepare')
        def prepare(ctx):
            ctx.report['characters'] = len(ctx.template.body)
            ctx.log.info('ready')
            return ctx.template

        @renderer('box')
        def box(ctx):
            ctx.report['text'] = plain(ctx.blocks)
            ctx.log.warning('example')
            return ctx.blocks

        @post_render('formatting')
        def formatting(ctx):
            self.assertFalse(ctx.report)
            ctx.report['bytes'] = len(ctx.data)
            import logging
            self.assertIsInstance(ctx.log, logging.Logger)
            ctx.log.debug('%s', 'formatted')
            return ctx.data

        @pre_publish('review')
        def review(ctx):
            self.assertFalse(hasattr(ctx, 'build_fields'))
            ctx.report['ready'] = True
            return ctx.data

        @post_publish('inspect')
        def inspect(ctx):
            self.assertFalse(ctx.report)
            ctx.report['bytes'] = ctx.docx.stat().st_size
            ctx.log.info('saved')

        with self.install(prepare, box, formatting, review, inspect):
            output = publish(source, progress=logs.append)
        data = json.loads(output.with_suffix('.build.json').read_text(encoding='utf-8'))
        self.assertNotIn('legacy', data)
        root, = data['renderers']
        children = root['markdown']['children']
        self.assertEqual([s['box']['report']['text'] for s in children], ['One', 'Two'])
        self.assertTrue(all('children' not in s['box'] for s in children))
        self.assertEqual(root['markdown']['report'], {})
        self.assertEqual(len(data['hooks']['post-render']), 2)
        self.assertEqual(len(data['hooks']['post-publish']), 2)
        self.assertTrue(data['hooks']['pre-publish'][0]['review']['report']['ready'])
        for stages in data['hooks'].values():
            for step in stages:
                entry, = step.values()
                self.assertEqual(entry['status'], 'completed')
                self.assertGreaterEqual(entry['elapsed_seconds'], 0)
                self.assertTrue(entry['report'])
        self.assertIn('[renderer box] WARNING: example', logs)
        self.assertIn('[post-render formatting] DEBUG: formatted', logs)
        self.assertIn('[post-publish inspect] INFO: saved', logs)
