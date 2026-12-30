"""The PARSE endpoint returns a scoped tree and optionally exports a Pandoc document."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from typeast import hook, nodes, pandoc, parser, read_source, renderer, toolkit, workspace
from typeast.builtins import assemble, parse_markdown
from typeast.workspace.cli import main
from typeast.workspace import parse


class ParseCommandTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\nsource-root = "."\noutput-dir = "output"\n')

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_parse_replaces_the_old_command_and_workspace_entry(self):
        self.assertIs(workspace.parse, parse)
        self.assertIn('parse', workspace.__all__)
        self.assertNotIn('check', workspace.__all__)
        self.assertFalse(hasattr(workspace, 'check'))
        self.assertFalse(hasattr(workspace.WorkspaceEngine, 'check_assembly'))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            main(['check', 'entry.md'])
        self.assertEqual(caught.exception.code, 2)
        with redirect_stdout(StringIO()) as output, self.assertRaises(SystemExit) as help_exit:
            main(['parse', '--help'])
        self.assertEqual(help_exit.exception.code, 0)
        self.assertIn('post-parse', output.getvalue())
        self.assertIn('pre-render', output.getvalue())
        self.assertIn('--output', output.getvalue())
        self.assertIn('Pandoc JSON', output.getvalue())

    def test_parse_uses_profile_plugins_includes_and_dynamic_children(self):
        config = self.write('custom.toml', '[tool.typeast]\n'
                                           'source-root = "."\n'
                                           'plugins = [{ factory = "sample::plugin" }]\n')
        self.write('profiles.yml', 'profiles: {preview: {parser: children, build: {post-parse: [ast-step], pre-render: [render-step]}}}\n')
        self.write('child.md', '---\nclasses: [custom]\n---\nText')
        root = self.write('entry.md', '---\ninclude: profiles.yml\nbuild: {pre-publish: [word-step, git-review]}\n---\nText')
        expanded = []
        parsed = []

        @parser('children')
        def children(ctx):
            expanded.append(ctx.template.path)
            return assemble(ctx, [Path('child.md')])

        @hook.post_parse('ast-step')
        def ast_step(ctx):
            node, = ctx.select('Div.custom')
            parsed.append(node['c'][1][0]['t'])

        @hook.pre_render('render-step')
        def render_step(ctx):
            self.fail('Parse must not run render preparation')

        @renderer.transform('.custom', name='custom', when='leave')
        def custom(ctx):
            self.fail('Parse must not render leaf parts')

        @hook.pre_publish('word-step', requires_word=True)
        def word_step(ctx):
            self.fail('Parse must not execute Word steps')

        def install(engine):
            engine.register(children, ast_step, render_step, custom, word_step)

        plugin = SimpleNamespace(install=install, prepare_markdown=lambda *_: self.fail('Implicit callback'))
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin) as loader, \
                patch('typeast.engine.docx_writer._render_docx_from_ast') as render_docx, \
                patch('typeast.builtins.hooks.git_review.default_base') as git, \
                patch('typeast.workspace.word.update_with_word') as word, redirect_stdout(StringIO()) as stdout:
            main(['parse', str(root), '--profile', 'preview', '--config', str(config)])
        loader.assert_called_once_with('sample::plugin')
        self.assertEqual(expanded, [root])
        self.assertEqual(parsed, ['Para'])
        self.assertIn('Template parsed', stdout.getvalue())
        render_docx.assert_not_called()
        git.assert_not_called()
        word.assert_not_called()
        self.assertFalse((self.root / 'output').exists())
        self.assertFalse(list(self.root.glob('*.docx')))

    def test_live_tree_keeps_root_child_and_local_scopes_without_rereading_the_entry(self):
        source = self.write('main.md', """---
