"""One public parameter API for standalone checks, custom pipelines and workspaces."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import typeast
from typeast import (DiagnosticError, LoadedSource, ParameterLoader, RenderEngine, RenderPipeline,
                     Template, parser, read_source, transform)
from typeast.workspace import WorkspaceEngine


def document():
    return {'pandoc-api-version': [1, 23], 'meta': {}, 'blocks': []}


class ParameterLoaderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_public_contract_has_one_static_query_api(self):
        for name in ('LoadedSource', 'ParameterLoader', 'read_source'):
            self.assertIn(name, typeast.__all__)
            self.assertIs(getattr(typeast, name), getattr(typeast.engine, name))
        for module in (typeast, typeast.engine):
            self.assertFalse(hasattr(module, 'read_source_parameters'))

    def test_declared_is_only_the_header_and_params_are_fully_resolved(self):
        self.write('settings/theme.yml', 'theme: {ink: black, size: 12}\n')
        defaults = self.write('settings/defaults.yml', """include: theme.yml
parser: ignored
build: {profile: proof}
profiles: {proof: {theme: {size: 14}}}
""")
        self.write('parts/notes.yml', 'theme: {ink: blue}\nprivate: hidden\n')
        path = self.write('parts/main.txt', """---
include: notes.yml::theme
parser: original
labels: [one, two]
theme: {ink: red}
profiles: {proof: {parser: literal, enabled: false}}
---
Body
""")
        overrides = {'theme': {'size': 0}, 'extra': None}
        loader = ParameterLoader(defaults=str(defaults))
        with (patch('subprocess.run', side_effect=AssertionError('external reader')),
              patch.object(RenderPipeline, '__init__', side_effect=AssertionError('pipeline'))):
            loaded = loader.load(str(path), overrides=overrides)
            prior = Template.load(path)
            self.assertEqual(loader.load(prior, overrides=overrides), loaded)
        self.assertIsInstance(loaded, LoadedSource)
        self.assertEqual((loaded.path, loaded.body, loaded.profile, loaded.parser),
                         (path, 'Body\n', 'proof', 'literal'))
        self.assertEqual(loaded.declared, {
            'include': 'notes.yml::theme', 'parser': 'original', 'labels': ['one', 'two'],
            'theme': {'ink': 'red'}, 'profiles': {'proof': {'parser': 'literal', 'enabled': False}},
        })
        self.assertEqual(loaded.params, {
            'build': {}, 'theme': {'ink': 'red', 'size': 0}, 'enabled': False,
            'labels': ['one', 'two'], 'extra': None,
        })
        loaded.params['labels'].clear()
        self.assertEqual(loaded.declared['labels'], ['one', 'two'])
        loaded.declared['theme'].clear()
        self.assertEqual(loaded.params['theme']['ink'], 'red')
        self.assertEqual(overrides, {'theme': {'size': 0}, 'extra': None})

    def test_preloaded_source_needs_no_file_or_second_profile_selection(self):
        include = self.write('shared.yml', 'profiles: {proof: {title: Report}}\n')
        path = self.write('main.md', """---
include: shared.yml
typeast: {context: {source: sub/main.md}}
---
::: box
~~~typeast-params
profiles: {proof: {level: 0}}
~~~

[File](data.csv)
:::
""")
        choose = Mock(return_value='proof')
        loader = ParameterLoader(profile=choose)
        template = Template.load(path)
        include.unlink()
        path.unlink()
        source = loader.load(template)
        before = deepcopy(source)
        with patch.object(ParameterLoader, 'load', side_effect=AssertionError('reloaded parameters')):
            view = read_source(source)
            with (patch('typeast.engine.parse_markdown', side_effect=AssertionError('read body')),
                  patch.object(Path, 'read_text', side_effect=AssertionError('read file'))):
                other = read_source(source, view.tree)
        choose.assert_called_once_with(frozenset({'proof'}))
        self.assertIs(other.tree, view.tree)
        self.assertEqual(other.parameters, view.parameters)
        link, = other.select('Link')
        self.assertEqual((link.path, link.meta['level']), (self.root / 'sub/main.md', 0))
        self.assertEqual(view.parameters[0][1], {'title': 'Report'})
        self.assertEqual(source, before)
        self.assertEqual(source.declared['include'], 'shared.yml')
        self.assertEqual(source.params['typeast']['context']['source'], 'sub/main.md')

    def test_loaded_source_cannot_silently_discard_new_configuration(self):
        source = ParameterLoader().load(self.write('entry.md', 'Text'))
        for kwargs in ({'engine': RenderPipeline()}, {'profile': 'proof'}, {'overrides': {'a': 1}}):
            with self.subTest(keys=list(kwargs)), self.assertRaises(DiagnosticError) as caught:
                read_source(source, document(), **kwargs)
            self.assertEqual((caught.exception.code, caught.exception.path, caught.exception.field),
                             ('invalid_source', str(source.path), 'source'))

    def test_batch_reader_can_limit_defaults_to_one_entry_or_treat_each_file_as_an_entry(self):
        main = self.write('book/main.md', 'Body')
        other = self.write('book/other.md', 'Text')
        defaults = self.write('shared.yml', 'label: Common\nparser: unknown\n')
        all_entries = ParameterLoader(defaults=defaults)
        one_entry = ParameterLoader(defaults=defaults, entry=str(main))
        workspace = WorkspaceEngine(self.root, main, {'defaults': 'shared.yml'})
        for path in (other, main):
            self.assertEqual(all_entries.load(path).params, {'label': 'Common'})
            loaded = one_entry.load(path)
            self.assertIsNone(loaded.parser)
            self.assertEqual(loaded.declared, {})
            self.assertEqual(loaded.params, {'label': 'Common'} if path == main else {})
            self.assertEqual(workspace.parameter_loader.load(path), loaded)
            self.assertEqual(read_source(path, document(), engine=workspace).parameters, ((path, loaded.params),))
        self.assertEqual(all_entries.load_child(main).params, {})

    def test_shared_loader_does_not_share_runtime_profile_or_mutable_inputs(self):
        path = self.write('entry.txt', 'Unparsed')
        settings = {'profiles': {'a': {'title': 'A'}, 'b': {'title': 'B'}}, 'labels': [1]}
        loader = ParameterLoader(defaults=settings, profile='a')
        calls = []

        @parser('literal')
        def literal(ctx):
            calls.append((ctx.profile, ctx.meta['title']))
            ctx.template.params['labels'].clear()
            return document()

        first = RenderPipeline(literal, parameter_loader=loader)
        second = RenderPipeline(literal, parameter_loader=loader)
        self.assertIs(first.parameter_loader, loader)
        first.build_profile = 'b'
        first.parse(path)
        second.parse(path)
        second.parse(path, profile='b')
        self.assertEqual(calls, [('b', 'B'), ('a', 'A'), ('b', 'B')])
        self.assertEqual((loader.profile, second.build_profile, second.effective_profile), ('a', 'a', 'b'))
        self.assertEqual(read_source(path, document(), engine=second).parameters[0][1]['title'], 'A')
        self.assertEqual(settings['labels'], [1])

    def test_child_profile_and_queue_match_an_actual_composition(self):
        root = self.write('root.md', '[Child](child.md){.compose}')
        child = self.write('child.md', """---
