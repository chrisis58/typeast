"""Exercise the bilingual site examples against the installed distribution."""
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from docx import Document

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
