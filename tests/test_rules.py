"""Selector matching, rule precedence and build-local state at the public boundary."""
from enum import Enum
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document

from typeast import CliOption, DiagnosticError, RenderEngine, render_docx, renderer, select, toolkit
from typeast.builtins import parse_markdown
from typeast.workspace import parse, inspect_extensions, inspect_pipeline, publish


def paragraph(text):
    return {'t': 'Para', 'c': [{'t': 'Str', 'c': text}]}


class RuleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / 'pyproject.toml'
        self.project.write_text('[tool.typeast]\n', encoding='utf8')
        self.entry = self.root / 'main.md'

    def source(self, body):
        self.entry.write_text(body, encoding='utf8')
        return self.entry

    def test_queries_are_document_order_snapshots_without_duplicates(self):
        tree = parse_markdown(':::: {#章 .chapter .selected lang="zh CN"}\n\n# Heading {#head}\n\n'
                              '::: {.inner role="detail"}\n\nOne [two]{.ref}.\n\n:::\n\n::::\n\nTail', self.root)
        self.assertEqual(select(tree, ':root'), [tree])
        self.assertNotIn(tree, select(tree, '*'))
        chapter, = select(tree, ':root > Div#章.chapter[lang="zh CN"].selected')
        self.assertEqual(select(tree, '[lang] Header#head')[0]['t'], 'Header')
        self.assertEqual(select(chapter, '.chapter > .inner'), select(tree, 'Div[role=detail]'))
        self.assertEqual(select(tree, 'Div[lang] > Para'), [])
        self.assertEqual(select(tree, '.chapter [role] > Para > Span.ref')[0]['t'], 'Span')
        matches = select(tree, 'Para, Header, .chapter Para, Para')
        self.assertEqual([toolkit.plain(row) for row in matches], ['Heading', 'One two.', 'Tail'])
        tree['blocks'].clear()
        self.assertEqual(len(matches), 3)

    def test_colspec_and_alignment_are_not_nodes_and_tables_are_transparent(self):
        tree = parse_markdown('| Key | Value |\n| --- | ---: |\n| P | 7 |\n\n: Score {#results}', self.root)
        kinds = {node['t'] for node in select(tree, '*')}
        self.assertTrue(kinds.isdisjoint({'AlignRight', 'ColWidthDefault'}))
        with self.assertRaises(DiagnosticError) as error:
            select(tree, 'AlignRight, ColWidthDefault')
        self.assertEqual(error.exception.code, 'invalid_selector')
        self.assertIn('7', [toolkit.plain(v) for v in select(tree, 'Table#results > Plain > Str')])

    def test_unsupported_selectors_are_rejected_instead_of_partially_matching(self):
        for selector in ('', '  ', '.a,', ',.a', '> #a', '.chapter >', '#', 'Div..x', '[name=]',
                         'table', 'page-layout', 'Div > Prara', '.a + .b', '.a :not(.b)', '[x*=v]', 'Div[x="missing]', '>*'):
            with self.subTest(selector=selector):
                with self.assertRaises(DiagnosticError) as error:
                    renderer.transform(selector)
                self.assertEqual((error.exception.code, error.exception.field), ('invalid_selector', 'selector'))

    def test_specificity_is_per_matching_branch_and_callbacks_are_deduplicated(self):
        actions = []

        @renderer.transform('Div, #elsewhere', key='color')
        def base(ctx):
            actions.append('base')

        @renderer.transform('.chapter, Div.chapter, Div > Div', key='color')
        def chapter(ctx):
            actions.append('chapter')

        @renderer.transform('#focus', key='color')
        def focus(ctx):
            actions.append('focus')

        @renderer.transform('.chapter, Div.chapter')
        def extra(ctx):
            actions.append('extra')

        engine = RenderEngine(base, chapter, focus, extra, extra)
        engine.render(self.source('::: {.chapter}\nA\n:::\n\n::: {#focus .chapter}\nB\n:::\n\n::: other\nC\n:::'))
        self.assertEqual(actions, ['chapter', 'extra', 'focus', 'extra', 'base'])
        self.assertEqual([r['name'] for r in engine.trace.rules[:-1]], actions)

    def test_keys_are_local_to_one_stage_and_timing(self):
        events = []

        @renderer.transform('.note', key='a')
        def enter(ctx):
            events.append('enter')

        @renderer.transform('.note', key='a', when='leave')
        def leave(ctx):
            events.append('leave')

        @renderer.write('.note', key='a')
        def native(ctx):
            events.append('write')

        @renderer.layout('.note', key='a')
        def page(ctx):
            events.append('layout')

        render_docx(self.source('::: note\nText\n:::'), engine=RenderEngine(page, leave, native, enter))
        self.assertEqual(events, ['enter', 'leave', 'write', 'layout'])

    def test_equal_priority_conflict_fails_before_any_transform(self):
        @renderer.transform('.item', key='style')
        def first(ctx):
            self.fail()

        @renderer.transform('[tone]', key='style')
        def other(ctx):
            self.fail()

        with self.assertRaises(DiagnosticError) as error:
            RenderEngine(first, other).render(self.source('::: {.item tone="A"}\nBody\n:::'))
        self.assertEqual((error.exception.code, error.exception.stage), ('rule_conflict', 'transform'))
        self.assertIn('first', error.exception.message)
        self.assertIn('other', error.exception.message)

    def test_state_and_metadata_are_local_to_each_occurrence_and_build(self):
        observations = []

        @renderer.transform('.chapter')
        def start(ctx):
            ctx.state['n'] = ctx.state.get('n', 0) + 1
            ctx.local['chapter'] = ctx.state['n']
            ctx.local['labels'] = []

        @renderer.transform('.chapter > Para')
        def contents(ctx):
            chapter = ctx.closest('.chapter')
            self.assertIs(ctx.closest('Para').node, ctx.node)
            self.assertIsNone(ctx.closest('.absent'))
            self.assertEqual(chapter.select(':root > .chapter Para'), [ctx.node])
            self.assertTrue(ctx.matches('Div.chapter > Para'))
            chapter.state['labels'].append(toolkit.plain(ctx.node))
            ctx.local['label'] = ctx.meta.param('prefix')

        @renderer.transform('.chapter', when='leave')
        def leave(ctx):
            self.assertEqual(ctx.local['labels'], ['Body'])
            ctx.section.mark(page_break='all')
            ctx.section.export('n', ctx.local['chapter'])
            ctx.defer(lambda: observations.append(('defer', ctx.local['chapter'])))

        @renderer.write('.chapter Para')
        def stamp(ctx):
            n = ctx.closest('.chapter').state['chapter']
            observations.append(('write', n))
            ctx.native.add_run(f" {ctx.local['label']}{n}")

        @renderer.layout('.chapter')
        def page(ctx):
            observations.append(('layout', ctx.exports['n']))
            self.assertEqual(ctx.local['chapter'], ctx.exports['n'])

        (self.root / 'part.md').write_text('---\nclasses: [chapter]\nparams: {transform: {contents: {prefix: Ch}}}\n'
                                           '---\nBody', encoding='utf8')
        self.source('[A](part.md){.compose}\n\n[B](part.md){.compose}')
        engine = RenderEngine(start, contents, leave, stamp, page)
        for _ in range(2):
            observations.clear()
            doc = Document(BytesIO(render_docx(self.entry, engine=engine)))
            self.assertEqual(observations, [(step, n) for step in ('defer', 'write', 'layout') for n in (1, 2)])
            self.assertEqual([p.text for p in doc.paragraphs if p.text], ['Body Ch1', 'Body Ch2'])

    def test_nearest_parameter_wins_in_transform_and_write_without_affecting_siblings(self):
        seen = []

        def observe(stage, ctx):
            seen.append((stage, ctx.meta.param('label'), ctx.meta.param('size')))

        @renderer.transform('Div.note', name='label')
        def before(ctx):
            observe('transform', ctx)

        @renderer.write('Div.note > Para', name='label')
        def after(ctx):
            observe('write', ctx)

        self.source("""---
params:
  transform: {label: {label: entry, size: 9}}
  write: {label: {label: entry, size: 9}}
---

:::: group

~~~{.yaml .typeast-params}
params:
  transform: {label: {label: outer, size: 12}}
  write: {label: {label: outer, size: 12}}
~~~

::: {.note label="inner"}
Inner
:::

::: {.note label="shorthand"}

~~~{.yaml .typeast-params}
params:
  transform: {label: {label: private}}
  write: {label: {label: private}}
~~~

Private
:::

[Other](other.md){.compose}

::: note
Outer
:::

::::

::: note
Entry
:::
""")
        (self.root / 'other.md').write_text('---\nclasses: [note]\nlabel: child\n---\nOther', encoding='utf8')
        render_docx(self.entry, engine=RenderEngine(before, after))
        expected = [('inner', 12), ('private', 12), ('child', 12), ('outer', 12), ('entry', 9)]
        self.assertEqual(seen, [(stage, label, size) for stage in ('transform', 'write') for label, size in expected])

    def test_new_nodes_are_only_inputs_to_subsequent_phases(self):
        events = []

        @renderer.transform('.replace')
        def generate(ctx):
            events.append('replace')
            return [dict(t='Div', c=[['', ['result'], []], [paragraph('New')]])]

        @renderer.transform('.replace Para, .result')
        def stale(ctx):
            self.fail('removed children and newly generated nodes are not revisited')

        @renderer.write('.result > Para')
        def decorate(ctx):
            events.append('write')
            ctx.native.add_run(' text')

        @renderer.layout('.result')
        def plan(ctx):
            events.append('layout')

        engine = RenderEngine(generate, stale, decorate, plan)
        self.source('::: replace\nOld\n:::')
        self.assertEqual(toolkit.plain(engine.render(self.entry)['blocks']), 'New')
        self.assertEqual(events, ['replace'])
        events.clear()
        doc = Document(BytesIO(render_docx(self.entry, engine=engine)))
        self.assertEqual(doc.paragraphs[0].text, 'New text')
        self.assertEqual(events, ['replace', 'write', 'layout'])

    def test_pyproject_load_order_specificity_and_builtin_override(self):
        for name, selector in [('base', '.note'), ('other', '.note'), ('final', 'Div')]:
            plugin = self.root / 'src' / name
            plugin.mkdir(parents=True)
            (plugin / '__init__.py').write_text(f"""
from typeast import renderer

@renderer.write({selector!r}, key="pagination.keep-together")
def {name}(ctx):
    ctx.elements[0].add_run(" {name}")

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register({name})
""", encoding='utf8')

        self.source('::: {#target .note .keep-together}\nBody\n:::\n\n::: keep-together\nTail\n:::')
        for order in [('base', 'other', 'final'), ('other', 'base', 'final')]:
            self.project.write_text(''.join('[[tool.typeast.plugins]]\npath = "src"\n'
                                            f'factory = "{name}::Plugin"\n' for name in order), encoding='utf8')
            parse(self.entry)
            plan = inspect_pipeline(self.entry, explain='#target')
            item, = plan['explain']
            self.assertEqual(item['id'], 'target')
            self.assertEqual(len(item['candidates']), 4)
            self.assertEqual({row['reason'] for row in item['candidates']},
                             {'highest_priority', 'builtin', 'lower_specificity', 'earlier_plugin'})
            winner, = [r for r in item['candidates'] if r['selected']]
            self.assertEqual(winner['plugin'], order[1] + '::Plugin')
            self.assertEqual(winner['specificity'], [0, 1, 0])
            output = self.root / f'{order[1]}.docx'
            self.assertFalse(output.exists())
            doc = Document(publish(self.entry, output=output))
            self.assertEqual([p.text for p in doc.paragraphs], ['Body ' + order[1], 'Tail final'])
            self.assertIsNone(doc.paragraphs[0].paragraph_format.keep_together)
            self.assertIsNone(doc.paragraphs[1].paragraph_format.keep_together)

    def test_bookmarks_and_styles_survive_and_private_markers_are_removed(self):
        events = []

        @renderer.write('Header')
        def header(ctx):
            events.append(('heading', ctx.native.text))
            ctx.native.runs[0].bold = True

        @renderer.write('Table#results, Table')
        def table(ctx):
            events.append(('table', ctx.native.cell(0, 0).text))
            ctx.native.cell(0, 0).text = 'Label'

        @renderer.write('.group')
        def group(ctx):
            events.append(('range', len(ctx.elements)))
            self.assertEqual(ctx.elements[-1].cell(0, 0).text, 'Label')
            with self.assertRaises(DiagnosticError):
                _ = ctx.native

        data = render_docx(self.source('::: {#part .group}\n\n# Start {#heading}\n\nWords.\n\n'
                                       '| Name | Count |\n| --- | --- |\n| A | 2 |\n\n: Results {#results}\n\n:::'),
                           engine=RenderEngine(group, table, header))
        doc = Document(BytesIO(data))
        self.assertEqual(doc.tables[0].cell(0, 0).text, 'Label')
        self.assertTrue(doc.paragraphs[0].runs[0].bold)
        self.assertEqual(events[:2], [('heading', 'Start'), ('table', 'Name')])
        self.assertEqual(events[2], ('range', len(doc.paragraphs) + len(doc.tables)))
        with ZipFile(BytesIO(data)) as package:
            xml = package.read('word/document.xml')
            self.assertIn(b'w:name="heading"', xml)
            self.assertIn(b'w:name="part"', xml)
            self.assertNotRegex(xml, rb'w:name="ta[0-9a-f]{20}\d+"')

    def test_write_maps_whole_figure_and_preserves_image_and_caption(self):
        from PIL import Image
        Image.new('RGB', (8, 8), 'red').save(self.root / 'plot.png')
        self.source('![Overview](plot.png){#chart}\n\nOther text.')
        seen = []

        @renderer.write('Figure#chart')
        def caption(ctx):
            image, title = ctx.elements
            seen.append((image.text, title.text))
            title.add_run(' (draft)')

        doc = Document(BytesIO(render_docx(self.entry, engine=RenderEngine(caption))))
        self.assertEqual(seen, [('', 'Overview')])
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertEqual([p.text for p in doc.paragraphs], ['', 'Overview (draft)', 'Other text.'])

        @renderer.write('Figure Plain')
        def partial(ctx):
            self.fail('figure children are not separate DOCX ranges')

        with self.assertRaises(DiagnosticError) as error:
            RenderEngine(partial).render(self.entry)
        self.assertEqual(error.exception.code, 'unsupported_write_target')
        self.assertIn('Figure', error.exception.hint)

    def test_range_tracking_preserves_lists_and_quote_formatting(self):
        self.source('- Outer\n    - Nested\n\n> One\n\n> Two\n\n1. First\n2. Second\n')
        expected = Document(BytesIO(render_docx(self.entry)))
        seen = []

        @renderer.write('BulletList, OrderedList, BlockQuote, Plain')
        def watch(ctx):
            if ctx.node['t'] == 'Plain':
                self.assertIs(ctx.native, ctx.elements[0])
            else:
                seen.append(tuple(element.text for element in ctx.elements))

        doc = Document(BytesIO(render_docx(self.entry, engine=RenderEngine(watch))))
        self.assertEqual(seen, [('Nested',), ('Outer', 'Nested'), ('One',), ('Two',), ('First', 'Second')])

        def formatting(document):
            return [(p.text, p.style.name, p._p.xpath('./w:pPr/w:numPr/w:numId/@w:val'))
                    for p in document.paragraphs]

        self.assertEqual(formatting(doc), formatting(expected))

    def test_write_failure_has_stage_name_and_composed_path(self):
        @renderer.write('Para')
        def broken(ctx):
            raise LookupError('field missing')

        part = self.root / 'part.md'
        part.write_text('Body', encoding='utf8')
        engine = RenderEngine(broken)
        with self.assertRaises(DiagnosticError) as caught:
            render_docx(self.source('[A](part.md){.compose}'), engine=engine)
        error = caught.exception
        self.assertEqual((error.code, error.stage, error.extension, error.path),
                         ('extension_failed', 'write', 'write::broken', str(part)))
        self.assertIsInstance(error.__cause__, LookupError)
        self.assertEqual(engine.trace.rules[-1]['status'], 'failed')

    def test_write_must_edit_native_objects_in_place(self):
        @renderer.write('Para')
        def invalid(ctx):
            return ctx.native

        with self.assertRaises(DiagnosticError) as error:
            render_docx(self.source('Body'), engine=RenderEngine(invalid))
        self.assertEqual((error.exception.code, error.exception.stage), ('invalid_write_result', 'write'))

    def test_unmappable_targets_are_diagnosed_before_conversion(self):
        for selector, text in [('Str', 'Body'), ('Note Para', 'Text[^a]\n\n[^a]: note')]:
            @renderer.write(selector)
            def unsafe(ctx):
                self.fail()
            with self.subTest(selector=selector), self.assertRaises(DiagnosticError) as error:
                RenderEngine(unsafe).render(self.source(text))
            self.assertEqual(error.exception.code, 'unsupported_write_target')
            self.assertEqual(error.exception.extension, 'write::unsafe')

    def test_catalog_identifiers_are_cli_safe_and_builtin_details_are_addressable(self):
        entry = next(row for row in inspect_extensions('renderer', builtins=True)['renderer']
                     if row['name'] == 'keep-together')
        self.assertEqual(entry['identifier'], 'write::keep-together')
        self.assertEqual(inspect_extensions('renderer', builtins=True, name=entry['identifier'])['detail']['name'],
                         entry['name'])

    def test_string_enum_has_one_name_for_registration_cli_and_json(self):
        class Kind(str, Enum):
            NOTE = 'note'

        @renderer.transform('Para', name=Kind.NOTE, cli={'--stamp': CliOption('value')})
        def first(ctx):
            pass

        @renderer.transform('Div', name='note')
        def second(ctx):
            pass

        engine = RenderEngine(first)
        entry, = [r.describe() for r in engine.rules if r.callback is first]
        self.assertEqual(entry['identifier'], 'transform::note')
        self.assertIs(type(entry['name']), str)
        self.assertEqual(engine.cli_options['--stamp'].path, 'params.transform.note.value')
        with self.assertRaises(DiagnosticError) as duplicate:
            engine.register(second)
        self.assertEqual(duplicate.exception.code, 'duplicate_rule')
        self.assertIn(entry['identifier'], duplicate.exception.message)

    def test_same_stage_name_cannot_share_a_parameter_address_across_plugins(self):
        @renderer.transform('Div.first', name='note', cli={'--level': CliOption('value', type=int)})
        def first(ctx):
            pass

        @renderer.transform('Div.second', name='note', when='leave', key='another',
                            cli={'--color': CliOption('value')})
        def second(ctx):
            pass

        @renderer.write('Para', name='note', cli={'--stamp': CliOption('value')})
        def stamp(ctx):
            pass

        engine = RenderEngine()
        with engine.plugin('alpha::Plugin', 1):
            engine.register(first)
        before = engine.rules
        with engine.plugin('beta::Plugin', 2):
            engine.register(first)
            with self.assertRaises(DiagnosticError) as caught:
                engine.register(stamp, second)
            err = caught.exception
            self.assertEqual((err.code, err.field), ('duplicate_rule', 'params.transform.note'))
            for owner in ('alpha::Plugin', 'beta::Plugin'):
                self.assertIn(owner, err.message)
            self.assertEqual(engine.rules, before)
            self.assertFalse({'--color', '--stamp'} & engine.cli_options.keys())
            engine.register(stamp)
        self.assertEqual(engine.cli_options['--level'].path, 'params.transform.note.value')
        self.assertEqual(engine.cli_options['--stamp'].path, 'params.write.note.value')

    def test_workspace_rejects_duplicate_rules_before_loading_the_source(self):
        source = self.root / 'src'
        source.mkdir()
        for package in ('alpha', 'beta'):
            (source / (package + '.py')).write_text(f"""
from typeast import renderer

@renderer.layout("Div.{package}", name="note")
def page(ctx):
    pass

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(page)
""", encoding='utf8')
        self.project.write_text(''.join(f'[[tool.typeast.plugins]]\npath = "src"\nfactory = "{p}::Plugin"\n'
                                        for p in ('alpha', 'beta')), encoding='utf8')
        with self.assertRaises(DiagnosticError) as caught:
            inspect_extensions('renderer', config=self.project)
        error = caught.exception
        self.assertEqual((error.code, error.field), ('duplicate_rule', 'params.layout.note'))
        self.assertEqual((error.stage, error.extension, error.path), ('plugin', 'beta::Plugin', str(self.project)))
        self.assertIn('alpha::Plugin', error.message)

    def test_stages_can_share_names_with_qualified_inspection(self):
        package = self.root / 'src' / 'example'
        package.mkdir(parents=True)
        (package / '__init__.py').write_text("""
from typeast import CliOption, renderer

@renderer.write("Para", name="note", cli={"--stamp": CliOption("color")})
def stamp(ctx):
    pass

@renderer.transform("Para", name="note", cli={"--level": CliOption("level", type=int)})
def change(ctx):
    pass

class Plugin:
    def __init__(self, root, options):
        pass

    def install(self, engine):
        engine.register(change, stamp)
""", encoding='utf8')
        self.project.write_text('[[tool.typeast.plugins]]\npath = "src"\nfactory = "example::Plugin"\n', encoding='utf8')
        with self.assertRaises(DiagnosticError) as error:
            inspect_extensions('renderer', name='note', config=self.project)
        self.assertEqual(error.exception.code, 'ambiguous_rule')
        entries = inspect_extensions('renderer', config=self.project)['renderer']
        notes = [r for r in entries if r['name'] == 'note']
        self.assertEqual(len(notes), 2)
        for rule in notes:
            found = inspect_extensions('renderer', name=rule['identifier'], config=self.project)['detail']
            self.assertEqual(rule['stage'], found['stage'])
            self.assertEqual(found['identifier'], f"{rule['stage']}::note")
            self.assertEqual(found['plugin'], 'example::Plugin')
            flag, field = ('--stamp', 'color') if rule['stage'] == 'write' else ('--level', 'level')
            self.assertEqual(list(found['cli']), [flag])
            self.assertEqual(found['cli'][flag]['path'], f"params.{rule['stage']}.note.{field}")