classes: [part]
build: {profile: other, post-parse: [unavailable]}
name: Base
profiles:
  proof: {name: Proof, build: {post-parse: [also-unavailable]}}
  other: {name: Other}
---
Text
""")
        defaults = {'build': {'profile': 'proof'}, 'profiles': {'proof': {}}, 'root-only': True}
        loader = ParameterLoader(defaults=defaults)
        entry = loader.load(root)
        part = loader.load_child(child, profile=entry.profile)
        self.assertEqual(part.declared['build']['profile'], 'other')
        self.assertEqual(part.params, {'classes': ['part'], 'name': 'Proof'})
        self.assertEqual(loader.load_child(child).params['name'], 'Base')
        self.assertEqual(loader.load(child).params['name'], 'Other')
        visits = []

        @transform('Div.part')
        def capture(ctx):
            visits.append((ctx.path, ctx.meta['name']))

        engine = RenderEngine(capture, parameter_loader=loader)
        self.assertIs(engine.parameter_loader, loader)
        engine.render(root)
        self.assertEqual(visits, [(child, 'Proof')])
        self.assertEqual(engine.effective_profile, part.profile)
        self.assertEqual(read_source(part).parameters, ((child, part.params),))

    def test_generated_template_keeps_parser_identifier_and_does_not_alias_either_mapping(self):
        params = {'labels': ['local'], 'build': {'pre-parse': ['unused']}}
        template = Template(self.root / 'virtual.txt', params, 'Body', parser='literal', identifier='part')
        loaded = ParameterLoader().load_child(template)
        self.assertEqual((loaded.path, loaded.identifier, loaded.parser), (template.path, 'part', 'literal'))
        self.assertEqual(loaded.declared, {**params, 'parser': 'literal'})
        self.assertEqual(loaded.params, {'labels': ['local']})
        loaded.params['labels'].clear()
        self.assertEqual(template.params['labels'], ['local'])
        self.assertEqual(loaded.declared['labels'], ['local'])

    def test_generated_and_file_sources_use_the_same_include_and_parser_precedence(self):
        self.write('base.yml', 'parser: fallback\ntitle: Included\n')
        path = self.write('part.md', '---\ninclude: base.yml\nparser: chosen\n---\nBody')
        template = Template(path, {'include': 'base.yml'}, 'Body', parser='chosen')
        loader = ParameterLoader()
        self.assertEqual(loader.load(template), loader.load(path))
        self.assertEqual(loader.load_child(template), loader.load_child(path))
        self.assertEqual(loader.load(template).parser, 'chosen')
        choose = Mock(return_value='other')
        with self.assertRaises(DiagnosticError) as caught:
            loader.load_child(template, profile=choose)
        self.assertEqual(caught.exception.code, 'invalid_profile')
        choose.assert_not_called()

    def test_loader_view_and_pipeline_report_the_same_entry_errors(self):
        for header, options in [('params: {unknown: {}}', {}), ('provide: {bad.key: 0}', {}),
                                ('title: Original', {'profile': 'missing'}), ('parser: false', {}),
                                ('title: Original', {'overrides': {'parser': ''}})]:
            source = self.write('entry.md', '---\n' + header + '\n---\nBody')
            engine = RenderEngine()
            diagnostics = []
            for read in (engine.parameter_loader.load, read_source, engine.parse):
                with self.subTest(header=header, read=read), self.assertRaises(DiagnosticError) as caught:
                    read(source, **options)
                diagnostics.append(caught.exception.as_dict())
            self.assertEqual(diagnostics[1:], diagnostics[:1] * 2)


if __name__ == '__main__':
    unittest.main()
