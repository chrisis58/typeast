"""Public metadata, typed CLI parameters and extension-controlled content inputs."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from docx import Document
from typeast import (
    BuildInput, CliOption, DiagnosticError, Metadata, RenderEngine, input_provider, layout,
    parser, post_parse, post_publish, post_render, pre_parse, pre_publish, pre_render, render_docx, transform,
)
from typeast.engine import parse_markdown
from typeast.workspace import check, inspect_extensions, inspect_pipeline, publish, render, render_bytes
from typeast.workspace.cli import main


class ExtensionOptionsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.write('pyproject.toml', '[tool.typeast]\noutput-dir = "output"\n'
                                 'defaults = "defaults.yml"\nplugins = [{factory = "sample::Plugin"}]\n')
        self.write('defaults.yml', '{}\n')
        self.entry = self.write('entry.md', 'Text.\n')
        self.handlers = []
        self.installs = []

        def factory(root, options):
            self.installs.append(root)
            return SimpleNamespace(install=lambda engine: engine.register(*self.handlers))

        loader = patch('typeast.workspace.pipeline.load_callable', return_value=factory)
        self.loader = loader.start()
        self.addCleanup(loader.stop)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def cli(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                main([str(a) for a in args])
                code = 0
            except SystemExit as error:
                code = error.code
        self.assertEqual(code, status, err.getvalue() + out.getvalue())
        return out.getvalue(), err.getvalue()

    def test_all_contexts_share_a_contract_but_never_an_option_namespace(self):
        seen = []

        def observe(ctx, stage):
            self.assertIsInstance(ctx.meta, Metadata)
            self.assertEqual(ctx.meta.param('value'), stage)
            self.assertIsNone(ctx.meta.param('title'))
            self.assertEqual(ctx.meta.inject('palette.ink', default='red'), 'blue')
            self.assertEqual(ctx.meta['nested'], {'values': [0, False]})
            self.assertFalse({'provide', 'params', 'build', 'profiles', 'docx', 'layout'} & ctx.meta.keys())
            self.assertFalse(any(hasattr(ctx, key) for key in ('params', 'inject', 'entry_metadata')))
            with self.assertRaises(TypeError):
                ctx.meta['title'] = 'forbidden'
            ctx.meta['nested']['values'].clear()
            seen.append((stage, ctx.meta['title']))

        def flag(stage):
            return {'--' + stage: CliOption('value')}

        @pre_parse('sample', cli=flag('source'))
        def source(ctx):
            observe(ctx, 'source')
            ctx.template.params['title'] = 'parsed'
            self.assertEqual(ctx.meta['title'], 'draft')
            return ctx.template

        @parser('sample', cli=flag('reader'))
        def reader(ctx):
            observe(ctx, 'reader')
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @post_parse('ast', cli=flag('ast'))
        def ast(ctx):
            observe(ctx, 'ast')
            ctx.ast['meta']['title'] = 'ready'

        @pre_render('prepare', cli=flag('prepare'))
        def prepare(ctx):
            observe(ctx, 'prepare')

        @transform('.sample', name='sample', when='leave', cli=flag('content'))
        def content(ctx):
            observe(ctx, 'content')
            return None

        @layout('.sample', name='sample', cli=flag('page'), validate=lambda values: self.assertEqual(values['value'], 'page'))
        def page(ctx):
            observe(ctx, 'page')

        @post_render('bytes', cli=flag('bytes'))
        def after_render(ctx):
            observe(ctx, 'bytes')
            return ctx.data

        @pre_publish('publish', cli=flag('release'))
        def before_publish(ctx):
            observe(ctx, 'release')
            return ctx.data

        @post_publish('done', cli=flag('done'))
        def done(ctx):
            observe(ctx, 'done')

        self.handlers.extend([source, reader, ast, prepare, content, page, after_render, before_publish, done])
        self.write('entry.md', """---
title: draft
nested: {values: [0, false]}
provide: {palette: {ink: blue}}
parser: sample
classes: [sample]
build:
  pre-parse: [sample]
  post-parse: [ast]
  pre-render: [prepare]
  post-render: [bytes]
  pre-publish: [publish]
  post-publish: [done]