title: Initial
profiles: {draft: {provide: {ink: blue}}}
params: {transform: {note: {size: 10}}}
---
[First](parts/one.md){.compose #first}

[Second](parts/one.md){.compose #second}
""")
        child = self.write('parts/one.md', """---
classes: [chapter]
label: Chapter
---
::: {.note}
~~~typeast-params
typeast: {context: {source: detail.md}}
params: {transform: {note: {size: 12}}}
~~~

Details

:::
""")
        tree = parse(source, profile='draft', overrides={'title': 'Runtime'})
        self.assertEqual(tree['meta']['title'], 'Runtime')
        self.assertEqual(tree['meta']['provide'], {'ink': 'blue'})
        with patch('typeast.ParameterLoader.load', side_effect=AssertionError('Unexpected second load')):
            view = read_source(source, tree)
        self.assertIs(view.tree, tree)
        root, = view.select(':root')
        self.assertEqual((root.path, root.meta['title']), (source, 'Runtime'))
        chapters = view.select('Div.chapter')
        self.assertEqual([part.path for part in chapters], [child, child])
        self.assertEqual([part.meta['label'] for part in chapters], ['Chapter', 'Chapter'])
        self.assertIsNot(chapters[0].node, chapters[1].node)
        self.assertEqual(chapters[0].meta_for('transform', 'note').param('size'), 10)
        notes = view.select('Div.note > Para')
        self.assertEqual([n.path for n in notes], [child.with_name('detail.md')] * 2)
        self.assertEqual([n.meta_for('transform', 'note').param('size') for n in notes], [12, 12])
        self.assertEqual(notes[0].meta.inject('ink', default=None), 'blue')
        self.assertFalse(view.select('CodeBlock.typeast-params'))
        explicit = read_source(source, tree, overrides={'title': 'Static'})
        self.assertEqual(explicit.select(':root')[0].meta['title'], 'Static')
        self.assertEqual(tree['meta']['title'], 'Runtime')
        self.assertFalse((self.root / 'output').exists())

    def test_export_is_a_pandoc_document_after_post_parse_without_scope_data(self):
        source = self.write('main.md', """---
classes: [book]
title: Test
build: {post-parse: [numbered-references], pre-publish: [git-review]}
provide: {ink: private}
params: {transform: {note: {size: 10}}}
docx: {}
article: {flags: [true, false]}
---
[Main](parts/method.md){.compose #main}

[Appendix](parts/method.md){.compose #appendix}
""")
        self.write('parts/method.md', """---
classes: [chapter]
local: private
---
See [](#energy).

<div id="energy">

$$
E = mc^2
$$

</div>

::: {.note}
~~~typeast-params
value: private
~~~

![Image](sample.png)

:::
""")
        destination = self.root / 'output/文档.ast.json'
        with redirect_stdout(StringIO()) as stdout:
            main(['parse', str(source), '-o', str(destination), '--json', '--set', 'title=文档'])
        self.assertEqual(json.loads(stdout.getvalue()),
                         dict(schema_version=3, command='parse', ok=True, diagnostics=[],
                              source=str(source), profile=None, output=str(destination), resource_base='.',
                              input={'provider': 'filesystem', 'identity': None}))
        data = destination.read_bytes()
        self.assertIn('文档', data.decode('utf-8'))
        self.assertNotIn(b'private', data)
        self.assertNotIn(b'typeast-params', data)
        tree = json.loads(data)
        self.assertEqual(set(tree), {'pandoc-api-version', 'meta', 'blocks'})
        self.assertEqual(set(tree['meta']), {'title', 'article'})
        self.assertEqual(tree['meta']['title'], {'t': 'MetaString', 'c': '文档'})
        self.assertEqual(tree['meta']['article']['c']['flags']['c'],
                         [{'t': 'MetaBool', 'c': True}, {'t': 'MetaBool', 'c': False}])
        self.assertEqual(tree['blocks'][0]['c'][0][1], ['book'])
        self.assertEqual([(p[2][0], toolkit.plain(p[1])) for p in nodes(tree['blocks'], 'Link')],
                         [('#energy', 'Equation 1'), ('#appendix--energy', 'Equation 2')])
        self.assertEqual([p[2][0] for p in nodes(tree['blocks'], 'Image')], ['parts/sample.png'] * 2)
        self.assertEqual(json.loads(pandoc(['-f', 'json', '-t', 'json'], source.parent, data)), tree)
        self.assertEqual(list(destination.parent.iterdir()), [destination])

    def test_export_retains_native_markup_and_encodes_hook_edits_without_mutating_the_ast(self):
        source = self.write('entry.md', '---\nparser: native\nbuild: {post-parse: [edit]}\n---\nText')
        self.write('pyproject.toml', '[tool.typeast]\nplugins = [{ factory = "sample::plugin" }]\n')
        native = dict(t='MetaInlines', c=[dict(t='Emph', c=[dict(t='Str', c='Original')])])
        parsed = []

        @parser('native')
        def native_parser(ctx):
            tree = parse_markdown(ctx.template.body, ctx.template.path.parent)
            tree['meta'] = {'title': native, 'changed': native}
            return tree

        @hook.post_parse('edit')
        def edit(ctx):
            ctx.ast['meta']['changed'] = 'Updated'
            ctx.ast['blocks'].append({'t': 'Para', 'c': [{'t': 'Str', 'c': 'After'}]})
            parsed.append(ctx.ast)

        plugin = SimpleNamespace(install=lambda engine: engine.register(native_parser, edit))
        output = self.root / 'result.json'
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda *_: plugin):
            tree = parse(source)
            self.assertIs(tree, parsed[0])
            self.assertEqual(read_source(source, tree).select(':root')[0].meta['changed'], 'Updated')
            with redirect_stdout(StringIO()):
                main(['parse', str(source), '--output', str(output)])
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[1], tree)
        exported = json.loads(output.read_bytes())
        self.assertEqual(exported['meta'], {'title': native, 'changed': dict(t='MetaString', c='Updated')})
        self.assertEqual(exported['blocks'], tree['blocks'])
        self.assertEqual(toolkit.plain(exported['blocks'][-1]), 'After')

    def test_detects_invalid_template_assembly_and_effective_queues(self):
        child = self.root / 'child.md'
        compose = '[Child](child.md){.compose}'
        cases = [
            ('---\nclasses: typo\n---\nText', None, r'entry\.md: classes must be'),
            (compose, None, r'child\.md'),
            (compose, '---\nclasses: typo\n---\nText', r'child\.md: classes must be'),
            (compose, '[Entry](entry.md){.compose}', 'Circular template reference'),
            ('---\nbuild: {pre-parse: [typo]}\n---\nText', None, 'Unknown preprocessor'),
            ('---\nbuild: {post-render: typo}\n---\nText', None, 'post-render must be a list'),
            ('---\nbuild: {post-render: [typo]}\n---\nText', None, 'unknown postprocessor'),
            ('---\nbuild: {post-publish: [typo]}\n---\nText', None, 'unknown post-publish action'),
            ('---\nbuild: {post-parse: [svg-rasterize]}\n---\nText', None, 'belongs in build.pre-render'),
            ('---\nbuild: {pre-render: [blank-compact]}\n---\nText', None, 'belongs in build.post-parse'),
            ('---\nbuild: {post-render: [word-update]}\n---\nText', None, 'belongs in build.pre-publish'),
            ('---\nbuild: {post-render: [git-review]}\n---\nText', None, 'belongs in build.pre-publish'),
            ('---\nbuild: {pre-publish: [typo]}\n---\nText', None, 'unknown postprocessor'),
        ]
        for entry, nested, error in cases:
            with self.subTest(error=error, entry=entry):
                root = self.write('entry.md', entry)
                if nested is None:
                    child.unlink(missing_ok=True)
                else:
                    self.write('child.md', nested)
                with self.assertRaisesRegex(ValueError, error):
                    parse(root)

    def test_invalid_profile_exits_with_diagnostic(self):
        root = self.write('entry.md', 'Text')
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            main(['parse', str(root), '--profile', 'missing'])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("unknown build profile 'missing'", stderr.getvalue())
