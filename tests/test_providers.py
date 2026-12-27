"""Declarative scopes, including boundaries removed by template expansion."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from typeast import RenderEngine, edit_bindings, expanded_markdown, post_parse, renderer
from typeast.workspace import WorkspaceEngine, configure_pandoc


class ProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_pandoc()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding='utf8')
        return path

    def test_inject_requires_default_and_returns_immutable_values(self):
        entry = self.write('doc.md', '''---
renderer: probe
local: here
build: {}
docx: {}
provide:
  demo: {off-switch: false, count: 0, items: [], empty: "", nothing: null, nested: [{a: 1}]}
---
Text
''')

        @renderer('probe')
        def probe(ctx):
            self.assertFalse(hasattr(ctx, 'document_meta'))
            self.assertEqual(ctx.meta, {'local': 'here'})
            with self.assertRaises(TypeError):
                ctx.meta.inject('demo')
            with self.assertRaises(TypeError):
                ctx.meta.inject('demo', None)
            for invalid in ('', '.demo', 'a..b', 1):
                with self.assertRaises(ValueError):
                    ctx.meta.inject(invalid, default=None)
            for name, expected in [('off-switch', False), ('count', 0), ('empty', ''),
                                   ('items', ()), ('nothing', None), ('missing', 'fallback')]:
                self.assertEqual(ctx.meta.inject('demo.' + name, default='fallback'), expected)
            self.assertIsNone(ctx.meta.inject('local', default=None))
            with self.assertRaises(TypeError):
                ctx.meta.inject('demo.nested', default=None)[0]['a'] = 2
            return ctx.blocks

        tree = RenderEngine(probe).render(entry)
        self.assertNotIn('provide', tree['meta'])

    def test_subtree_isolation_through_unbound_div_and_hook_edits(self):
        entry = self.write('doc.md', '''---
renderer: probe
name: root
provide: {theme: {ink: black, size: 10, labels: [old]}}
build: {post-parse: [change]}
---
::::: {renderer="probe" name="parent"}

```{.yaml .typeast-params}
provide: {theme: {ink: blue, labels: [new]}}
```

:::: {.ordinary}

::: {renderer="probe" name="leaf"}
Inner
:::

::::

:::::

::: {renderer="probe" name="sibling"}
Outer
:::
''')
        seen = []

        @post_parse('change')
        def change(ctx):
            with edit_bindings(ctx) as bindings:
                ctx.ast['meta']['provide']['theme']['size'] = 12
                for _, params, _ in bindings:
                    if params.get('name') == 'parent':
                        params['provide']['theme']['ink'] = 'green'

        @renderer('probe')
        def probe(ctx):
            seen.append((ctx.meta['name'], ctx.meta.inject('theme', default=None)))
            return ctx.blocks

        RenderEngine(probe, change).render(entry)
        parent = {'ink': 'green', 'size': 12, 'labels': ('new',)}
        root = {'ink': 'black', 'size': 12, 'labels': ('old',)}
        self.assertEqual(seen, [('leaf', parent), ('parent', parent), ('sibling', root), ('root', root)])

    def test_repeated_templates_profiles_and_relocated_export(self):
        self.write('leaf.md', '''---
renderer: probe
profiles:
  draft: {provide: {theme: {size: 11}}}
---
::: {renderer="probe"}

```{.yaml .typeast-params}
profiles:
  draft: {provide: {theme: {size: 13}}}
```

Inner

:::
''')
        self.write('middle.md', '''---
provide: {theme: {ink: blue}}
profiles:
  draft: {provide: {theme: {ink: green}}}
---
[Here](leaf.md){.compose}
''')
        entry = self.write('doc.md', '''---
profiles:
  draft: {provide: {theme: {ink: black, font: serif}}}
---
[First](middle.md){.compose}

[Second](leaf.md){.compose}
''')
        seen = []

        @renderer('probe')
        def probe(ctx):
            theme = ctx.meta.inject('theme', default={})
            seen.append((theme['ink'], theme['size'], theme['font']))
            return ctx.blocks

        engine = RenderEngine(probe)
        engine.build_profile = 'draft'
        engine.render(entry)
        copy_path = self.write('expanded.md', expanded_markdown(entry, self.root, engine=engine).decode())
        outer = self.write('outer.md', '---\nprovide: {theme: {ink: red}}\n---\n'
                           '[Export](expanded.md){.compose}\n')
        RenderEngine(probe).render(copy_path)
        RenderEngine(probe).render(outer)
        self.assertEqual(seen, [('green', 13, 'serif'), ('green', 11, 'serif'),
                                ('black', 13, 'serif'), ('black', 11, 'serif')] * 3)

    def test_replacement_survives_flattening_and_embedding(self):
        seen = []

        @renderer('probe')
        def probe(ctx):
            seen.append(ctx.meta.inject('theme', default=None))
            return ctx.blocks

        self.write('leaf.md', '---\nrenderer: probe\nprovide: {theme: {size: 10}}\n---\nText')
        entry = self.write('doc.md', '---\nprovide: {theme: {ink: old}}\n---\n'
                           '[Middle](middle.md){.compose}\n')
        outer = self.write('outer.md', '---\nprovide: {theme: {family: serif}}\n---\n'
                           '[Export](expanded.md){.compose}\n')
        for reset in ('null', 'false', '[one]'):
            with self.subTest(reset=reset):
                seen.clear()
                self.write('middle.md', '---\nprovide: {theme: ' + reset + '}\n---\n'
                           '[Leaf](leaf.md){.compose}\n')
                engine = RenderEngine(probe)
                engine.render(entry)
                copy_path = self.write('expanded.md', expanded_markdown(entry, self.root, engine=engine).decode())
                engine.render(copy_path)
                engine.render(outer)
                self.assertEqual(seen, [{'size': 10}] * 3)

    def test_exported_providers_obey_normal_workspace_precedence(self):
        self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\ndefaults = "defaults.yml"\n')
        self.write('defaults.yml', 'provide: {theme: {ink: black, size: 12}}\n'
                   'profiles: {draft: {provide: {theme: {ink: gray}}}}\n')
        entry = self.write('source.md', '---\nrenderer: probe\n'
                           'profiles: {draft: {provide: {theme: {ink: red}}}}\n---\nText')
        seen = []

        @renderer('probe')
        def probe(ctx):
            seen.append(ctx.meta.inject('theme', default=None))
            return ctx.blocks

        def engine(path, profile):
            result = WorkspaceEngine(self.root, path)
            result.register(probe)
            result.build_profile = profile
            return result

        engine(entry, 'draft').render(entry)
        copy = expanded_markdown(entry, self.root, engine=engine(entry, 'draft'))
        copy_path = self.write('expanded.md', copy.decode())
        engine(copy_path, None).render(copy_path)
        engine(copy_path, 'draft').render(copy_path)
        self.assertEqual(seen, [{'ink': 'red', 'size': 12}] * 2 + [{'ink': 'gray', 'size': 12}])

    def test_invalid_providers_fail_during_expansion(self):
        for value in ['null', '[oops]', '{a: {b.c: 1}}', '{"": 1}']:
            for source in ('---\nprovide: %s\n---\nText',
                           '::: {renderer="markdown"}\n\n```{.yaml .typeast-params}\nprovide: %s\n```\n\n:::'):
                with self.subTest(source=source, value=value), self.assertRaisesRegex(ValueError, 'provide'):
                    RenderEngine().expand(self.write('doc.md', source % value))