---
Hello
""")
        order = ['source', 'reader', 'ast', 'prepare', 'content', 'page', 'bytes', 'release', 'done']
        self.cli('publish', '--source', 'source', self.entry, '--quiet', *(f'--{s}={s}' for s in order[1:]))
        self.assertEqual(self.installs, [self.root])
        self.assertEqual(seen, list(zip(order, ['draft', 'parsed', 'parsed'] + ['ready'] * 6)))
        self.assertNotIn('params', RenderEngine().render(self.write('plain.md',
                         '---\nparams: {transform: {markdown: {sample: yes}}}\n---\nText'))['meta'])

    def test_local_values_are_typed_isolated_and_more_specific_than_the_run(self):
        results = []

        @transform('.note', name='note', when='leave', cli={'--label': CliOption('label')})
        def note(ctx):
            results.append((ctx.meta.param('label'), ctx.meta.param('edge.enabled', 'missing'),
                            ctx.meta.param('edge.size'), ctx.meta.inject('ink', default='black')))
            ctx.meta.param('edge').clear()
            return None

        self.handlers.append(note)
        self.write('defaults.yml', 'params: {transform: {note: {edge: {enabled: true, size: 2}}}}\n')
        self.write('child.md', '---\nclasses: [note]\nprovide: {ink: null}\n'
                   'params: {transform: {note: {edge: {enabled: false}}}}\n'
                   'profiles: {draft: {params: {transform: {note: {label: local}}}}}\n---\nChild.\n')
        self.write('entry.md', """---
provide: {ink: blue}
build: {profile: draft}
params: {transform: {note: {label: original}}}
profiles: {draft: {params: {transform: {note: {label: draft}}}}}
---
::: {.note label="attribute"}
One
:::

::: {.note}
```{.yaml .typeast-params}
label: null
edge: {size: 0}
```

Two
:::

[Child](child.md){.compose}

::: {.note}
Three
:::
""")
        self.cli('publish', self.entry, '--quiet', '--label', 'runtime')
        self.assertEqual(results, [('attribute', True, 2, 'blue'), (None, True, 0, 'blue'),
                                   ('local', False, 2, None), ('runtime', True, 2, 'blue')])
        results.clear()
        render_bytes(self.entry)
        self.assertEqual(results[-1][0], 'draft')

    def test_repeated_parser_and_transform_see_their_lexical_providers(self):
        visits = []

        @parser('leaf')
        def read(ctx):
            visits.append(('parser', ctx.meta.inject('ink', default=None), ctx.meta.param('size')))
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @transform('.leaf', name='leaf', when='leave')
        def draw(ctx):
            visits.append(('transform', ctx.meta.inject('ink', default=None), ctx.meta.param('size')))
            return None

        self.write('entry.md', '---\nparams: {parser: {leaf: {size: 1}}, transform: {leaf: {size: 2}}}\n'
                   'provide: {ink: gray}\n---\n[A](a.md){.compose}\n\n[B](b.md){.compose}\n')
        self.write('a.md', '---\nprovide: {ink: red}\n---\n[Leaf](leaf.md){.compose}\n')
        self.write('b.md', '---\nprovide: {ink: blue}\n---\n[Leaf](leaf.md){.compose}\n')
        self.write('leaf.md', '---\nparser: leaf\nclasses: [leaf]\n---\nBody.\n')
        RenderEngine(read, draw).render(self.entry)
        self.assertEqual(visits, [('parser', 'red', 1), ('parser', 'blue', 1),
                                  ('transform', 'red', 2), ('transform', 'blue', 2)])

    def test_composed_parser_inherits_enclosing_layout_providers(self):
        visits = []

        @parser('part')
        def part(ctx):
            visits.append(('source', ctx.meta.inject('theme.ink', default=None)))
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @transform('.body', name='body', when='leave')
        def body(ctx):
            visits.append(('content', ctx.meta.inject('theme.ink', default=None)))
            return None

        self.write('entry.md', """---
provide: {theme: {ink: black}}
build: {profile: proof}
profiles: {proof: {}}
---
::: {.page-layout}
```{.yaml .typeast-params}
provide: {theme: {ink: red}}
profiles: {proof: {provide: {theme: {ink: purple}}}}
```

[Inside](group.md){.compose}
:::

