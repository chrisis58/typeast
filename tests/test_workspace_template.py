"""Exercise the Cookiecutter starter with an installed Typeast."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from docx import Document
import yaml


TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "workspace"


@unittest.skipUnless(find_spec("cookiecutter"), "Install the templates extra to test the workspace starter")
class WorkspaceTemplateTests(unittest.TestCase):
    def generate(self, **options):
        from cookiecutter.main import cookiecutter

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(cookiecutter(
            str(TEMPLATE), no_input=True, extra_context=options, output_dir=temp.name,
            default_config={"replay_dir": str(Path(temp.name) / "replay")}, accept_hooks=False,
        ))

    def run_python(self, root, *args):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(root / "src"))
        result = subprocess.run([sys.executable, *args], cwd=root, env=env,
                                capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def run_cli(self, root, *args):
        return self.run_python(root, "-m", "typeast", *args)

    def test_default_workspace_uses_builtins_and_accepts_a_new_chapter(self):
        root = self.generate()
        self.assertEqual(root.name, "my-report")
        self.assertTrue((root / "pyproject.toml").is_file())
        self.assertFalse((root / "plugin").exists())
        self.assertFalse((root / "templates").exists())
        self.assertEqual(
            sorted(p.name for p in (root / "manuscript").iterdir()),
            ["AGENTS.md", "chapters", "main.md"],
        )
        self.assertNotIn("plugins", yaml.safe_load((root / "workspace.yml").read_text("utf-8")))
        self.assertIn("workspace guidelines", (root / "AGENTS.md").read_text("utf-8"))
        self.assertIn("manuscript/main.md", (root / "manuscript/AGENTS.md").read_text("utf-8"))
        self.assertIn("src/typeast_my_report_plugin/", (root / "src/AGENTS.md").read_text("utf-8"))
        (root / "manuscript/chapters/results.md").write_text("# Results\n\nSummary paragraph.\n", encoding="utf-8")
        with (root / "manuscript/main.md").open("a", encoding="utf-8") as entry:
            entry.write("- [Results](chapters/results.md)\n")
        self.run_cli(root, "check", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
        paragraphs = [p.text for p in Document(root / "output/main.docx").paragraphs]
        self.assertLess(paragraphs.index("Project overview"), paragraphs.index("Results"))

    def test_renderer_workspace_loads_plugin_and_publishes_styled_note(self):
        root = self.generate(project_slug="Book Club", starter="renderer", language="zh-CN")
        self.assertEqual(root.name, "book-club")
        self.assertIn("工作区协作约定", (root / "AGENTS.md").read_text("utf-8"))
        self.assertIn("原稿写作约定", (root / "manuscript/AGENTS.md").read_text("utf-8"))
        self.assertIn("src/typeast_book_club_plugin/renderers.py", (root / "src/AGENTS.md").read_text("utf-8"))
        item = json.loads(self.run_cli(root, "inspect", "renderers", "reading-note", "--json"))
        self.assertEqual(item["detail"]["styles"], ["reading.notes"])
        self.run_cli(root, "check", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
        doc = Document(root / "output/main.docx")
        self.assertEqual([p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"], ["会前准备"])
        report = json.loads((root / "output/main.build.json").read_bytes())
        self.assertIn("reading.notes", report["style_sets"])
        self.run_python(root, "-m", "unittest", "discover", "-s", "tests", "-v")
