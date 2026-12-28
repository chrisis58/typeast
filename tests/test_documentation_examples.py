"""Exercise the bilingual site examples against the installed distribution."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from docx.enum.section import WD_SECTION

from typeast.workspace import inspect_pipeline, publish


DOCS = Path(__file__).resolve().parents[1] / 'docs'


def snippets(page, language):
    return re.findall(rf'^```{language}\n(.+?)^```$', page, re.M | re.S)


def run_demo(root, script):
    subprocess.run([sys.executable, '-I', str(script)], cwd=root, check=True)


@unittest.skipUnless((DOCS / 'extending').is_dir(), 'Site source is outside the source distribution')
class DocumentationTests(unittest.TestCase):
    def test_reading_card(self):
        for lang, title, label, name in [('', 'Book club', 'This week', 'Dune'), ('zh-CN', '读书会', '本周共读', '沙丘')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/architecture.md').read_text(encoding='utf8')
                demo = root / 'demo.py'
                demo.write_text(snippets(page, 'python')[0], encoding='utf8')
                run_demo(root, demo)
                doc = Document(root / 'card.docx')
                self.assertEqual(doc.sections[0].header.paragraphs[0].text, title)
                self.assertEqual([p.text for p in doc.paragraphs], [label, name])
                self.assertTrue(all(p.runs[0].bold for p in doc.paragraphs))
                self.assertEqual(str(doc.paragraphs[0].runs[0].font.color.rgb), '174B67')

    def test_reuse_a_chapter_inline_and_in_its_own_section(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                (root / 'pyproject.toml').write_text('[tool.typeast]\nsource-root = "manuscript"\n')
                source = root / 'manuscript/main.md'
                source.parent.mkdir()
                chapter = source.with_name('chapter.md')
                chapter.write_text('---\nclasses: [chapter]\n---\nContent', encoding='utf8')
                page = (DOCS / lang / 'extending/rules.md').read_text(encoding='utf8')
                example, = snippets(page.split('{#migration}')[1], 'markdown')
                source.write_text(example, encoding='utf8')
                self.assertEqual(len(Document(publish(chapter)).sections), 1)
                plan = inspect_pipeline(source, final=True, explain='Div.chapter')
                self.assertEqual(len(plan['explain']), 2)
                self.assertEqual([s['transform'] for s in plan['sections']], ['section'])
                doc = Document(publish(source))
                self.assertEqual([s.start_type for s in doc.sections[1:]], [WD_SECTION.NEW_PAGE])
                self.assertEqual([p.text for p in doc.paragraphs].count('Content'), 2)

    def test_note_state_and_final_selection(self):
        for lang in ('', 'zh-CN'):
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/rules.md').read_text(encoding='utf8')
                source = root / 'main.md'
                source.write_text(snippets(page, 'markdown')[0], encoding='utf8')
                package = root / 'src/note_state'
                package.mkdir(parents=True)
                rules = snippets(page.split('{#node-lifetime}')[1], 'python')[0]
                factory = ('\nclass Plugin:\n'
                           '    def __init__(self, root, options): pass\n'
                           '    def install(self, engine): engine.register(count_paragraphs, report_count)\n')
                (package / '__init__.py').write_text(rules + factory, encoding='utf8')
                (root / 'pyproject.toml').write_text(
                    '[tool.typeast]\nplugins = [{factory = "note_state::Plugin", path = "src"}]\n', encoding='utf8')
                plan = inspect_pipeline(source, final=True, explain='Div.note')
                before, = plan['explain_post_parse']
                after, = plan['explain']
                self.assertNotIn('counted', before['classes'])
                self.assertIn('counted', after['classes'])
                self.assertEqual(after['post_parse_index'], before['index'])
                self.assertFalse(Path(plan['output']).exists())
                report = json.loads(publish(source).with_suffix('.build.json').read_text(encoding='utf8'))
                call, = [r for r in report['rules'] if r['selector'] == 'Div.note.counted']
                self.assertEqual(call['report'], {'paragraphs': 1})

    def test_plugin_from_scratch(self):
        for lang, title in [('', 'Editorial digest'), ('zh-CN', '发布简报')]:
            with self.subTest(lang=lang), TemporaryDirectory() as temp:
                root = Path(temp)
                page = (DOCS / lang / 'extending/plugin-tutorial.md').read_text(encoding='utf8')
                plugin = root / 'src/demo_notes'
                (plugin / 'presets').mkdir(parents=True)
                source = root / 'manuscript'
                (source / 'chapters').mkdir(parents=True)
                (root / 'pyproject.toml').write_text('\n'.join(snippets(page, 'toml')), encoding='utf8')
                rules, register, verify, more, install = snippets(page, 'python')
                checklist, intro, entry = snippets(page, 'markdown')
                (source / 'chapters/checklist.md').write_text(checklist, encoding='utf8')
                (plugin / 'handlers.py').write_text(rules, encoding='utf8')
                (plugin / '__init__.py').write_text(register, encoding='utf8')
                (root / 'verify_demo.py').write_text(verify, encoding='utf8')
                run_demo(root, root / 'verify_demo.py')

                # Complete part two before importing the plugin in this process.
                register = re.sub(r'    def install.*?\n\n', install + '\n', register, count=1, flags=re.S)
                (plugin / '__init__.py').write_text(register, encoding='utf8')
                (plugin / 'handlers.py').write_text(rules + '\n' + more, encoding='utf8')
                (plugin / 'presets/digest.yml').write_text(snippets(page, 'yaml')[0], encoding='utf8')
                (source / 'chapters/intro.md').write_text(intro, encoding='utf8')
                main = source / 'main.md'
                main.write_text(entry, encoding='utf8')
                plan = inspect_pipeline(main, explain='.guide-note > Para')
                self.assertEqual(len(plan['explain']), 2)
                doc = Document(publish(main))
                self.assertEqual(doc.sections[0].header.paragraphs[0].text, title)
                self.assertEqual(sum(p.paragraph_format.left_indent is not None and
                                     p.paragraph_format.left_indent.pt == 12 for p in doc.paragraphs), 2)