[Outside](group.md){.compose}
""")
        self.write('group.md', '[Leaf](leaf.md){.compose}\n')
        self.write('leaf.md', '---\nparser: part\nclasses: [body]\n---\nSample.')
        RenderEngine(part, body).render(self.entry)
        self.assertEqual(visits, [('source', 'purple'), ('source', 'black'),
                                  ('content', 'purple'), ('content', 'black')])

    def test_declared_value_types_order_help_and_inspection(self):
        values = []

        @pre_parse('example', cli={
            '--revision': CliOption('base', metavar='REV', help='Revision to compare'),
            '--weight': CliOption('style.weight', type=int, choices=(3, 4)),
            '--factor': CliOption('factor', type=float),
            '--visible': CliOption('visible', type=bool),
        })
        def record(ctx):
            values.append(tuple(ctx.meta.param(key) for key in ('base', 'style.weight', 'factor', 'visible')))
            return ctx.template

        self.handlers.append(record)
        self.write('entry.md', '---\nbuild: {pre-parse: [example]}\n'
                   'params: {hook: {example: {base: saved, factor: 1.25}}}\n---\nText.')
        self.cli('check', self.entry)
        self.cli('check', '--revision', '0123456', self.entry, '--weight=3', '--factor', '2.25',
                 '--visible=false', '--set', 'params.hook.example.style.weight=8')
        self.cli('inspect', 'pipeline', self.entry, '--set', 'params.hook.example.base=old', '--revision=0001234')
        self.assertEqual(values, [('saved', None, 1.25, None), ('0123456', 8, 2.25, False),
                                  ('0001234', None, 1.25, None)])
        help_text, _ = self.cli('publish', '--config', self.config, '--help')
        self.assertIn('--revision REV', help_text)
        self.assertIn('params.hook.example.base', help_text)
        self.assertIn('--diff-base', help_text)
        render_help, _ = self.cli('render', self.entry, '--help')
        self.assertIn('--revision REV', render_help)
        self.assertNotIn('--diff-base', render_help)
        for fmt in ('plain', 'rich'):
            output, _ = self.cli('inspect', 'hooks', 'example', '--config', self.config, '--format', fmt)
            self.assertIn('--revision', output)
        details = inspect_extensions('hooks', name='example', config=self.config)['detail']['cli']
        self.assertEqual(details['--weight']['path'], 'params.hook.example.style.weight')
        self.assertEqual(details['--weight']['choices'], [3, 4])
        self.assertEqual(details['--revision']['type'], 'str')
        for bad in ('--weight=1', '--factor=inf', '--visible=auto', '--unknown=1', '--revis=hash'):
            out, _ = self.cli('check', self.entry, '--json', bad, status=1)
            error = json.loads(out)['diagnostics'][0]
            self.assertEqual(error['field'], bad.partition('=')[0])
        self.assertEqual(len(values), 3)

    def test_registration_is_atomic_and_invalid_namespaces_fail_before_dispatch(self):
        @transform('.one', name='one', when='leave', cli={'--value': CliOption('a')})
        def one(ctx):
            return None

        @parser('two', cli={'--value': CliOption('b')})
        def two(ctx):
            self.fail('not called')

        engine = RenderEngine(one)
        with self.assertRaisesRegex(ValueError, 'Duplicate CLI option --value'):
            engine.register(two)
        self.assertNotIn('two', engine.parsers)
        self.assertEqual(engine.cli_options['--value'].path, 'params.transform.one.a')
        for flag in ('--final', '--explain', '--set', '--input', '--profile', '--skip-hook', '--output', '-v', 'value', '--bad.value'):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                transform('Div', name='invalid', cli={flag: CliOption('value')})(lambda ctx: None)
        for key in ('.base', 'x..y', 'x y', '', 'x.'):
            with self.assertRaises(ValueError):
                CliOption(key)
        with self.assertRaises(TypeError):
            CliOption('value', type=list)
        with self.assertRaises(TypeError):
            transform('Div', name='invalid', cli={'--wrong': 'value'})(lambda ctx: None)
        for params in ('[]', '{other: {}}', '{hook: []}', '{transform: {one: null}}'):
            self.write('entry.md', f'---\nparams: {params}\n---\nText')
            with self.assertRaises(DiagnosticError) as caught:
                engine.render(self.entry)
            self.assertEqual(caught.exception.code, 'invalid_params')

    def test_skip_hook_filters_each_queue_and_never_implicitly_enables_a_hook(self):
        def forbidden(ctx):
            self.fail('unexpected callback')

        for stage, decorator in [('first', pre_parse), ('last', pre_publish), ('after', post_publish)]:
            self.handlers.append(decorator(stage)(lambda ctx: forbidden(ctx)))
        self.write('entry.md', '---\nbuild: {pre-parse: [first], pre-publish-append: [last], '
                   'post-publish: [after]}\nparams: {hook: {last: {value: 1}}}\n---\nTest.')
        names = {'first', 'last', 'after'}
        plan = inspect_pipeline(self.entry, skip_hooks=names)
        self.assertFalse(any(plan['queues'].values()))
        self.cli('publish', self.entry, '--quiet', *(arg for n in names for arg in ('--skip-hook', n)))
        with self.assertRaisesRegex(TypeError, 'skip_hooks'):
            check(self.entry, skip_hooks='first')
        with self.assertRaisesRegex(DiagnosticError, 'Unknown hook'):
            check(self.entry, skip_hooks=['typo'])
        with self.assertRaisesRegex(DiagnosticError, 'not scheduled'):
            publish(self.entry, skip_hooks=names, overrides={'params': {'hook': {'last': {'value': 2}}}})

    def test_standalone_engine_rejects_an_unscheduled_hook_option(self):
        @pre_parse('echo', cli={'--echo': CliOption('label')})
        def echo(ctx):
            self.fail('a CLI option must not schedule a hook')

        with self.assertRaisesRegex(DiagnosticError, 'not scheduled'):
            RenderEngine(echo).render(self.entry, overrides={'params': {'hook': {'echo': {'label': 'x'}}}})

    def test_registered_transform_accepts_python_overrides(self):
        @transform('.custom', name='custom', when='leave', cli={'--line': CliOption('line')})
        def draw(ctx):
            return [{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.meta.param('line')}]}]

        self.write('entry.md', '---\nclasses: [custom]\n---\nText.\n')
        engine = RenderEngine(draw)
        self.assertEqual(engine.cli_options['--line'].path, 'params.transform.custom.line')
        options = {'params': {'transform': {'custom': {'line': '0123456'}}}}
        data = render_docx(self.entry, engine=engine, overrides=options)
        self.assertEqual(Document(BytesIO(data)).paragraphs[0].text, '0123456')

    def test_extension_flag_is_available_to_workspace_plugins(self):
        @transform('.label', name='label', when='leave', cli={'--extension': CliOption('suffix')})
        def label(ctx):
            return [{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.meta.param('suffix')}]}]

        self.handlers.append(label)
        self.write('entry.md', '---\nclasses: [label]\n---\nText.\n')
        target = self.root / 'result.docx'
        self.cli('render', self.entry, '--extension', '.txt', '-o', target, '--quiet')
        self.assertEqual(Document(target).paragraphs[0].text, '.txt')

    def test_third_party_input_and_nested_render_need_only_public_interfaces(self):
        opened, published, closed = [], [], []

        @input_provider('draft', summary='Open a temporary draft')
        @contextmanager
        def draft(original, selector):
            self.assertIsInstance(original, BuildInput)
            self.assertEqual(original.source, self.entry)
            with TemporaryDirectory() as directory:
                folder = Path(directory).resolve()
                opened.append(selector)
                (folder / 'pyproject.toml').write_bytes(self.config.read_bytes())
                (folder / 'defaults.yml').write_text('{}\n')
                (folder / original.source.name).write_text('---\nclasses: [label]\nbuild: {pre-publish: [compare]}\n'
                                                '---\n' + selector + '\n', encoding='utf-8')
                try:
                    yield original.relocate(folder, provider='draft', identity=selector)
                finally:
                    closed.append(folder)

        @transform('.label', name='label', when='leave', cli={'--prefix': CliOption('prefix')})
        def label(ctx):
            ctx.node['c'][1][0]['c'].insert(0, {'t': 'Str', 'c': ctx.meta.param('prefix', '')})
            return None

        @pre_publish('compare')
        def compare(ctx):
            published.append(ctx.input.identity)
            self.assertEqual(ctx.input.original.config, self.config)
            self.assertEqual(ctx.destination, self.root / 'output/external.docx')
            old = ctx.render_bytes(input='draft:old', profile=lambda names: None)
            self.assertEqual(Document(BytesIO(old)).paragraphs[0].text, 'A-old')
            return ctx.data

        self.handlers.extend([draft, label, compare])
        self.entry = self.root / 'external.md'  # This entry exists only in the selected input.
        self.cli('publish', self.entry, '--quiet', '--input', 'draft:new', '--prefix=A-')
        self.assertEqual(opened, ['new', 'old'])
        self.assertEqual(published, ['new'])
        output = self.root / 'output/external.docx'
        self.assertEqual(Document(output).paragraphs[0].text, 'A-new')
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        self.assertEqual(report['input'], {'provider': 'draft', 'identity': 'new'})
        self.assertEqual(check(self.entry, input='draft:test'), self.entry)
        plan = inspect_pipeline(self.entry, input='draft:test')
        self.assertEqual((plan['source'], plan['config']), (str(self.entry), str(self.config)))
        self.assertEqual(plan['output'], str(output))
        self.assertEqual(plan['input']['identity'], 'test')
        self.assertEqual(inspect_extensions('inputs', name='draft', config=self.config)['detail']['name'], 'draft')
        self.assertTrue(render(self.entry, input='draft:copy').is_file())
        self.assertEqual(Document(BytesIO(render_bytes(self.entry, input='draft:memory'))).paragraphs[0].text, 'memory')
        self.assertEqual(published, ['new'])
        self.assertEqual(len(opened), len(closed))
        for path in closed:
            self.assertFalse(path.exists())
            self.assertNotIn(str(path), str(plan))

    def test_input_cannot_expand_the_executable_plugin_list(self):
        @input_provider('archive')
        @contextmanager
        def archive(original, name):
            with TemporaryDirectory() as directory:
                path = Path(directory)
                (path / 'entry.md').write_text('Only content')
                (path / 'pyproject.toml').write_text('[tool.typeast]\nplugins = [{factory = "other::Plugin"}]\n')
                yield original.relocate(path, provider='archive', identity=name)

        self.handlers.append(archive)
        for selector in ('missing', 'unknown:1', 'archive:', True):
            with self.assertRaises(DiagnosticError):
                check(self.entry, input=selector)
        with self.assertRaisesRegex(DiagnosticError, 'not enabled'):
            publish(self.entry, input='archive:older')
        self.assertFalse(any(args.args[0] == 'other::Plugin' for args in self.loader.call_args_list))
        self.assertFalse((self.root / 'output').exists())

    def test_removing_the_declaration_also_removes_its_cli_flag(self):
        from typeast.builtins import git_input

        with patch('typeast.workspace.pipeline.WORKSPACE_EXTENSIONS', (git_input,)):
            help_text, _ = self.cli('publish', self.entry, '--help')
            self.assertNotIn('--diff-base', help_text)
            output, _ = self.cli('inspect', 'pipeline', self.entry, '--json', '--diff-base', 'HEAD', status=1)
            self.assertEqual(json.loads(output)['diagnostics'][0]['code'], 'unknown_option')

    def test_public_surface_does_not_keep_a_review_specific_api(self):
        import inspect
        import typeast
        from typeast.workspace import WorkspaceEngine

        engine = WorkspaceEngine(self.root, self.entry, config={})
        self.assertIs(engine._hooks['git-review'].callback, typeast.builtins.git_review)
        self.assertEqual(engine.cli_options['--diff-base'].path, 'params.hook.git-review.base')
        self.assertEqual(engine.cli_options['--diff-base'].option.parse('--diff-base', '0123456'), '0123456')
        for api in (check, render, render_bytes, inspect_pipeline, publish):
            args = inspect.signature(api).parameters
            self.assertTrue({'input', 'skip_hooks', 'overrides'} <= args.keys())
            self.assertFalse({'diff_base', 'diff_target', 'diff_deletions', 'no_diff'} & args.keys())
        self.assertFalse(hasattr(engine, 'no_diff'))
        self.assertFalse(hasattr(engine, 'entry_metadata'))
        for package in ('engine', 'workspace'):
            folder = Path(typeast.__file__).parent / package
            for file in folder.glob('*.py'):
                text = file.read_text(encoding='utf-8')
                self.assertNotIn('git-review', text)
                self.assertNotIn('--diff-base', text)

    def test_provider_errors_are_limited_to_its_own_entry_and_exit(self):
        @input_provider('temp')
        @contextmanager
        def source(host, selector):
            if selector == 'open':
                raise KeyError('open')
            yield host.relocate(host.root, provider='temp', identity=selector)
            if selector == 'close':
                raise KeyError('close')

        @transform('.bad', name='bad', when='leave')
        def bad(ctx):
            raise KeyError('render')

        self.handlers.extend([source, bad])
        for selector in ('open', 'close'):
            with self.subTest(selector=selector):
                with self.assertRaises(DiagnosticError) as caught:
                    check(self.entry, input='temp:' + selector)
                error = caught.exception
                self.assertEqual((error.stage, error.extension, error.path), ('input', 'temp', str(self.entry)))
                self.assertIsInstance(error.__cause__, KeyError)
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry, input='temp:valid', overrides={'classes': ['bad']})
        self.assertEqual((caught.exception.stage, caught.exception.extension), ('transform', 'bad'))

    def test_plugin_initialization_and_parameter_checks_identify_the_callback(self):
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: 1/0):
            with self.assertRaises(DiagnosticError) as caught:
                check(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.extension, error.path), ('plugin', 'sample::Plugin', str(self.config)))
        self.assertIsInstance(error.__cause__, ZeroDivisionError)

        def validate(classes, params, path):
            raise KeyError('option')

        engine = RenderEngine()
        engine.register_parameter_check(validate)
        with self.assertRaises(DiagnosticError) as caught:
            engine.render(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.path), ('parameter-check', str(self.entry)))
        self.assertEqual(error.extension, validate.__qualname__)
