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
from typeast.workspace.config import load_config, parse_project_toml


class WorkspaceTemplateTests(unittest.TestCase):
    def temp_dir(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name).resolve()

    def run_python(self, cwd, *args, ok=True):
        env = dict(os.environ, PYTHONUTF8="1")
        env.pop("PYTHONPATH", None)
        result = subprocess.run([sys.executable, *args], cwd=cwd, env=env,
                                capture_output=True, text=True, encoding="utf-8", timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def run_cli(self, cwd, *args, ok=True):
        return self.run_python(cwd, "-m", "typeast", *args, ok=ok)

    def test_all_starters_use_explicit_templates_and_document_environment_choices(self):
        for starter in ("markdown", "renderer"):
            for lang in ("en", "zh-CN"):
                with self.subTest(starter=starter, lang=lang):
                    root = init_workspace(".", output_dir=self.temp_dir() / "sample", starter=starter, lang=lang)
                    self.assertIn("typeast>=0.2.0a3.dev0,<0.3", (root / "pyproject.toml").read_text("utf-8"))
                    self.assertFalse((root / "workspace.yml").exists())
                    settings = load_config(root)
                    self.assertNotIn("entry", settings)
                    self.assertEqual(settings["defaults"], "manuscript/defaults.yml")
                    self.assertEqual(settings.get("plugins", []), (
                        [{"factory": "typeast_sample_plugin::Plugin", "path": "src"}] if starter == "renderer" else []
                    ))
                    self.assertNotIn("uv.lock", (root / ".gitignore").read_text("utf-8"))
                    # Cookiecutter can misclassify UTF-8 Markdown as binary and copy it verbatim.
                    for path in root.rglob("*.md"):
                        self.assertNotIn("cookiecutter.", path.read_text("utf-8"), path.relative_to(root))
                    heading = "工作区协作约定" if lang == "zh-CN" else "workspace guidelines"
                    self.assertTrue((root / "AGENTS.md").read_text("utf-8").startswith(f"# sample {heading}"))
                    for name in ("README.md", "README.zh-CN.md", "AGENTS.md"):
                        guide = (root / name).read_text("utf-8")
                        self.assertIn("uv sync --locked", guide)
                        self.assertIn("uv run typeast publish manuscript/main.md", guide)
                        self.assertIn("python -m pip install -e .", guide)
                        self.assertIn("Conda", guide)
                        self.assertIn("poetry install --no-root", guide)
                        self.assertIn("poetry run typeast publish manuscript/main.md", guide)
                        self.assertNotIn("pipx", guide)
                    self.run_cli(root, "check", "manuscript/main.md")
                    self.run_cli(root, "publish", "manuscript/main.md", "--quiet")
                    self.assertTrue((root / "output/main.docx").is_file())
                    self.run_python(root, "-m", "unittest", "discover", "-s", "tests")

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
        self.run_cli(root, "check", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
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
            self.run_cli(root, "inspect", "renderers", "reading-note", "--json").stdout
        )
        self.assertEqual(item["detail"]["styles"], ["reading.notes"])
        self.assertNotIn("_typeast_local_", json.dumps(item))
        self.run_cli(root, "check", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
        doc = Document(root / "output/main.docx")
        self.assertEqual([p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"], ["会前准备"])
        report = json.loads((root / "output/main.build.json").read_bytes())
        self.assertIn("reading.notes", report["style_sets"])
        self.run_python(root, "-m", "unittest", "discover", "-s", "tests", "-v")

    def test_init_dot_preserves_environment_and_uses_the_current_directory(self):
        root = self.temp_dir() / "Book Club"
        existing = (".venv/pyvenv.cfg", ".git/HEAD", "notes.txt", "manuscript/chapters/mine.md")
        for name in existing:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("keep", encoding="utf-8")
        result = self.run_cli(root, "init", ".", "--starter", "renderer", "--lang", "zh", "--json")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["path"], str(root))
        self.assertEqual(payload["project_slug"], "book-club")
        self.assertEqual(payload["entry"], str(root / "manuscript/main.md"))
        self.assertEqual(payload["lang"], "zh-CN")
        self.assertEqual(load_config(root)["plugins"], [{"factory": "typeast_book_club_plugin::Plugin", "path": "src"}])
        self.assertTrue((root / "src/typeast_book_club_plugin/renderers.py").is_file())
        self.assertFalse((root / "book-club").exists())
        self.assertFalse((root / "uv.lock").exists())
        for name in existing:
            self.assertEqual((root / name).read_text("utf-8"), "keep")

    def test_init_dot_extends_an_existing_python_project_without_rewriting_it(self):
        root = self.temp_dir() / "My Report"
        root.mkdir()
        project = root / "pyproject.toml"
        raw = (
            '# A comment mentioning [tool.typeast]\n[project]\nname = "existing"\nversion = "2.0"\n'
            'dependencies = ["typeast", "some-library"]  # keep this\n'
            '[build-system]\nrequires = ["poetry-core"]\nbuild-backend = "poetry.core.masonry.api"\n'
            '[tool.poetry]\npackages = [{ include = "existing" }]\n[tool.ruff]\nline-length = 96\n'
            '[tool.setuptools.packages.find]\nwhere = ["lib"]'
        ).replace("\n", "\r\n").encode("utf-8-sig")
        project.write_bytes(raw)
        keep = ("README.md", ".gitignore", "AGENTS.md", "src/AGENTS.md", "poetry.lock", "lib/existing/__init__.py")
        for name in keep:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(b"# existing\n")
        self.run_cli(root, "init", ".", "--starter", "renderer", "--lang", "zh-CN")
        actual = project.read_bytes()
        self.assertTrue(actual.startswith(raw + b"\r\n\r\n[tool.typeast]\r\n"))
        self.assertNotIn(b"\n", actual.replace(b"\r\n", b""))
        data = parse_project_toml(actual, project)
        workspace = data["tool"].pop("typeast")
        self.assertEqual(data, parse_project_toml(raw, project))
        self.assertEqual(workspace["plugins"], [{"factory": "typeast_my_report_plugin::Plugin", "path": "src"}])
        for name in keep:
            self.assertEqual((root / name).read_bytes(), b"# existing\n")
        self.run_cli(root, "inspect", "renderers", "reading-note")
        self.run_cli(root, "check", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md", "--quiet")
        self.assertTrue((root / "output/main.docx").is_file())
        self.run_python(root, "-m", "unittest", "discover", "-s", "tests", "-v")

    def test_init_dot_appends_only_the_workspace_tables_to_a_minimal_project(self):
        for raw in (b"", b"[project]\nname = 'paper'\n", b"[tool.poetry]\npackage-mode = false\n"):
            with self.subTest(raw=raw):
                root = self.temp_dir()
                project = root / "pyproject.toml"
                project.write_bytes(raw)
                init_workspace(".", output_dir=root)
                new = project.read_bytes()
                self.assertTrue(new.startswith(raw))
                added = parse_project_toml(new[len(raw):], project)
                self.assertEqual(added, {"tool": {"typeast": load_config(root)}})
                self.assertNotIn("plugins", load_config(root))
                self.assertIn(b'# path = "src"', new)

    def test_init_dot_rejects_unmergeable_projects_before_writing_files(self):
        for raw, code in (
            (b"[project", "invalid_toml"), (b"\xff", "invalid_toml"), (b"tool = 1", "invalid_workspace"),
            (b"tool = { other = {} }", "invalid_workspace"), (b"[tool.typeast]", "output_exists"),
            (b"[[tool.typeast.plugins]]", "output_exists"), (b'tool."typeast".entry = "mine.md"', "output_exists"),
        ):
            with self.subTest(raw=raw):
                root = self.temp_dir()
                project = root / "pyproject.toml"
                project.write_bytes(raw)
                for overwrite in (False, True):
                    with self.assertRaises(ValueError) as caught:
                        init_workspace(".", output_dir=root, overwrite=overwrite)
                    self.assertEqual(caught.exception.code, code)
                    self.assertEqual(list(root.iterdir()), [project])
                    self.assertEqual(project.read_bytes(), raw)

    def test_init_dot_checks_all_conflicts_before_writing_and_overwrites_only_starter_files(self):
        root = self.temp_dir()
        project = root / "pyproject.toml"
        original = b'[project]\nname = "original"\n'
        project.write_bytes(original)
        conflict = root / "manuscript/main.md"
        conflict.parent.mkdir()
        conflict.write_bytes(b"original")
        error = json.loads(self.run_cli(root, "init", ".", "--json", ok=False).stdout)["diagnostics"][0]
        self.assertEqual(error["code"], "output_exists")
        self.assertEqual(error["path"], str(conflict))
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["manuscript", "pyproject.toml"])
        self.assertEqual(project.read_bytes(), original)
        self.assertEqual(conflict.read_bytes(), b"original")
        self.assertEqual(init_workspace(".", output_dir=root, overwrite=True), root)
        self.assertNotIn("entry", load_config(root))
        self.assertTrue(project.read_bytes().startswith(original))
        self.assertNotEqual(conflict.read_bytes(), b"original")

    def test_init_dot_never_appends_through_a_linked_project(self):
        root = self.temp_dir()
        original = root / "other.toml"
        original.write_bytes(b"[project]\n")
        (root / "pyproject.toml").hardlink_to(original)
        with self.assertRaisesRegex(ValueError, "pyproject.toml"):
            init_workspace(".", output_dir=root, overwrite=True)
        self.assertEqual(original.read_bytes(), b"[project]\n")
        self.assertFalse((root / "manuscript").exists())

    def test_init_dot_rejects_a_file_blocking_a_subdirectory_even_with_overwrite(self):
        root = self.temp_dir()
        (root / "manuscript").touch()
        with self.assertRaisesRegex(ValueError, "manuscript"):
            init_workspace(".", output_dir=root, overwrite=True)
        self.assertEqual(list(root.iterdir()), [root / "manuscript"])

    def test_init_dot_keeps_unrelated_files_even_when_hard_linked(self):
        root = self.temp_dir()
        original = root / "notes.txt"
        original.write_text("keep", encoding="utf-8")
        (root / "README.md").hardlink_to(original)
        with self.assertRaisesRegex(ValueError, "README.md"):
            init_workspace(".", output_dir=root, overwrite=True)
        self.assertEqual(original.read_text("utf-8"), "keep")
        self.assertFalse((root / "pyproject.toml").exists())

    def test_init_dot_does_not_write_through_links(self):
        root, other = self.temp_dir(), self.temp_dir()
        try:
            (root / "manuscript").symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("Directory symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "manuscript"):
            init_workspace(".", output_dir=root, overwrite=True)
        self.assertEqual(list(other.iterdir()), [])
        self.assertFalse((root / "pyproject.toml").exists())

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
