"""Exercise `typeast init` and the packaged Cookiecutter workspace starter."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document

from typeast.workspace import init_workspace
from typeast.workspace.config import load_config


class WorkspaceTemplateTests(unittest.TestCase):
    def temp_dir(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name).resolve()

    def run_python(self, cwd, *args, pythonpath=None, ok=True):
        env = dict(os.environ, PYTHONUTF8="1")
        if pythonpath is not None:
            env["PYTHONPATH"] = str(pythonpath)
        result = subprocess.run([sys.executable, *args], cwd=cwd, env=env,
                                capture_output=True, text=True, encoding="utf-8", timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def run_cli(self, cwd, *args, pythonpath=None, ok=True):
        return self.run_python(cwd, "-m", "typeast", *args, pythonpath=pythonpath, ok=ok)

    def test_starters_document_uv_and_require_a_compose_capable_engine(self):
        for starter in ("markdown", "renderer"):
            for lang in ("en", "zh-CN"):
                with self.subTest(starter=starter, lang=lang):
                    root = init_workspace("sample", output_dir=self.temp_dir(), starter=starter, lang=lang)
                    self.assertIn("typeast>=0.2.0a2.dev0,<0.3", (root / "pyproject.toml").read_text("utf-8"))
                    self.assertFalse((root / "workspace.yml").exists())
                    settings = load_config(root)
                    self.assertEqual(settings["defaults"], "manuscript/defaults.yml")
                    self.assertEqual(settings.get("plugins", []), (
                        [{"factory": "typeast_sample_plugin::Plugin"}] if starter == "renderer" else []
                    ))
                    self.assertNotIn("uv.lock", (root / ".gitignore").read_text("utf-8"))
                    for name in ("README.md", "README.zh-CN.md", "AGENTS.md"):
                        guide = (root / name).read_text("utf-8")
                        self.assertIn("uv sync --locked", guide)
                        self.assertIn("uv run typeast publish manuscript/main.md", guide)

    def test_default_init_uses_builtins_and_accepts_a_new_chapter(self):
        parent = self.temp_dir()
        result = self.run_python(parent, "-I", "-m", "typeast", "init", "--no-input", "--json")
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "init")
        self.assertEqual(payload["project_slug"], "my-report")
        self.assertEqual(payload["starter"], "markdown")
        self.assertEqual(payload["lang"], "en")

        root = Path(payload["path"])
        self.assertEqual(root.parent, parent)
        self.assertEqual(payload["entry"], str(root / "manuscript" / "main.md"))
        self.assertTrue((root / "pyproject.toml").is_file())
        self.assertTrue((root / ".gitignore").is_file())
        self.assertFalse((root / "plugin").exists())
        self.assertFalse((root / "templates").exists())
        self.assertFalse((root / "defaults.yml").exists())
        self.assertEqual(
            sorted(p.name for p in (root / "manuscript").iterdir()),
            ["AGENTS.md", "chapters", "defaults.yml", "main.md"],
        )
        workspace_config = load_config(root)
        self.assertEqual(workspace_config["defaults"], "manuscript/defaults.yml")
        self.assertNotIn("plugins", workspace_config)
        self.assertIn("workspace guidelines", (root / "AGENTS.md").read_text("utf-8"))
        self.assertIn("manuscript/main.md", (root / "manuscript/AGENTS.md").read_text("utf-8"))
        self.assertIn("src/typeast_my_report_plugin/", (root / "src/AGENTS.md").read_text("utf-8"))

        (root / "manuscript/chapters/results.md").write_text("# Results\n\nSummary paragraph.\n", encoding="utf-8")
        with (root / "manuscript/main.md").open("a", encoding="utf-8") as entry:
            entry.write("\n[Results](chapters/results.md){.compose}\n")
        self.run_cli(root, "check", "manuscript/main.md", pythonpath=root / "src")
        self.run_cli(root, "publish", "manuscript/main.md", pythonpath=root / "src")
        paragraphs = [p.text for p in Document(root / "output/main.docx").paragraphs]
        self.assertLess(paragraphs.index("Project overview"), paragraphs.index("Results"))

    def test_renderer_init_loads_plugin_and_publishes_styled_note(self):
        parent = self.temp_dir()
        result = self.run_cli(
            parent,
            "init",
            "Book Club",
            "--starter",
            "renderer",
            "--lang",
            "zh",
            "--json",
        )
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["project_slug"], "book-club")
        self.assertEqual(payload["starter"], "renderer")
        self.assertEqual(payload["lang"], "zh-CN")

        root = Path(payload["path"])
        self.assertIn("工作区协作约定", (root / "AGENTS.md").read_text("utf-8"))
        self.assertIn("原稿写作约定", (root / "manuscript/AGENTS.md").read_text("utf-8"))
        self.assertIn("src/typeast_book_club_plugin/renderers.py", (root / "src/AGENTS.md").read_text("utf-8"))

        item = json.loads(
            self.run_cli(root, "inspect", "renderers", "reading-note", "--json", pythonpath=root / "src").stdout
        )
        self.assertEqual(item["detail"]["styles"], ["reading.notes"])
        self.run_cli(root, "check", "manuscript/main.md", pythonpath=root / "src")
        self.run_cli(root, "publish", "manuscript/main.md", pythonpath=root / "src")
        doc = Document(root / "output/main.docx")
        self.assertEqual([p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"], ["会前准备"])
        report = json.loads((root / "output/main.build.json").read_bytes())
        self.assertIn("reading.notes", report["style_sets"])
        self.run_python(root, "-m", "unittest", "discover", "-s", "tests", "-v", pythonpath=root / "src")

    def test_init_rejects_existing_directory_until_overwrite_is_passed(self):
        parent = self.temp_dir()
        first = init_workspace("demo", output_dir=parent)
        self.assertEqual(first, parent / "demo")

        error = json.loads(self.run_cli(parent, "init", "demo", "--json", ok=False).stdout)
        self.assertFalse(error["ok"])
        self.assertEqual(error["diagnostics"][0]["code"], "output_exists")

        rerun = json.loads(self.run_cli(parent, "init", "demo", "--overwrite", "--json").stdout)
        self.assertTrue(rerun["ok"])
        self.assertEqual(Path(rerun["path"]), first)

    def test_init_defaults_to_interactive_when_no_template_options_are_given(self):
        parent = self.temp_dir()
        with patch("cookiecutter.main.cookiecutter", return_value=str(parent / "my-report")) as mock_cc:
            created = init_workspace(output_dir=parent)
        self.assertEqual(created, parent / "my-report")
        self.assertFalse(mock_cc.call_args.kwargs["no_input"])
        self.assertIsNone(mock_cc.call_args.kwargs["extra_context"])
        self.assertFalse(mock_cc.call_args.kwargs["accept_hooks"])
