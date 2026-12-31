"""Read declarations for static checks without consuming a template, a tree or a build."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast import (
    DiagnosticError, ParameterLoader, RenderEngine, RenderPipeline, SourceMatch, SourceView, Template,
    hook, parser, read_source, renderer, select,
)
from typeast.builtins import parse_markdown
from typeast.workspace import WorkspaceEngine, init_workspace


class SourceParameterTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_scoped_queries_use_the_original_nodes_and_restore_the_enclosing_source(self):
        source = self.write('main.md', """---
typeast: {context: {source: book/main.md}}
title: Entry
---
::::: {#chapter .part level="outer"}
~~~typeast-params
typeast: {context: {source: chapters/one.md}}
provide: {theme: {ink: blue}}
~~~

:::: {.transparent}

> [First](one.txt)

::: {.inner}
~~~typeast-params
typeast: {context: {source: images/list.md}}
level: 0
~~~

See ![inside](icon.png).

:::

::::

[Back](two.txt)

:::::

[Outside](end.txt)
""")
        view = read_source(str(source))
        self.assertIsInstance(view, SourceView)
        root, = view.select(':root')
        self.assertIsInstance(root, SourceMatch)
        self.assertIs(root.node, view.tree)
        book = self.root / 'book/main.md'
        chapter = book.parent / 'chapters/one.md'
        self.assertEqual((root.path, root.meta['title']), (book, 'Entry'))
        self.assertEqual(view.parameters, read_source(ParameterLoader().load(source), view.tree).parameters)
        self.assertEqual(len(view.parameters), 3)
        found = view.select('Link, Image, Div.part Link')
        self.assertEqual([hit.path for hit in found],
                         [chapter, chapter.parent / 'images/list.md', chapter, book])
        self.assertEqual([hit.meta.get('level') for hit in found], ['outer', 0, 'outer', None])
        self.assertEqual([hit.meta.inject('theme.ink', default=None) for hit in found],
                         ['blue', 'blue', 'blue', None])
        self.assertEqual([hit.node['c'][2][0] for hit in found], ['one.txt', 'icon.png', 'two.txt', 'end.txt'])
        for query in ('*', 'Document, Image', ':root > Div#chapter.part[level=outer] .inner Image',
                      'Div.transparent > BlockQuote Link', 'Link, Image, Div.part Link', '.absent'):
            self.assertEqual([id(item.node) for item in view.select(query)],
                             [id(node) for node in select(view.tree, query)])
        with self.assertRaises(DiagnosticError) as caught:
            view.select('Div + Image')
        self.assertEqual((caught.exception.code, caught.exception.field), ('invalid_selector', 'selector'))

    def test_closest_keeps_the_ancestor_occurrence_and_its_lexical_fields(self):
        source = self.write('main.md', """---
title: Book
---
::::: {.part #first}
~~~typeast-params
typeast: {context: {source: outer/main.md}}
params: {transform: {note: {label: outer}}}
provide: {theme: {ink: blue}}
~~~

:::: transparent

::: {.part #second}
~~~typeast-params
typeast: {context: {source: sub/inner.md}}
params: {transform: {note: {label: inner}}}
provide: {theme: {ink: red}}
~~~

[Inside](example.txt)

:::

::::

:::::

[Outside](other.txt)
""")
        view = read_source(source)
        inside, outside = view.select('Link')
        outer, transparent, inner = view.select('Div')
        with (patch.object(SourceView, 'select', side_effect=AssertionError('reselected the document')),
              patch.object(RenderPipeline, '__init__', side_effect=AssertionError('created a pipeline'))):
            self.assertIs(inside.closest('Link'), inside)
            self.assertIs(inside.closest('Div.part, :root').node, inner.node)
            self.assertIsNone(outside.closest('Div.part'))
            nearest = inside.closest('Div.transparent > Div.part')
            self.assertEqual(nearest.path, self.root / 'outer/sub/inner.md')
            self.assertEqual(nearest.meta_for('transform', 'note').param('label'), 'inner')
            owner = nearest.closest('.transparent')
            self.assertIs(owner.node, transparent.node)
            self.assertIs(owner.meta, outer.meta)
            self.assertEqual(owner.path, self.root / 'outer/main.md')
            self.assertEqual(owner.meta.inject('theme.ink', default=None), 'blue')
            self.assertEqual(owner.meta_for('transform', 'note').param('label'), 'outer')
            self.assertIs(owner.closest(':root > Div#first').node, outer.node)
            root = owner.closest(':root')
            self.assertIs(root.node, view.tree)
            self.assertEqual((root.path, root.meta['title']), (source, 'Book'))
            self.assertIs(root.closest('Document'), root)
            self.assertIsNone(root.closest('Div'))
            with self.assertRaises(DiagnosticError) as caught:
                inside.closest('Div + Image')
            self.assertEqual((caught.exception.code, caught.exception.field), ('invalid_selector', 'selector'))

    def test_reused_div_cannot_silently_replace_an_earlier_scope(self):
        template = Template(self.root / 'main.md', {}, '')
        tree = parse_markdown('::: {.box level="1"}\nText\n:::', self.root)
        first, = tree['blocks']
        tree['blocks'].append(first)
        with self.assertRaises(DiagnosticError) as error:
            read_source(template, tree)
        self.assertEqual((error.exception.code, error.exception.path, error.exception.field),
                         ('ambiguous_node', str(template.path), 'blocks'))
        tree['blocks'][1] = deepcopy(first)
        view = read_source(template, tree)
        self.assertEqual(len(view.parameters), 3)
        self.assertEqual([m.meta['level'] for m in view.select('Para')], ['1', '1'])

    def test_queries_in_table_cells_and_notes_keep_lexical_fields(self):
        source = self.write('main.md', """::: {.region label="example"}
~~~typeast-params
typeast: {context: {source: part/content.md}}
~~~

| Site |
| ---- |
| [Table](cell.txt) |

Text.[^item]

:::

[^item]: [Note](note.txt)
""")
        view = read_source(source)
        matches = view.select('Div.region > Table > Plain > Link, Note Link')
        self.assertEqual([(m.path, m.meta['label'], m.node['c'][2][0]) for m in matches],
                         [(self.root / 'part/content.md', 'example', target)
                          for target in ('cell.txt', 'note.txt')])
        for hit, kind in zip(matches, ('Table', 'Note')):
            owner = hit.closest('Table, Note')
            self.assertEqual(owner.node['t'], kind)
            self.assertIs(owner.closest('Div.region').node, view.tree['blocks'][0])
            self.assertEqual(owner.path, hit.path)

    def test_select_reuses_the_body_and_scopes_without_a_build_or_consuming_fences(self):
        from typeast.builtins import parse_markdown as read_body
        from typeast.engine.sources import div_parameters

        source = self.write('main.md', """---
parser: unavailable
build: {post-parse: [unavailable]}
---
::: {.box}
~~~typeast-params
labels: [one, two]
~~~

[Missing](absent.md){.compose}

:::
""")
        with (patch('typeast.builtins.parse_markdown', wraps=read_body) as reader,
              patch('typeast.engine.source_parameters.div_parameters', wraps=div_parameters) as local,
              patch.object(RenderPipeline, '__init__', side_effect=AssertionError('created a pipeline')),
              patch('typeast.engine.scopes.NodeScope', side_effect=AssertionError('created a render frame'))):
            view = read_source(source)
            before = deepcopy(view.tree)
            link, = view.select('Link.compose')
            fence, = view.select('CodeBlock.typeast-params')
            self.assertEqual(link.node['c'][2][0], 'absent.md')
            self.assertIs(fence.meta, link.meta)
            link.meta['labels'].clear()
            view.parameters[1][1]['labels'].clear()
            self.assertEqual(view.parameters[1][1]['labels'], ['one', 'two'])
            self.assertEqual(view.select('Div.box')[0].meta['labels'], ['one', 'two'])
            self.assertEqual(view.tree, before)
            self.assertEqual((reader.call_count, local.call_count), (1, 1))

    def test_standalone_file_is_not_a_build_or_a_composition(self):
        self.write('settings.yml', 'database: [a.json, b.json]\ntitle: Shared\n')
        source = self.write('main.md', '''---
include: settings.yml::database
parser: not-installed
classes: [chapter]
build: {pre-parse: [not-installed]}
---
[Unresolved](absent.md){.compose}

::: {#wrapper .note}
A class and ID alone do not declare parameters.
:::

::: {.note database="notes.json"}
Text
:::
''')
        self.assertEqual(read_source(str(source)).parameters, (
            (source, {'database': ['a.json', 'b.json'], 'classes': ['chapter'],
                      'build': {'pre-parse': ['not-installed']}}),
            (source, {'database': 'notes.json'}),
        ))
        self.assertEqual(read_source(self.write('empty.md', '')).parameters, ((self.root / 'empty.md', {}),))

    def test_static_read_uses_the_builtin_reader_once_for_the_body_only(self):
        from typeast.builtins import parse_markdown as read_fragment

        body = '---\n\nText at 12:30.\n\n---\n\n::: {.note level="1"}\nNote\n:::'
        source = self.write('notes.md', '---\ntitle: Example\n---\n' + body)
        with patch('typeast.builtins.parse_markdown', wraps=read_fragment) as reader:
            self.assertEqual(read_source(source).parameters, (
                (source, {'title': 'Example'}),
                (source, {'level': '1'}),
            ))
            reader.assert_called_once_with(body, self.root, fail_on_warnings=True)

    def test_nested_lexical_sources_follow_parent_paths_then_restore_siblings(self):
        source = self.write('main.md', '''---
typeast: {context: {source: book/main.md}, extra: true}
database: main.json
---
::::: {.group label="outer"}

~~~{.yaml .typeast-params}
typeast: {context: {source: parts/chapter.md}}
database: [chapter.json]
~~~

::: {.plain}

::: {.inner}
~~~{.yaml .typeast-params}
typeast: {context: {source: ../appendix.md}}
database: appendix.json
~~~

Inner
:::

:::

> ::: {.source database="quote.json"}
> Quote
> :::

:::::

::: {.source database="final.json"}
End
:::
''')
        root = self.root / 'book/main.md'
        chapter = self.root / 'book/parts/chapter.md'
        self.assertEqual(read_source(source).parameters, (
            (root, {'database': 'main.json', 'typeast': {'extra': True}}),
            (chapter, {'label': 'outer', 'database': ['chapter.json']}),
            (self.root / 'book/appendix.md', {'database': 'appendix.json'}),
            (chapter, {'database': 'quote.json'}),
            (root, {'database': 'final.json'}),
        ))

    def test_reuse_template_and_ast_without_any_mutation_or_extra_read(self):
        template = Template(self.root / 'virtual.md', {
            'profiles': {'draft': {'title': 'Draft'}}, 'build': {'profile': 'draft'},
            'database': ['main.json'],
        }, '''::: {.box level="1"}
~~~{.yaml .typeast-params}
database: [inner.json]
provide: {ink: blue}
profiles:
  draft:
    level: 0
    params: {write: {borders: {enabled: false, color: null}}}
~~~

Example
:::
''')
        tree = parse_markdown(template.body, self.root)
        tree['meta']['ignored'] = {'t': 'MetaString', 'c': 'Not frontmatter'}
        before = deepcopy((template, tree))
        with (patch('typeast.builtins.parse_markdown', side_effect=AssertionError),
              patch.object(Template, 'load', side_effect=AssertionError)):
            view = read_source(template, tree, overrides={'title': 'Proof'})
            match, = view.select('Div.box > Para')
            options = match.meta_for('write', 'borders')
            self.assertIs(options.param('enabled'), False)
            self.assertIsNone(options.param('color', 'green'))
            self.assertEqual(options.param('level'), 0)
            self.assertEqual(match.meta_for('write', 'other').param('color', 'green'), 'green')
            self.assertEqual(match.meta.inject('ink', default=None), 'blue')
            values = view.parameters
            self.assertEqual(values[0][1]['title'], 'Proof')
            inner = values[1][1]
            self.assertEqual(inner['level'], 0)
            self.assertEqual(inner['params']['write']['borders'], {'enabled': False, 'color': None})
            values[0][1]['database'].append('extra')
            inner['database'].clear()
            base = read_source(template, tree, profile=lambda names: None).parameters
            self.assertEqual(base[0][1], {'build': {}, 'database': ['main.json']})
            self.assertEqual(base[1][1], {'level': '1', 'database': ['inner.json'], 'provide': {'ink': 'blue'}})
        self.assertEqual((template, tree), before)

    def test_paths_and_local_overlays_agree_with_rule_execution(self):
        source = self.write('main.md', '''---
database: base.json
profiles: {draft: {database: review.json}}
---
:::: {.part database="local.json"}
~~~{.yaml .typeast-params}
typeast: {context: {source: parts/one.md}}
profiles: {draft: {database: notes.json}}
~~~

A footnote.[^data]

::::

[^data]:
    ::: {.part database="footnote.json"}

    Footnote

    :::
''')
        seen = []

        @renderer.transform(':root, Div.part')
        def collect(ctx):
            seen.append((ctx.path, ctx.meta.get('database')))

        engine = RenderEngine(collect)
        options = {'overrides': {'build': {'profile': 'draft'}}}
        fields = read_source(source, engine=engine, **options).parameters
        self.assertEqual(seen, [])
        self.assertEqual([values['database'] for _, values in fields],
                         ['review.json', 'notes.json', 'footnote.json'])
        engine.render(source, **options)
        self.assertEqual(seen, [(path, values['database']) for path, values in fields])

    def test_typed_values_and_source_paths_agree_across_nested_and_sibling_scopes(self):
        source = self.write('main.md', '''---
typeast: {context: {source: book/root.md}}
provide: {ink: gray}
params: {transform: {collect: {weight: 1}}}
profiles: {proof: {filters: [entry]}}
---
:::: {.part}
~~~typeast-params
typeast: {context: {source: chapters/body.md}}
provide: {ink: blue}
profiles:
  proof:
    filters: [false, null, 0]
    params: {transform: {collect: {weight: 0}}}
~~~

::: {.part filters="base"}
~~~typeast-params
profiles:
  proof:
    filters: [inner]
    typeast: {context: {source: ../tail.md}}
~~~

Inside
:::

::::

::: {.part filters="end"}
After
:::
''')
        visits = []

        @renderer.transform(':root, Div.part')
        def collect(ctx):
            visits.append((ctx.path, ctx.meta['filters'], ctx.meta.param('weight'),
                           ctx.meta.inject('ink', default=None)))

        options = {'profile': 'proof', 'overrides': {'filters': ['override']}}
        source_view = read_source(source, **options)
        fields = source_view.parameters
        root = self.root / 'book/root.md'
        self.assertEqual([(path, d['filters']) for path, d in fields], [
            (root, ['override']), (self.root / 'book/chapters/body.md', [False, None, 0]),
            (self.root / 'book/tail.md', ['inner']), (root, 'end'),
        ])
        expected = []
        for hit in source_view.select(':root, Div.part'):
            meta = hit.meta_for('transform', 'collect')
            expected.append((hit.path, hit.meta['filters'], meta.param('weight'),
                             hit.meta.inject('ink', default=None)))
        RenderEngine(collect).render(source, **options)
        self.assertEqual(visits, expected)
        self.assertEqual([(p, value) for p, value, _, _ in visits], [(p, d['filters']) for p, d in fields])
        self.assertEqual([(weight, ink) for _, _, weight, ink in visits],
                         [(1, 'gray'), (0, 'blue'), (0, 'blue'), (1, 'gray')])
        # Static dictionaries contain only local declarations, without inherited defaults.
        self.assertNotIn('params', fields[2][1])
        self.assertNotIn('provide', fields[2][1])

    def test_entry_load_failures_share_structured_diagnostics(self):
        engine = RenderEngine()
        for yaml, options, code, field in [
            ('include: absent.yml', {}, 'invalid_template', 'include'),
            ('provide: {bad.key: true}', {}, 'invalid_params', 'provide'),
            ('params: {layout: {toc: []}}', {}, 'invalid_params', 'params.layout.toc'),
            ('typeast: []', {}, 'invalid_source', 'typeast'),
            ('title: text', {'profile': 'missing'}, 'unknown_profile', 'profiles'),
            ('title: text', {'overrides': {'parser': None}}, 'invalid_parser', 'parser'),
            ('title: text', {'overrides': {'classes': 'oops'}}, 'invalid_classes', 'classes'),
        ]:
            with self.subTest(yaml=yaml, options=options):
                source = self.write('main.md', '---\n' + yaml + '\n---\nBody')
                self.assert_same_diagnostic(source, engine, code, source, field, **options)

    def assert_same_diagnostic(self, source, engine, code, path, field, **options):
        diagnostics = []
        def preloaded(path, **options):
            return read_source(engine.parameter_loader.load(path, **options))

        for read in (read_source, preloaded, engine.parse, engine.render):
            with self.assertRaises(DiagnosticError) as caught:
                read(source, **options)
            diagnostics.append(caught.exception.as_dict())
        error = diagnostics[0]
        for other in diagnostics[1:]:
            self.assertEqual(other, error)
        self.assertEqual((error['code'], error['path'], error['field']), (code, str(path), field))

    def test_duplicate_fields_and_invalid_providers_use_the_enclosing_source(self):
        engine = RenderEngine()
        outer = self.root / 'parts/one.md'
        document = '''---
profiles: {proof: {}}
---
::::: {.part}

~~~{.yaml .typeast-params}
profiles:
  proof:
    typeast: {context: {source: parts/one.md}}
~~~

:::: wrapper

::: {.part database="child.json"}

~~~{.yaml .typeast-params}
OPTIONS
~~~

Inner
:::

::::

:::::
'''
        for options, code, field in [
            ('database: duplicate.json', 'invalid_params', 'typeast-params'),
            ('provide: {bad.key: true}', 'invalid_params', 'typeast-params'),
            ('params: {write: {bad: []}}', 'invalid_params', 'params.write.bad'),
            ('bad: [', 'invalid_params', 'typeast-params'),
            ('a: &v 1\nb: *v', 'invalid_params', 'b'),
            ('typeast: {context: {source: false}}', 'invalid_source', 'typeast.context.source'),
            ('typeast: {context: []}', 'invalid_source', 'typeast.context'),
            (r'typeast: {context: {source: "invalid\0name"}}', 'invalid_source', 'typeast.context.source'),
        ]:
            with self.subTest(options=options):
                source = self.write('main.md', document.replace('OPTIONS', options))
                self.assert_same_diagnostic(source, engine, code, outer, field, profile='proof')

    def test_outer_scope_error_precedes_a_later_invalid_parameter_block(self):
        source = self.write('main.md', ''':::: outer
~~~typeast-params
typeast: {context: {source: sub/part.md}}
params: {unknown: {}}
~~~

::: inner
~~~typeast-params
bad: [
~~~
:::

::::
''')
        for read in (read_source, RenderEngine().render):
            with self.subTest(read=read), self.assertRaises(DiagnosticError) as caught:
                read(source)
            error = caught.exception
            self.assertEqual((error.code, error.path, error.field),
                             ('invalid_params', str(self.root / 'sub/part.md'), 'params.unknown'))

    def test_static_walk_never_builds_node_frames_or_changes_an_invalid_tree(self):
        template = Template(self.root / 'main.md', {}, '')
        tree = parse_markdown('''::: note
~~~typeast-params
label: First
~~~

Body
:::

::: other
~~~typeast-params
label: Second
~~~

More
:::
''', self.root)
        original = deepcopy(tree)
        with (patch.object(RenderPipeline, '__init__', side_effect=AssertionError('created a pipeline')),
              patch('typeast.engine.scopes.NodeScope', side_effect=AssertionError('created a render frame'))):
            fields = read_source(template, tree).parameters
            self.assertEqual([d.get('label') for _, d in fields], [None, 'First', 'Second'])
            self.assertEqual(tree, original)
            tree['blocks'][1]['c'][1][0]['c'][1] = 'bad: ['
            before_error = deepcopy(tree)
            with self.assertRaises(DiagnosticError):
                read_source(template, tree)
            self.assertEqual(tree, before_error)

    def test_nested_diagnostics_in_a_composed_file_keep_the_local_source(self):
        part = self.write('parts/chapter.md', ''':::: {.part}
~~~typeast-params
typeast: {context: {source: nested/section.md}}
~~~

::: {.inner database="default.json"}
~~~typeast-params
database: duplicate.json
~~~

Inner
:::

::::
''')
        entry = self.write('main.md', '[Chapter](parts/chapter.md){.compose}')
        with self.assertRaises(DiagnosticError) as static:
            read_source(part)
        with self.assertRaises(DiagnosticError) as live:
            RenderEngine().render(entry)
        self.assertEqual(static.exception.path, str(self.root / 'parts/nested/section.md'))
        for field in ('code', 'path', 'field', 'message', 'hint'):
            self.assertEqual(getattr(live.exception, field), getattr(static.exception, field))

    def test_custom_parser_providers_follow_scopes_but_links_use_the_physical_source(self):
        calls = []

        @parser('leaf')
        def custom(ctx):
            calls.append((ctx.template.path, ctx.meta.inject('ink', default=None)))
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        leaf = self.write('leaf.md', '---\nparser: leaf\n---\nLeaf')
        body = '''---
typeast: {context: {source: book/main.md}}
provide: {ink: black}
---
:::: outer
~~~typeast-params
typeast: {context: {source: parts/body.md}}
provide: {ink: blue}
~~~

::: {.inner label="default"}
~~~typeast-params
weight: 2
~~~

[Inside](leaf.md){.compose}
:::

::::

[Outside](leaf.md){.compose}
'''
        entry = self.write('main.md', body)
        engine = RenderEngine(custom)
        fields = read_source(entry, engine=engine).parameters
        self.assertEqual(calls, [])
        self.assertEqual(fields[-1][0], self.root / 'book/parts/body.md')
        engine.render(entry)
        self.assertEqual(calls, [(leaf, 'blue'), (leaf, 'black')])
        self.write('main.md', body.replace('weight: 2', 'label: duplicate'))
        with self.assertRaises(DiagnosticError) as static:
            read_source(entry)
        with self.assertRaises(DiagnosticError) as live:
            engine.parse(entry)
        self.assertEqual(static.exception.path, str(fields[-1][0]))
        for field in ('code', 'path', 'field', 'message', 'hint'):
            self.assertEqual(getattr(live.exception, field), getattr(static.exception, field))

    def test_existing_engine_retains_its_queues_state_trace_and_effective_profile(self):
        calls = []

        @hook.post_parse('observe')
        def observe(ctx):
            calls.append('hook')

        @renderer.transform(':root')
        def count(ctx):
            calls.append('rule')
            ctx.state['visited'] = True

        engine = RenderEngine(observe, count)
        source = self.write('file.md', '''---
build: {post-parse: [observe]}
profiles: {preview: {title: Preview}, full: {title: Full}}
---
One
''')
        engine.render(source, profile='full')
        engine.build_profile = 'preview'
        trace, scopes, state = engine.trace, engine.scopes, engine.state
        result = read_source(source, engine=engine).parameters
        self.assertEqual(result[0][1], {'build': {'post-parse': ['observe']}, 'title': 'Preview'})
        self.assertEqual(read_source(source, engine=engine, profile='full').parameters[0][1]['title'], 'Full')
        self.assertEqual(calls, ['hook', 'rule'])
        self.assertIs(engine.trace, trace)
        self.assertIs(engine.scopes, scopes)
        self.assertIs(engine.state, state)
        self.assertTrue(engine.state['visited'])
        self.assertEqual(engine.effective_profile, 'full')
        self.assertEqual(engine.build_profile, 'preview')

    def test_workspace_defaults_local_packages_and_profile_selection(self):
        init_workspace('.', output_dir=self.root)
        self.write('pyproject.toml', '[tool.typeast]\ndefaults = "common.yml"\n'
                   'plugins = [{factory = "notes::Plugin", path = "src"}]\n')
        self.write('src/notes/__init__.py', 'class Plugin:\n    def __init__(self, root, options): pass\n')
        self.write('src/notes/common.yml', 'title: Shared\nlanguage: en\n')
        self.write('common.yml', 'include: notes::common.yml\nbuild: {profile: draft}\n'
                   'profiles: {draft: {title: Draft}}\n')
        entry = self.write('manuscript/main.md', '''---
language: fr
---
::: note
~~~{.yaml .typeast-params}
profiles: {draft: {enabled: false}}
~~~
:::
''')
        other = self.write('other.md', '---\ninclude: notes::common.yml::language\n---\nOther')
        engine = WorkspaceEngine(self.root, entry)
        view = read_source(entry, engine=engine)
        root, local = view.parameters
        self.assertEqual(root, (entry, {'language': 'fr', 'title': 'Draft', 'build': {}}))
        self.assertEqual(local, (entry, {'enabled': False}))
        self.assertEqual(read_source(other, engine=engine).parameters, ((other, {'language': 'en'}),))
        self.assertIsNone(engine.effective_profile)
        self.assertIsNone(engine.output_filename)
        self.assertFalse((self.root / 'output/main.docx').exists())
        visits = []

        @renderer.transform(':root, Div.note')
        def collect(ctx):
            visits.append((ctx.path, dict(ctx.meta)))

        engine.register(collect)
        engine.render(entry)
        self.assertEqual(engine.effective_profile, 'draft')
        self.assertEqual(visits, [(entry, {'title': root[1]['title'], 'language': root[1]['language']}), local])
        self.assertEqual(visits, [(hit.path, dict(hit.meta)) for hit in view.select(':root, Div.note')])

    def test_ast_hooks_query_the_existing_scopes_for_entry_inline_and_repeated_sources(self):
        entry = self.write('main.md', """---
classes: [catalog]
file: main.csv
provide: {theme: {ink: green}}
build: {post-parse: [catalog], pre-render: [look]}
---
::: {.catalog}
~~~typeast-params
typeast: {context: {source: local/card.md}}
file: card.csv
params: {hook: {catalog: {limit: 3}}}
~~~

[Card](card.csv)

:::

[One](parts/list.md){.compose}

[Two](parts/list.md){.compose}
""")
        child = self.write('parts/list.md', '---\nclasses: [catalog]\nfile: list.csv\n---\n[Link](list.csv)')
        observations = []

        def observe(ctx, name):
            self.assertIsInstance(ctx.view, SourceView)
            self.assertIs(ctx.view.tree, ctx.ast)
            root, = ctx.view.select(':root')
            self.assertIs(ctx.meta, root.meta_for('hook', name))
            self.assertEqual(len(ctx.sources), 2)
            items = ctx.view.select('Div.catalog')
            self.assertEqual([id(hit.node) for hit in items], list(map(id, ctx.select('Div.catalog'))))
            self.assertIsNot(items[-1].node, items[-2].node)
            self.assertEqual(items[1].meta_for('hook', 'catalog').param('limit'), 3)
            self.assertEqual(items[2].meta.inject('theme.ink', default=None), 'green')
            links = ctx.view.select(':root > Div.catalog Div.catalog Link')
            self.assertEqual([link.closest('Div.catalog').meta['file'] for link in links],
                             [item.meta['file'] for item in items[1:]])
            self.assertEqual([link.closest(':root').path for link in links], [entry] * 3)
            fields = ctx.view.parameters
            self.assertEqual([p for p, _ in fields], [entry, self.root / 'local/card.md', child, child])
            fields[1][1]['file'] = 'ignored'
            observations.append([(hit.path, hit.meta['file']) for hit in items])

        @hook.post_parse('catalog')
        def catalog(ctx):
            observe(ctx, 'catalog')
            ctx.sources[0].params['file'] = 'first.csv'

        @hook.pre_render('look')
        def look(ctx):
            observe(ctx, 'look')

        with patch.object(SourceView, '_from_tree', side_effect=AssertionError('unexpected static re-scan')):
            RenderEngine(catalog, look).render(entry)
        initial = [(entry, 'main.csv'), (self.root / 'local/card.md', 'card.csv'),
                   (child, 'list.csv'), (child, 'list.csv')]
        self.assertEqual(observations, [initial, [*initial[:2], (child, 'first.csv'), initial[-1]]])

    def test_moved_div_resolves_its_relative_source_again_without_consuming_a_second_fence(self):
        entry = self.write('main.md', '''---
build: {post-parse: [move, check-move]}
---
:::: parent
~~~typeast-params
typeast: {context: {source: parts/main.md}}
~~~

::: child
~~~typeast-params
typeast: {context: {source: sub/item.md}}
flag: false
~~~

~~~typeast-params
flag: visible
~~~
:::

::::
''')
        visits = []

        @hook.post_parse('move')
        def move(ctx):
            child, = ctx.view.select('Div.parent > Div.child')
            self.assertEqual(child.path, self.root / 'parts/sub/item.md')
            parent, = ctx.select('Div.parent')
            ctx.ast['blocks'].append(parent['c'][1].pop())

        @hook.post_parse('check-move')
        def check_move(ctx):
            child, = ctx.view.select(':root > Div.child')
            self.assertEqual(child.path, self.root / 'sub/item.md')
            self.assertIs(child.meta['flag'], False)
            self.assertIsNone(child.closest('Div.parent'))

        @renderer.transform('Div.child')
        def collect(ctx):
            visits.append((ctx.path, ctx.meta['flag'], len(ctx.select('CodeBlock'))))

        original = read_source(entry).parameters
        self.assertEqual(original[-1], (self.root / 'parts/sub/item.md', {'flag': False}))
        tree = RenderEngine(move, check_move, collect).render(entry)
        self.assertEqual(visits, [(self.root / 'sub/item.md', False, 1)])
        self.assertEqual(read_source(entry, tree).parameters[-1], (self.root / 'sub/item.md', {'flag': False}))

    def test_live_source_occurrences_and_consumed_fences_are_detached(self):
        child = self.write('child.md', '''---
database: [child.json]
---
::: {.note enabled="yes"}
~~~{.yaml .typeast-params}
database: [part.json]
~~~

Body
:::
''')
        entry = self.write('main.md', '[A](child.md){.compose}\n\n[B](child.md){.compose}')
        tree = RenderEngine().parse(entry)
        view = read_source(entry, tree)
        self.assertIs(view.tree, tree)
        hits = view.select('Div.note > Para')
        self.assertEqual([(m.path, m.meta['database']) for m in hits], [(child, ['part.json'])] * 2)
        self.assertIsNot(hits[0].node, hits[1].node)
        self.assertEqual(view.select('CodeBlock.typeast-params'), [])
        results = view.parameters
        self.assertEqual(results[0], (entry, {}))
        self.assertEqual(results[1:3], results[3:])
        self.assertEqual(results[1:3], ((child, {'database': ['child.json']}),
                                        (child, {'enabled': 'yes', 'database': ['part.json']})))
        results[1][1]['database'].clear()
        results[2][1]['database'].clear()
        self.assertEqual(read_source(entry, tree).parameters[1:3], results[3:])

    def test_structured_diagnostics_for_invalid_source_tree_and_local_options(self):
        source = self.root / 'main.md'
        with self.assertRaises(DiagnosticError) as missing:
            read_source(source)
        self.assertEqual((missing.exception.code, missing.exception.path), ('template_io', str(source)))
        self.write('main.md', 'Body')
        with self.assertRaises(DiagnosticError) as invalid:
            read_source(source, {'blocks': []})
        self.assertEqual((invalid.exception.code, invalid.exception.path), ('invalid_ast', str(source)))
        with self.assertRaises(DiagnosticError) as unknown:
            read_source(source, profile='missing')
        self.assertEqual(unknown.exception.code, 'unknown_profile')
        for options, code in [
            ('level: 1', 'invalid_params'),
            ('params: {wrong: {}}', 'invalid_params'),
            ('typeast: {context: {source: false}}', 'invalid_source'),
            ('profiles: {draft: {classes: [bad]}}', 'invalid_params'),
        ]:
            with self.subTest(options=options):
                self.write('main.md', '::: {.note level="2"}\n~~~{.yaml .typeast-params}\n' + options + '\n~~~\n:::\n')
                with self.assertRaises(DiagnosticError) as error:
                    read_source(source)
                self.assertEqual((error.exception.code, error.exception.path), (code, str(source)))
