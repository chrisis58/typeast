"""Loading template metadata must work with an arbitrary body language and no Pandoc."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from typeast import DiagnosticError, ParameterLoader, RenderPipeline, Template, parser, read_source


def empty_document():
    return {'pandoc-api-version': [1, 23], 'meta': {}, 'blocks': []}


class FrontMatterTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / 'entry.md'
        self.calls = []

        @parser('plain')
        def plain(ctx):
            self.calls.append((ctx.template.body, dict(ctx.meta)))
            return empty_document()

        self.engine = RenderPipeline(plain)
        # Never start Pandoc to decide whether an opening delimiter is metadata.
        guard = patch('subprocess.run', side_effect=AssertionError('unexpected external reader'))
        self.process = guard.start()
        self.addCleanup(guard.stop)

    def source(self, text):
        self.path.write_bytes(text.encode('utf-8'))
        return self.path

    def test_separators_and_non_mapping_text_reach_custom_parser_unchanged(self):
        for text in [
            '---\n\nOrdinary prose.\n\n---\n\nText.\n',
            '---\nText between separators\n---\nBody',
            '---\n\n# Heading\n\n---\n',
            '  ---\ntitle: indented\n  ---\nBody',
            '---\n\n---\nBody',
            '---\nhttps://example.org/a:b at 12:30\n---\nBody',
            '---\n[Link](https://example.org)\n---\nBody',
            '---\n- First\n- Second\n---\nBody',
            '---\n::: note\nText\n:::\n---\nBody',
            '---\nmissing: closing delimiter\n',
            'Text\n\n---\ntitle: later\n---\n',
            '---\n\nA paragraph.\n\nNext: still body\n\n---\n',
        ]:
            with self.subTest(text=text):
                self.source(text)
                loaded = ParameterLoader().load(self.path)
                self.assertEqual((loaded.body, loaded.declared), (text, {}))
                self.assertEqual(read_source(self.path, empty_document()).parameters, ((self.path, {}),))
                self.engine.parse(self.path)
                self.assertEqual(self.calls[-1], (text, {}))
        self.process.assert_not_called()

    def test_empty_headers_flow_mappings_and_typed_yaml_need_no_reader(self):
        for text, fields, body in [
            ('---\n---\nText', {}, 'Text'),
            ('---\n...\nBody', {}, 'Body'),
            ('---\n{}\n---\n\nBody', {}, '\nBody'),
            ('---\n? title\n: Explicit\n---\nBody', {'title': 'Explicit'}, 'Body'),
            ('---\n{"title":"Example"}\n---', {'title': 'Example'}, ''),
            ('\ufeff\r\n--- \r\n# Comment\r\nflag: false\r\n...\t\r\n% Text\r\n', {'flag': False}, '% Text\n'),
            ('---\n\n# Comment\n"long name": |\n  One\n  Two\n---\nBody', {'long name': 'One\nTwo\n'}, 'Body'),
        ]:
            with self.subTest(text=text):
                self.source(text)
                template = Template.load(self.path)
                self.assertEqual((template.params, template.body), (fields, body))
                loaded = ParameterLoader().load(template)
                self.assertEqual((loaded.declared, loaded.params, loaded.body), (fields, fields, body))
                self.assertEqual(read_source(self.path, empty_document()).parameters, ((self.path, fields),))
                self.engine.parse(self.path)
                self.assertEqual(self.calls[-1], (body, fields))
        self.process.assert_not_called()

    def test_mapping_errors_still_stop_loading_before_parser_dispatch(self):
        for raw in ('title: [broken', 'title: one\ntitle: two', '1: value', 'title: *unknown',
                    'title: !unsupported hello', 'include: missing.yml', '- title: nested'):
            with self.subTest(raw=raw):
                self.source(f'---\n{raw}\n---\nBody')
                errors = []
                for load in (ParameterLoader().load, self.engine.parse, lambda path: read_source(path, empty_document())):
                    with self.assertRaises(DiagnosticError) as caught:
                        load(self.path)
                    errors.append(caught.exception.as_dict())
                self.assertEqual(errors[1:], [errors[0]] * 2)
                self.assertEqual((errors[0]['code'], errors[0]['path']), ('invalid_template', str(self.path)))
        self.assertEqual(self.calls, [])
        self.process.assert_not_called()

    def test_custom_parser_controls_raw_html_and_image_attributes(self):
        self.source('---\nparser: raw\n---\n<table>unfinished')
        blocks = [
            {'t': 'RawBlock', 'c': ['html', '<table>unfinished']},
            {'t': 'Para', 'c': [
                {'t': 'Image', 'c': [['', [], [['data-docx-width', '4cm']]], [], ['image.png', '']]},
            ]},
        ]

        @parser('raw')
        def raw(ctx):
            self.assertEqual(ctx.template.body, '<table>unfinished')
            return {**empty_document(), 'blocks': deepcopy(blocks)}

        tree = RenderPipeline(raw).parse(self.path)
        self.assertEqual(tree['blocks'], blocks)
        self.assertEqual(read_source(self.path, tree).parameters, ((self.path, {}),))
        self.process.assert_not_called()

    def test_includes_profiles_and_overrides_apply_before_a_custom_parser(self):
        self.path.with_name('defaults.yml').write_text(
            'active: true\nprofiles: {proof: {value: 2}}\n', encoding='utf8')
        self.source('---\ninclude: defaults.yml\nparser: plain\nbuild: {profile: proof}\n---\n<raw input>')
        options = {'overrides': {'active': False}}
        self.engine.parse(self.path, **options)
        self.assertEqual(self.calls, [('<raw input>', {'value': 2, 'active': False})])
        self.assertEqual(read_source(self.path, empty_document(), **options).parameters,
                         ((self.path, {'value': 2, 'active': False, 'build': {}}),))
        self.process.assert_not_called()
