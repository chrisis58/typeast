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
    BuildInput, CliOption, DiagnosticError, Metadata, RenderEngine, hook, input_provider, parser,
    render_docx, renderer, toolkit,
)
from typeast.builtins import parse_markdown
from typeast.workspace import parse, inspect_extensions, inspect_pipeline, publish, render, render_bytes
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

        @hook.pre_parse('sample', cli=flag('source'))
        def source(ctx):
            observe(ctx, 'source')
            ctx.template.params['title'] = 'parsed'
            self.assertEqual(ctx.meta['title'], 'draft')
            return ctx.template

        @parser('sample', cli=flag('reader'))
        def reader(ctx):
            observe(ctx, 'reader')
            return parse_markdown(ctx.template.body, ctx.template.path.parent)

        @hook.post_parse('ast', cli=flag('ast'))
        def ast(ctx):
            observe(ctx, 'ast')
            ctx.ast['meta']['title'] = 'ready'

        @hook.pre_render('prepare', cli=flag('prepare'))
        def prepare(ctx):
            observe(ctx, 'prepare')

        @renderer.transform('.sample', name='sample', when='leave', cli=flag('content'))
        def content(ctx):
            observe(ctx, 'content')
            ctx.section.mark()

        @renderer.layout('.sample', name='sample', cli=flag('page'),
                         validate=lambda values: self.assertEqual(values['value'], 'page'))
        def page(ctx):
            observe(ctx, 'page')

        @hook.post_render('bytes', cli=flag('bytes'))
        def after_render(ctx):
            observe(ctx, 'bytes')
            return ctx.data

        @hook.pre_publish('publish', cli=flag('release'))
        def before_publish(ctx):
            observe(ctx, 'release')
            return ctx.data

        @hook.post_publish('done', cli=flag('done'))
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

        @renderer.transform('.note', name='note', when='leave', cli={'--label': CliOption('label')})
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

        @renderer.transform('.leaf', name='leaf', when='leave')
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

        @renderer.transform('.body', name='body', when='leave')
        def body(ctx):
            visits.append(('content', ctx.meta.inject('theme.ink', default=None)))
            return None

        self.write('entry.md', """---
provide: {theme: {ink: black}}
build: {profile: proof}
profiles: {proof: {}}
---
::: {.page-layout .section}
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

        @hook.pre_parse('example', cli={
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
        self.cli('parse', self.entry)
        self.cli('parse', '--revision', '0123456', self.entry, '--weight=3', '--factor', '2.25',
                 '--visible=false', '--set', 'params.hook.example.style.weight=8')
        self.cli('inspect', 'pipeline', self.entry, '--set', 'params.hook.example.base=old', '--revision=0001234')
        self.assertEqual(values, [('saved', None, 1.25, None), ('0123456', 8, 2.25, False),
                                  ('0001234', None, 1.25, None)])
        for command in ('parse', 'render', 'publish'):
            help_text, _ = self.cli(command, '--config', self.config, '--help')
            self.assertIn('--revision REV', help_text)
            self.assertIn('params.hook.example.base', help_text)
            self.assertIn('--diff-base', help_text)
        for fmt in ('plain', 'rich'):
            output, _ = self.cli('inspect', 'hooks', 'example', '--config', self.config, '--format', fmt)
            self.assertIn('--revision', output)
        details = inspect_extensions('hooks', name='example', config=self.config)['detail']['cli']
        self.assertEqual(details['--weight']['path'], 'params.hook.example.style.weight')
        self.assertEqual(details['--weight']['choices'], [3, 4])
        self.assertEqual(details['--revision']['type'], 'str')
        for bad in ('--weight=1', '--factor=inf', '--visible=auto', '--unknown=1', '--revis=hash'):
            out, _ = self.cli('parse', self.entry, '--json', bad, status=1)
            error = json.loads(out)['diagnostics'][0]
            self.assertEqual(error['field'], bad.partition('=')[0])
        self.assertEqual(len(values), 3)

    def test_registration_is_atomic_and_invalid_namespaces_fail_before_dispatch(self):
        @renderer.transform('.one', name='one', when='leave', cli={'--value': CliOption('a')})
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
                renderer.transform('Div', name='invalid', cli={flag: CliOption('value')})(lambda ctx: None)
        for key in ('.base', 'x..y', 'x y', '', 'x.'):
            with self.assertRaises(ValueError):
                CliOption(key)
        with self.assertRaises(TypeError):
            CliOption('value', type=list)
        with self.assertRaises(TypeError):
            renderer.transform('Div', name='invalid', cli={'--wrong': 'value'})(lambda ctx: None)
        for params in ('[]', '{other: {}}', '{hook: []}', '{transform: {one: null}}'):
            self.write('entry.md', f'---\nparams: {params}\n---\nText')
            with self.assertRaises(DiagnosticError) as caught:
                engine.render(self.entry)
            self.assertEqual(caught.exception.code, 'invalid_params')

    def test_publication_options_are_loaded_consistently_but_only_executed_by_publish(self):
        calls = []

        @hook.pre_publish('stamp', cli={'--stamp': CliOption('text')})
        def stamp(ctx):
            calls.append(ctx.meta.param('text'))
            return ctx.data

        self.handlers.append(stamp)
        self.write('entry.md', '---\nbuild: {pre-publish: [stamp]}\n---\nText.')
        for command in ('parse', 'render', 'publish'):
            with self.subTest(command=command):
                self.cli(command, self.entry, '--stamp', 'sample')
                self.assertEqual(calls, ['sample'] if command == 'publish' else [])
                _, err = self.cli(command, self.entry, '--skip-hook', 'stamp', '--stamp', 'inactive', status=1)
                self.assertIn('not scheduled', err)

    def test_skip_hook_filters_each_queue_and_never_implicitly_enables_a_hook(self):
        def forbidden(ctx):
            self.fail('unexpected callback')

        for stage, decorator in [('first', hook.pre_parse), ('last', hook.pre_publish), ('after', hook.post_publish)]:
            self.handlers.append(decorator(stage)(lambda ctx: forbidden(ctx)))
        self.write('entry.md', '---\nbuild: {pre-parse: [first], pre-publish-append: [last], '
                   'post-publish: [after]}\nparams: {hook: {last: {value: 1}}}\n---\nTest.')
        names = {'first', 'last', 'after'}
        plan = inspect_pipeline(self.entry, skip_hooks=names)
        self.assertFalse(any(plan['queues'].values()))
        self.cli('publish', self.entry, '--quiet', *(arg for n in names for arg in ('--skip-hook', n)))
        with self.assertRaisesRegex(TypeError, 'skip_hooks'):
            parse(self.entry, skip_hooks='first')
        with self.assertRaisesRegex(DiagnosticError, 'Unknown hook'):
            parse(self.entry, skip_hooks=['typo'])
        with self.assertRaisesRegex(DiagnosticError, 'not scheduled'):
            publish(self.entry, skip_hooks=names, overrides={'params': {'hook': {'last': {'value': 2}}}})

    def test_standalone_engine_rejects_an_unscheduled_hook_option(self):
        @hook.pre_parse('echo', cli={'--echo': CliOption('label')})
        def echo(ctx):
            self.fail('a CLI option must not schedule a hook')

        with self.assertRaisesRegex(DiagnosticError, 'not scheduled'):
            RenderEngine(echo).render(self.entry, overrides={'params': {'hook': {'echo': {'label': 'x'}}}})

    def test_registered_transform_accepts_python_overrides(self):
        @renderer.transform('.custom', name='custom', when='leave', cli={'--line': CliOption('line')})
        def draw(ctx):
            return [{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.meta.param('line')}]}]

        self.write('entry.md', '---\nclasses: [custom]\n---\nText.\n')
        engine = RenderEngine(draw)
        self.assertEqual(engine.cli_options['--line'].path, 'params.transform.custom.line')
        options = {'params': {'transform': {'custom': {'line': '0123456'}}}}
        data = render_docx(self.entry, engine=engine, overrides=options)
        self.assertEqual(Document(BytesIO(data)).paragraphs[0].text, '0123456')

    def test_extension_flag_is_available_to_workspace_plugins(self):
        @renderer.transform('.label', name='label', when='leave', cli={'--extension': CliOption('suffix')})
        def label(ctx):
            return [{'t': 'Para', 'c': [{'t': 'Str', 'c': ctx.meta.param('suffix')}]}]

        self.handlers.append(label)
        self.write('entry.md', '---\nclasses: [label]\n---\nText.\n')
        target = self.root / 'result.docx'
        self.cli('render', self.entry, '--extension', '.txt', '-o', target, '--quiet')
        self.assertEqual(Document(target).paragraphs[0].text, '.txt')

    def test_filesystem_is_the_same_default_for_each_command_and_loads_plugins_once(self):
        origin = {'provider': 'filesystem', 'identity': None}
        seen = []

        @hook.pre_publish('record')
        def record(ctx):
            seen.append(ctx.input)
            self.assertIs(ctx.input.original, ctx.input)
            self.assertFalse(ctx.input.is_relocated)
            self.assertEqual((ctx.input.root, ctx.input.source), (self.root, self.entry))
            return ctx.data

        self.handlers.append(record)
        self.entry.write_text('---\nbuild: {pre-publish: [record]}\n---\nLocal edits', encoding='utf8')
        for args in ((), ('--input', 'filesystem')):
            with self.subTest(args=args):
                self.installs.clear()
                parsed, _ = self.cli('parse', self.entry, '--json', *args)
                plan, _ = self.cli('inspect', 'pipeline', self.entry, '--final', '--json', *args)
                self.assertEqual(json.loads(parsed)['input'], origin)
                self.assertEqual(json.loads(plan)['input'], origin)
                target = self.root / ('explicit.docx' if args else 'default.docx')
                self.cli('render', self.entry, '--quiet', '-o', target, *args)
                self.assertEqual(Document(target).paragraphs[-1].text, 'Local edits')
                self.cli('publish', self.entry, '--quiet', *args)
                self.assertEqual(self.installs, [self.root] * 4)
                report = json.loads((self.root / 'output/entry.build.json').read_bytes())
                self.assertEqual(report['input'], origin)
                self.assertEqual(Document(self.root / 'output/entry.docx').paragraphs[-1].text, 'Local edits')
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual((seen[0].provider, seen[0].identity, seen[0].selector), ('filesystem', None, None))

    def test_default_is_a_provider_declaration_and_supports_an_unqualified_name(self):
        events = []

        @input_provider('in-place')
        @contextmanager
        def in_place(original, selector):
            events.append((original.provider, selector))
            yield original
            events.append('closed')

        with patch('typeast.builtins._defaults.default_input', return_value=in_place):
            doc = parse(self.entry)
            self.assertEqual(doc.provider, 'in-place')
            self.assertEqual(Document(BytesIO(render_bytes(doc))).paragraphs[0].text, 'Text.')
            self.assertEqual(events, [('in-place', None), 'closed'] * 2)
            self.assertEqual(self.installs, [self.root] * 2)

    def test_nested_render_defaults_to_the_host_even_when_the_target_is_relocated(self):
        @input_provider('draft')
        @contextmanager
        def draft(host, selector):
            self.assertIsNone(selector)
            with TemporaryDirectory() as folder:
                selected = host.relocate(folder)
                selected.source.write_text('---\nbuild: {pre-publish: [compare]}\n---\nDraft', encoding='utf8')
                selected.config.write_bytes(self.config.read_bytes())
                (selected.root / 'defaults.yml').write_text('{}', encoding='utf8')
                yield selected

        checked = []

        @hook.pre_publish('compare')
        def compare(ctx):
            checked.append(ctx.input.provider)
            self.assertTrue(ctx.input.is_relocated)
            self.assertIsNone(ctx.input.identity)
            self.assertEqual(Document(BytesIO(ctx.render_bytes())).paragraphs[0].text, 'Text.')
            return ctx.data

        self.handlers.extend([draft, compare])
        output = publish(self.entry, input='draft')
        self.assertEqual(checked, ['draft'])
        self.assertEqual(output, self.root / 'output/entry.docx')
        self.assertEqual(Document(output).paragraphs[-1].text, 'Draft')
        self.assertEqual(json.loads(output.with_suffix('.build.json').read_bytes())['input'],
                         {'provider': 'draft', 'identity': None})

    def test_nested_input_uses_host_providers_even_when_the_target_plugin_set_changes(self):
        # The target still supplies its own render options and pre-publish hook.
        opened, compared, rendered, registries = [], [], [], []

        def factory(root, options):
            label = options.pop('label')

            @input_provider('edition')
            @contextmanager
            def edition(original, selector):
                opened.append((root, label, selector))
                yield original.relocate(root / selector)

            @hook.pre_render('observe')
            def observe(ctx):
                rendered.append(label)

            @hook.pre_publish('compare')
            def compare(ctx):
                data = ctx.render_bytes(input='edition::approved', role='reference')
                compared.append(Document(BytesIO(data)).paragraphs[0].text)
                return ctx.data

            def install(engine):
                handlers = [observe, compare]
                if options.get('provides', True):
                    handlers.append(edition)
                engine.register(*handlers)
                registries.append(engine.input_providers)

            return SimpleNamespace(install=install)

        def configure(prefix, label, provides):
            self.write(prefix + 'pyproject.toml', '[tool.typeast]\n[[tool.typeast.plugins]]\n'
                       'factory = "sample::Plugin"\n'
                       f'options = {{label = "{label}", provides = {str(provides).lower()}}}\n')

        self.loader.return_value = factory
        configure('', 'host', True)
        configure('approved/', 'baseline', False)
        self.write('approved/entry.md', '---\nbuild: {pre-render: [observe]}\n---\nApproved')
        self.write('target/entry.md', '---\nbuild: {pre-render: [observe], pre-publish: [compare]}\n---\nDraft')
        self.write('target/approved/entry.md', 'Wrong baseline')
        self.write('target/approved/pyproject.toml', '[tool.typeast]\n')
        for provides in (False, True):
            with self.subTest(target_registers_provider=provides):
                opened.clear()
                compared.clear()
                rendered.clear()
                registries.clear()
                configure('target/', 'selected', provides)
                output = publish(self.entry, input='edition::target', output=self.root / f'{provides}.docx')
                self.assertEqual(opened, [(self.root, 'host', 'target'), (self.root, 'host', 'approved')])
                self.assertEqual(rendered, ['selected', 'baseline'])
                host, target, baseline = registries
                self.assertIs(target, host)
                self.assertIs(baseline, host)
                self.assertEqual(compared, ['Approved'])
                self.assertEqual(Document(output).paragraphs[0].text, 'Draft')

    def test_provider_exit_cannot_suppress_build_or_preview_diagnostics(self):
        failures = []

        @input_provider('catch')
        @contextmanager
        def catch(host, selector):
            try:
                yield host
            except DiagnosticError as error:
                failures.append(error)
                # Returning here requests suppression under the context manager protocol.

        self.handlers.append(catch)
        self.write('entry.md', '---\nbuild: {post-parse: [missing]}\n---\nText')
        for command in (parse, inspect_pipeline):
            with self.subTest(command=command):
                with self.assertRaises(DiagnosticError) as caught:
                    command(self.entry, input='catch')
                self.assertIs(caught.exception, failures[-1])
                self.assertEqual(caught.exception.code, 'unknown_hook')
                self.assertEqual(caught.exception.input, {'provider': 'catch', 'identity': None})
        for command in (('parse',), ('inspect', 'pipeline')):
            text, _ = self.cli(*command, self.entry, '--input', 'catch', '--json', status=1)
            self.assertEqual(json.loads(text)['diagnostics'][0]['code'], 'unknown_hook')

    def test_completed_work_survives_input_cleanup_failure(self):
        snapshots = []

        @input_provider('failing-close')
        @contextmanager
        def failing_close(host, selector):
            with TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                snapshots.append(root)
                for name in ('pyproject.toml', 'defaults.yml', 'entry.md'):
                    (root / name).write_bytes((self.root / name).read_bytes())
                yield host.relocate(root).pin('pinned')
            raise OSError('Cannot close input')

        @hook.post_parse('review')
        def review(ctx):
            ctx.warn('source_note', 'Check this source')

        self.handlers.extend([failing_close, review])
        self.write('entry.md', '---\nbuild: {post-parse: [review]}\n---\nText')
        options = (self.entry, '--input', 'failing-close::revision', '--json')
        target = self.root / 'export.json'
        text, _ = self.cli('parse', *options, '-o', target, status=1)
        parsed = json.loads(text)
        self.assertEqual(parsed['output'], str(target))
        self.assertIn('blocks', json.loads(target.read_bytes()))
        warning, = parsed['warnings']
        self.assertEqual(warning['path'], 'entry.md')
        self.assertEqual(warning['input'], {'provider': 'failing-close', 'identity': 'pinned'})
        self.assertEqual(parsed['diagnostics'][0]['stage'], 'input')

        # Neither a parse without -o nor an existing file proves that this call wrote anything.
        for extra in ((), ('-o', target)):
            text, _ = self.cli('parse', *options, *extra, status=1)
            self.assertNotIn('output', json.loads(text))
        for final in (False, True):
            flags = ('--final',) if final else ()
            text, _ = self.cli('inspect', 'pipeline', *options, *flags, status=1)
            result = json.loads(text)
            self.assertEqual(result['warnings'], [warning])
            self.assertEqual(result['coverage']['executed'][-1], 'defer' if final else 'post-parse')
            self.assertEqual(result['coverage']['planned'], [])
            diagnostic, = result['diagnostics']
            self.assertEqual((diagnostic['stage'], diagnostic['extension']), ('input', 'failing-close'))
            self.assertEqual(diagnostic['input'], warning['input'])
            with self.assertRaises(DiagnosticError) as caught:
                inspect_pipeline(self.entry, input='failing-close::revision', final=final)
            self.assertEqual(caught.exception.coverage, result['coverage'])
            self.assertEqual([item.as_dict() for item in caught.exception.warnings], [warning])
            self.assertFalse(any(p.name in text or p.exists() for p in snapshots))

    def test_provider_cleanup_failure_preserves_the_build_error(self):
        @input_provider('failing-close')
        @contextmanager
        def failing_close(host, selector):
            try:
                yield host
            finally:
                raise OSError('Cannot close input')

        self.handlers.append(failing_close)
        self.write('entry.md', '---\nbuild: {post-parse: [missing]}\n---\nText')
        with self.assertRaises(DiagnosticError) as caught:
            parse(self.entry, input='failing-close')
        self.assertEqual(caught.exception.code, 'unknown_hook')
        cleanup, = caught.exception.related
        self.assertEqual((cleanup.code, cleanup.stage, cleanup.extension), ('io_error', 'input', 'failing-close'))
        self.assertEqual(cleanup.input, caught.exception.input)
        text, _ = self.cli('parse', self.entry, '--input', 'failing-close', '--json', status=1)
        self.assertEqual([item['code'] for item in json.loads(text)['diagnostics']], ['unknown_hook', 'io_error'])

        self.write('entry.md', '---\nbuild: {post-parse: [absent-a, absent-b]}\n---\nText')
        text, _ = self.cli('inspect', 'pipeline', self.entry, '--input', 'failing-close', '--json', status=1)
        result = json.loads(text)
        self.assertEqual([item['code'] for item in result['diagnostics']],
                         ['unknown_hook', 'unknown_hook', 'io_error'])
        self.assertEqual(result['coverage'], {'executed': ['init'], 'planned': []})

    def test_input_selector_validation_distinguishes_bad_requests_and_provider_errors(self):
        for value, code, stage in (
            ('filesystem::other', 'invalid_input', 'input'), ('git', 'invalid_input', 'input'),
            ('filesystem::', 'invalid_input', None), ('git:: ', 'invalid_input', None),
            ('::version', 'invalid_input', None), ('', 'invalid_input', None),
            ('unknown', 'unknown_input', None), ('unknown::v1', 'unknown_input', None),
        ):
            with self.subTest(value=value), self.assertRaises(DiagnosticError) as failure:
                parse(self.entry, input=value)
            error = failure.exception
            self.assertEqual((error.code, error.stage, error.field), (code, stage, 'input'))
            self.assertNotIn(':None', str(error))
            if stage:
                self.assertEqual(error.extension, value.partition('::')[0])
                self.assertEqual(error.path, str(self.entry))
        self.assertFalse((self.root / 'output').exists())

    def test_single_colon_inputs_are_rejected_before_provider_discovery(self):
        for value in ('git:HEAD', 'draft:latest'):
            with self.subTest(value=value):
                with self.assertRaises(DiagnosticError) as caught:
                    parse(self.entry, input=value)
                detail = caught.exception.as_dict()
                self.assertEqual((detail['code'], detail['field']), ('invalid_input', 'input'))
                self.assertIn('PROVIDER::SELECTOR', detail['message'])
                _, message = self.cli('parse', self.entry, '--input', value, '--format', 'plain', status=1)
                self.assertIn('PROVIDER::SELECTOR', message)
                data, _ = self.cli('parse', self.entry, '--input', value, '--json', status=1)
                self.assertEqual(json.loads(data)['diagnostics'], [detail])
        self.assertEqual(self.installs, [])

    def test_input_provider_cannot_impersonate_another_provider_or_discard_the_host(self):
        @input_provider('bad')
        @contextmanager
        def bad(original, selector):
            if selector == 'foreign':
                yield BuildInput(original.source, original.config, 'filesystem')
            elif selector == 'path':
                yield BuildInput(original.source, self.root / 'other.toml', 'bad', selector)
            elif selector == 'identity':
                yield original.pin(' ')
            elif selector == 'empty':
                yield original.pin('v1', selector='')
            else:
                yield None

        self.handlers.append(bad)
        for value in ('foreign', 'path', 'identity', 'empty', 'missing'):
            with self.subTest(value=value), self.assertRaises(DiagnosticError) as failure:
                parse(self.entry, input='bad::' + value)
            error = failure.exception
            self.assertEqual((error.code, error.stage, error.extension), ('invalid_input', 'input', 'bad'))
            self.assertEqual(error.input, {'provider': 'bad', 'selector': value})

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
                    yield original.relocate(folder).pin(selector)
                finally:
                    closed.append(folder)

        @renderer.transform('.label', name='label', when='leave', cli={'--prefix': CliOption('prefix')})
        def label(ctx):
            ctx.node['c'][1][0]['c'].insert(0, {'t': 'Str', 'c': ctx.meta.param('prefix', '')})
            return None

        @hook.pre_publish('compare')
        def compare(ctx):
            published.append(ctx.input.identity)
            self.assertEqual(ctx.input.original.config, self.config)
            self.assertEqual(ctx.destination, self.root / 'output/external.docx')
            old = ctx.render_bytes(input='draft::old', profile=lambda names: None)
            self.assertEqual(Document(BytesIO(old)).paragraphs[0].text, 'A-old')
            return ctx.data

        self.handlers.extend([draft, label, compare])
        self.entry = self.root / 'external.md'  # This entry exists only in the selected input.
        self.cli('publish', self.entry, '--quiet', '--input', 'draft::new', '--prefix=A-')
        self.assertEqual(opened, ['new', 'old'])
        self.assertEqual(published, ['new'])
        output = self.root / 'output/external.docx'
        self.assertEqual(Document(output).paragraphs[0].text, 'A-new')
        report = json.loads(output.with_suffix('.build.json').read_bytes())
        self.assertEqual(report['input'], {'provider': 'draft', 'identity': 'new'})
        self.assertEqual(toolkit.plain(parse(self.entry, input='draft::test')['blocks']), 'test')
        plan = inspect_pipeline(self.entry, input='draft::test')
        self.assertEqual((plan['source'], plan['config']), (str(self.entry), str(self.config)))
        self.assertEqual(plan['output'], str(output))
        self.assertEqual(plan['input']['identity'], 'test')
        self.assertEqual(inspect_extensions('inputs', name='draft', config=self.config)['detail']['name'], 'draft')
        self.assertTrue(render(self.entry, input='draft::copy').is_file())
        self.assertEqual(Document(BytesIO(render_bytes(self.entry, input='draft::memory'))).paragraphs[0].text, 'memory')
        self.assertEqual(published, ['new'])
        self.assertEqual(len(opened), len(closed))
        for path in closed:
            self.assertFalse(path.exists())
            self.assertNotIn(str(path), str(plan))

    def test_nested_input_diagnostic_keeps_inner_source_role_and_external_paths(self):
        opened = []

        @input_provider('edition')
        @contextmanager
        def edition(host, name):
            with TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                opened.append(root)
                (root / host.config.name).write_bytes(host.config.read_bytes())
                (root / 'defaults.yml').write_text('{}', encoding='utf8')
                body = ('---\nbuild: {pre-publish: [compare]}\n---\nCurrent'
                        if name == 'latest' else '[Part](part.md){.compose}')
                (root / host.source.name).write_text(body, encoding='utf8')
                (root / 'part.md').write_text('::: bad\nText\n:::', encoding='utf8')
                yield host.relocate(root).pin('resolved-' + name)

        @renderer.transform('Div.bad')
        def broken(ctx):
            raise DiagnosticError('bad_section', f'{ctx.path}: invalid section', field='mode', path=ctx.path,
                                  hint=f'Check {ctx.path.as_posix()} and {self.config}')

        @hook.pre_publish('compare')
        def compare(ctx):
            return ctx.render_bytes(input='edition::v1', role='reference')

        self.handlers.extend([edition, compare, broken])
        with self.assertRaises(DiagnosticError) as caught:
            publish(self.entry, input='edition::latest')
        error = caught.exception
        self.assertEqual((error.code, error.path, error.stage, error.extension, error.field),
                         ('bad_section', 'part.md', 'transform', 'transform::broken', 'mode'))
        self.assertEqual(error.input, {'provider': 'edition', 'identity': 'resolved-v1', 'role': 'reference'})
        self.assertEqual(error.hint, f'Check part.md and {self.config}')
        self.assertIn('reference', str(error))
        self.assertNotIn('latest', str(error))
        self.assertEqual(len(opened), 2)
        for root in opened:
            self.assertFalse(root.exists())
            self.assertNotIn(root.name, json.dumps(error.as_dict()))
        error.as_dict()['input']['identity'] = 'mutated'
        self.assertEqual(error.input['identity'], 'resolved-v1')
        with self.assertRaises(DiagnosticError) as current:
            render_bytes(self.entry, overrides={'classes': ['bad']})
        self.assertEqual(current.exception.path, str(self.entry))
        self.assertEqual(current.exception.input, {'provider': 'filesystem', 'identity': None})

    def test_input_post_publish_error_is_mapped_before_saving_the_failure_report(self):
        roots = []

        @input_provider('edition')
        @contextmanager
        def edition(host, name):
            with TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                roots.append(root)
                (root / host.config.name).write_bytes(host.config.read_bytes())
                (root / 'defaults.yml').write_text('{}', encoding='utf8')
                (root / host.source.name).write_text('---\nbuild: {post-publish: [reject]}\n---\nText')
                yield host.relocate(root).pin(name)

        @hook.post_publish('reject')
        def reject(ctx):
            raise DiagnosticError('invalid_result', f'Check {roots[-1] / "entry.md"}', path=ctx.docx)

        self.handlers.extend([edition, reject])
        with self.assertRaises(DiagnosticError) as caught:
            publish(self.entry, input='edition::proof')
        report = json.loads((self.root / 'output/entry.build.json').read_bytes())
        action = report['hooks']['post-publish'][0]['reject']
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(action['diagnostic'], caught.exception.as_dict())
        self.assertEqual(action['diagnostic']['input'], {'provider': 'edition', 'identity': 'proof'})
        self.assertEqual(action['diagnostic']['path'], str(self.root / 'output/entry.docx'))
        self.assertEqual(action['error'], 'Check entry.md')
        self.assertNotIn(roots[-1].name, json.dumps(report))

    def test_input_cannot_expand_the_executable_plugin_list(self):
        @input_provider('archive')
        @contextmanager
        def archive(original, name):
            with TemporaryDirectory() as directory:
                path = Path(directory)
                (path / 'entry.md').write_text('Only content')
                (path / 'pyproject.toml').write_text('[tool.typeast]\nplugins = [{factory = "other::Plugin"}]\n')
                yield original.relocate(path).pin(name)

        self.handlers.append(archive)
        for selector in ('missing', 'unknown::1', 'archive::', True):
            with self.assertRaises(DiagnosticError):
                parse(self.entry, input=selector)
        with self.assertRaisesRegex(DiagnosticError, 'not enabled'):
            publish(self.entry, input='archive::older')
        self.assertFalse(any(args.args[0] == 'other::Plugin' for args in self.loader.call_args_list))
        self.assertFalse((self.root / 'output').exists())

    def test_removing_the_declaration_also_removes_its_cli_flag(self):
        from typeast.builtins.git_input import git_input

        with patch('typeast.builtins._defaults.workspace_extensions', return_value=(git_input,)):
            help_text, _ = self.cli('publish', self.entry, '--help')
            self.assertNotIn('--diff-base', help_text)
            output, _ = self.cli('inspect', 'pipeline', self.entry, '--json', '--diff-base', 'HEAD', status=1)
            self.assertEqual(json.loads(output)['diagnostics'][0]['code'], 'unknown_option')

    def test_public_surface_does_not_keep_a_review_specific_api(self):
        import inspect
        import typeast
        from typeast.builtins.hooks.git_review import git_review
        from typeast.workspace import WorkspaceEngine

        engine = WorkspaceEngine(self.root, self.entry, config={})
        self.assertIs(engine._hooks['git-review'].callback, git_review)
        self.assertEqual(engine.cli_options['--diff-base'].path, 'params.hook.git-review.base')
        self.assertEqual(engine.cli_options['--diff-base'].option.parse('--diff-base', '0123456'), '0123456')
        for api in (parse, render, render_bytes, inspect_pipeline, publish):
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
            yield host.pin(selector)
            if selector == 'close':
                raise KeyError('close')

        @renderer.transform('.bad', name='bad', when='leave')
        def bad(ctx):
            raise KeyError('render')

        self.handlers.extend([source, bad])
        for selector in ('open', 'close'):
            with self.subTest(selector=selector):
                with self.assertRaises(DiagnosticError) as caught:
                    parse(self.entry, input='temp::' + selector)
                error = caught.exception
                self.assertEqual((error.stage, error.extension, error.path), ('input', 'temp', str(self.entry)))
                key = 'selector' if selector == 'open' else 'identity'
                self.assertEqual(error.input, {'provider': 'temp', key: selector})
                self.assertIsInstance(error.__cause__, KeyError)
        with self.assertRaises(DiagnosticError) as caught:
            render_bytes(self.entry, input='temp::valid', overrides={'classes': ['bad']})
        self.assertEqual((caught.exception.stage, caught.exception.extension), ('transform', 'transform::bad'))

    def test_plugin_initialization_and_parameter_checks_identify_the_callback(self):
        with patch('typeast.workspace.pipeline.load_callable', return_value=lambda root, options: 1/0):
            with self.assertRaises(DiagnosticError) as caught:
                parse(self.entry)
        error = caught.exception
        self.assertEqual((error.stage, error.extension, error.path), ('plugin', 'sample::Plugin', str(self.config)))
        self.assertEqual((error.code, error.field), ('plugin_init_error', 'plugins[0]'))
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
