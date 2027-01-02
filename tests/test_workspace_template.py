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

    def test_all_starters_generate_only_the_selected_components_in_both_languages(self):
        for starter in ("manuscript", "plugin", "combined"):
            for lang in ("en", "zh-CN"):
                with self.subTest(starter=starter, lang=lang):
                    root = init_workspace(".", output_dir=self.temp_dir() / "sample", starter=starter, lang=lang)
                    project = root / "pyproject.toml"
                    data = parse_project_toml(project.read_bytes(), project)
                    self.assertIn("typeast>=0.2.0a14.dev0,<0.3", data["project"]["dependencies"])
                    self.assertFalse((root / "workspace.yml").exists())
                    settings = load_config(root)
                    self.assertNotIn("entry", settings)
                    self.assertNotIn("starter", settings)
                    writing = starter != "plugin"
                    coding = starter != "manuscript"
                    module = "sample" if starter == "plugin" else "typeast_sample_plugin"
                    self.assertEqual((root / "manuscript").exists(), writing)
                    self.assertEqual((root / "src").exists(), coding)
                    self.assertEqual((root / "tests").exists(), coding)
                    self.assertEqual("build-system" in data, coding)
                    self.assertEqual(data["project"].get("readme"), "README.md" if coding else None)
                    self.assertEqual("setuptools" in data["tool"], coding)
                    self.assertEqual("defaults" in settings, writing)
                    self.assertEqual("source-root" in settings, writing)
                    self.assertEqual("output-dir" in settings, writing)
                    self.assertEqual("plugins" in settings, coding)
                    self.assertNotIn("uv.lock", (root / ".gitignore").read_text("utf-8"))
                    for path in root.rglob("*.md"):
                        self.assertNotIn("cookiecutter.", path.read_text("utf-8"), path.relative_to(root))
                    if writing:
                        self.assertIn("-o output/main.ast.json --json",
                                      (root / "manuscript/AGENTS.md").read_text("utf-8"))
                    if coding:
                        plugin_guide = (root / "src/AGENTS.md").read_text("utf-8")
                        for example in ("read_source(source, tree)", "toolkit.resource_path(ctx.template.path, value)",
                                        "ctx.resource_base / value", "toolkit.resource_path(ctx.path, value)"):
                            self.assertIn(example, plugin_guide)
                    heading = "工作区协作约定" if lang == "zh-CN" else "workspace guidelines"
                    self.assertTrue((root / "AGENTS.md").read_text("utf-8").startswith(f"# sample {heading}"))
                    for name in ("README.md", "README.zh-CN.md", "AGENTS.md"):
                        guide = (root / name).read_text("utf-8")
                        for command in ("uv sync --locked", "Conda", "poetry install --no-root"):
                            self.assertIn(command, guide)
                        self.assertNotIn("pipx", guide)
                        self.assertIn("invalid_arguments", guide)
                        self.assertIn("`outputs`", guide)
                        self.assertIn("`stage`", guide)
                        self.assertIn("-o output/main.ast.json", guide)
                        self.assertIn("Pandoc JSON", guide)
                        if name != "AGENTS.md":
                            self.assertEqual("read_source(source, tree)" in guide, coding)
                        for term in ("coverage.executed", "coverage.planned", "`warnings`", "`diagnostics`", "--final"):
                            self.assertIn(term, guide)
                        if name != "AGENTS.md":
                            entry = "manuscript/main.md" if writing else "entry.md"
                            self.assertIn(f"typeast inspect pipeline {entry} --json", guide)
                        self.assertIn("output_renamed", guide)
                        if name != "AGENTS.md":
                            self.assertIn("typeast>=0.2.0a14.dev0,<0.3", guide)
                        self.assertEqual("manuscript/" in guide, writing)
                        self.assertNotIn("typeast check", guide)
                        for command in ("parse", "render", "publish"):
                            self.assertEqual(f"uv run typeast {command} manuscript/main.md" in guide, writing)
                        self.assertEqual("uv run typeast clean --dry-run" in guide, writing)
                        self.assertEqual("src/" in guide, coding)
                        for stage in ("transform", "write", "layout"):
                            self.assertEqual(f"`renderer.{stage}`" in guide, writing)
                        self.assertNotIn("typeast inspect rules", guide)
                        self.assertEqual("transform::reading-note" in guide, coding)
                        if name == "AGENTS.md" or writing:
                            self.assertIn("schema_version", guide)
                            self.assertIn("`renderer.definitions`", guide)
                            self.assertIn("`hooks`", guide)
                        self.assertNotIn("/rules.py", guide)
                        for decorator in ("@renderer.transform", "@renderer.write", "@renderer.layout", "@hook.post_render"):
                            self.assertEqual(decorator in guide, coding)
                        self.assertEqual("toolkit.text" in guide, coding)
                        self.assertEqual("ctx.resource_base" in guide, coding)
                        self.assertEqual("typeast.builtins" in guide, coding)
                        self.assertEqual("typeast.workspace" in guide, coding)
                        self.assertEqual("python -m unittest discover -s tests" in guide, coding)
                    reference = f"{module}::presets/reading.yml"
                    self.assertEqual((root / "src" / module / "presets/reading.yml").is_file(), coding)
                    if writing:
                        guide = (root / "manuscript/AGENTS.md").read_text("utf-8")
                        self.assertIn("typeast publish manuscript/main.md --quiet --json", guide)
                        self.assertIn("output_renamed", guide)
                        self.assertIn("write::table-header", guide)
                        self.assertIn("inspect pipeline manuscript/main.md --explain Table --json", guide)
                        self.assertIn("--final", guide)
                        self.assertIn("typeast parse manuscript/main.md --json", guide)
                        self.assertNotIn("typeast check", guide)
                        defaults = (root / "manuscript/defaults.yml").read_text("utf-8")
                        self.assertEqual(reference in defaults, coding)
                        self.assertEqual(settings["defaults"], "manuscript/defaults.yml")
                        note = (root / "manuscript/chapters/next-steps.md").read_text("utf-8")
                        self.assertEqual('.reading-note' in note, coding)
                        result = self.run_cli(root, "parse", "manuscript/main.md", "--json")
                        self.assertEqual(json.loads(result.stdout)["command"], "parse")
                        self.assertFalse((root / "output").exists())
                        self.run_cli(root, "render", "manuscript/main.md", "--quiet")
                        self.assertTrue((root / "output/intermediate/main.docx").is_file())
                        self.assertFalse((root / "output/main.docx").exists())
                        self.assertFalse(list((root / "output").rglob("*.build.json")))
                        result = self.run_cli(root, "publish", "manuscript/main.md", "--quiet", "--json")
                        summary = json.loads(result.stdout)
                        self.assertTrue(summary["ok"])
                        self.assertEqual([item["name"] for item in summary["outputs"]], ["DOCX", "Report"])
                        self.assertEqual(summary["warnings"], [])
                        self.assertTrue((root / "output/main.docx").is_file())
                        self.assertTrue((root / "output/main.build.json").is_file())
                    if coding:
                        self.assertEqual(settings["plugins"], [{"factory": module + "::Plugin", "path": "src"}])
                        self.assertEqual(data["tool"]["setuptools"]["package-data"],
                                         {module: ["presets/**/*.yml", "presets/**/*.yaml"]})
                        find = data["tool"]["setuptools"]["packages"]["find"]
                        self.assertEqual(find, {"where": ["src"], "include": [module, module + ".*"]})
                        self.assertFalse((root / "src" / module / "rules.py").exists())
                        for file in ("__init__.py", "renderer.py"):
                            code = (root / "src" / module / file).read_text("utf-8")
                            self.assertIn("from typeast import", code)
                            self.assertNotIn("typeast.engine", code)
                        self.assertIn("ctx.warn(", (root / "src/AGENTS.md").read_text("utf-8"))
                        for path in (root / "AGENTS.md", root / "src/AGENTS.md"):
                            guide = path.read_text("utf-8")
                            self.assertIn("transform::reading-note", guide)
                            self.assertIn("coverage.planned", guide)
                            self.assertIn("`diagnostics`", guide)
                            self.assertIn("@renderer.transform", guide)
                            self.assertIn("@hook.post_render", guide)
                            self.assertIn("toolkit.text", guide)
                        source = (root / "src" / module / "renderer.py").read_text("utf-8")
                        self.assertIn('toolkit.text(ctx.meta.param("label", fallback)', source)
                        self.assertIn("from typeast.workspace import publish",
                                      (root / "tests/test_plugin.py").read_text("utf-8"))
                        self.run_cli(root, "inspect", "renderer", "reading-note")
                        self.run_python(root, "-m", "unittest", "discover", "-s", "tests")
                    if not writing:
                        self.assertFalse((root / "output").exists())

    def test_generated_rules_type_check_as_an_external_plugin(self):
        root = init_workspace(".", output_dir=self.temp_dir() / "notes", starter="plugin")
        self.run_python(root, "-I", "-m", "mypy", "--strict", "--no-incremental", "src")

    def test_old_starter_names_are_not_accepted(self):
        root = self.temp_dir()
        for old in ("markdown", "renderer"):
            with self.subTest(starter=old):
                with self.assertRaisesRegex(ValueError, "Unsupported workspace starter"):
                    init_workspace(".", starter=old, output_dir=root)
                result = self.run_cli(root, "init", ".", "--starter", old, ok=False)
                self.assertEqual(result.returncode, 2)
                self.assertIn("--starter", result.stderr)
                self.assertEqual(list(root.iterdir()), [])

    def test_plugin_has_no_entry_and_reports_only_its_own_files(self):
        parent = self.temp_dir()
        result = json.loads(self.run_cli(parent, "init", "My Plugin", "--starter", "plugin", "--json").stdout)
        root = parent / "my-plugin"
        self.assertEqual(result["schema_version"], 3)
        self.assertEqual(result["starter"], "plugin")
        self.assertIsNone(result["entry"])
        self.assertIn("src/my_plugin/renderer.py", result["files"])
        self.assertIn("tests/test_plugin.py", result["files"])
        self.assertEqual(result["files"], sorted(p.relative_to(root).as_posix()
                                                 for p in root.rglob("*") if p.is_file()))
        self.assertFalse((root / "manuscript").exists())

    def test_existing_projects_keep_unselected_paths_and_packaging_rules(self):
        for starter, excluded in [("plugin", "manuscript"), ("manuscript", "src"), ("manuscript", "tests")]:
            with self.subTest(starter=starter, excluded=excluded):
                root = self.temp_dir() / "demo"
                root.mkdir()
                (root / excluded).write_text("keep", encoding="utf-8")
                (root / "README.md").write_text("existing", encoding="utf-8")
                project = root / "pyproject.toml"
                raw = b'[tool.poetry]\npackage-mode = false\n'
                project.write_bytes(raw)
                result = json.loads(self.run_cli(root, "init", ".", "--starter", starter, "--json").stdout)
                self.assertNotIn("README.md", result["files"])
                self.assertIn("pyproject.toml", result["files"])
                self.assertEqual((root / excluded).read_text("utf-8"), "keep")
                self.assertTrue(project.read_bytes().startswith(raw))
                self.assertEqual(parse_project_toml(project.read_bytes()[len(raw):], project),
                                 {"tool": {"typeast": load_config(root)}})
                if starter == "plugin":
                    self.run_cli(root, "inspect", "renderer", "reading-note")

    def test_plugin_uses_importable_names_for_unusual_directories(self):
        for slug in ("class", "123-items", "typeast"):
            with self.subTest(slug=slug):
                root = init_workspace(slug, output_dir=self.temp_dir(), starter="plugin")
                module = load_config(root)["plugins"][0]["factory"].partition("::")[0]
                self.assertEqual(module, "typeast_" + slug.replace("-", "_") + "_plugin")
                self.assertTrue((root / "src" / module / "__init__.py").is_file())

    def test_default_init_uses_builtins_and_accepts_a_new_chapter(self):
        parent = self.temp_dir()
        result = self.run_python(parent, "-I", "-m", "typeast", "init", "--no-input", "--json")
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "init")
        self.assertEqual(payload["project_slug"], "my-report")
        self.assertEqual(payload["starter"], "manuscript")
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
        self.assertFalse((root / "src").exists())
        self.assertFalse((root / "tests").exists())

        (root / "manuscript/chapters/results.md").write_text("# Results\n\nSummary paragraph.\n", encoding="utf-8")
        with (root / "manuscript/main.md").open("a", encoding="utf-8") as entry:
            entry.write("\n[Results](chapters/results.md){.compose}\n")
        self.run_cli(root, "parse", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
        paragraphs = [p.text for p in Document(root / "output/main.docx").paragraphs]
        self.assertLess(paragraphs.index("Project overview"), paragraphs.index("Results"))

    def test_combined_init_loads_plugin_and_publishes_styled_note(self):
        parent = self.temp_dir()
        result = self.run_cli(
            parent,
            "init",
            "Book Club",
            "--starter",
            "combined",
            "--lang",
            "zh",
            "--json",
        )
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["project_slug"], "book-club")
        self.assertEqual(payload["starter"], "combined")
        self.assertEqual(payload["lang"], "zh-CN")

        root = Path(payload["path"])
        self.assertIn("工作区协作约定", (root / "AGENTS.md").read_text("utf-8"))
        self.assertIn("原稿写作约定", (root / "manuscript/AGENTS.md").read_text("utf-8"))
        self.assertIn("src/typeast_book_club_plugin/renderer.py", (root / "src/AGENTS.md").read_text("utf-8"))

        item = json.loads(
            self.run_cli(root, "inspect", "renderer", "transform::reading-note", "--json").stdout
        )
        self.assertEqual(item["schema_version"], 3)
        self.assertEqual(item["detail"]["identifier"], "transform::reading-note")
        self.assertEqual(item["detail"]["styles"], ["reading.notes"])
        self.assertEqual(item["detail"]["cli"]["--note-label"]["path"], "params.transform.reading-note.label")
        self.assertNotIn("_typeast_local_", json.dumps(item))
        self.run_cli(root, "parse", "manuscript/main.md")
        self.run_cli(root, "publish", "manuscript/main.md")
        doc = Document(root / "output/main.docx")
        self.assertEqual([p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"], ["会前准备"])
        self.run_cli(root, "publish", "--note-label", "讨论", "manuscript/main.md")
        doc = Document(root / "output/main.docx")
        self.assertEqual([p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"], ["讨论"])
        report = json.loads((root / "output/main.build.json").read_bytes())
        self.assertIn("reading.notes", report["style_sets"])
        self.assertEqual(doc.sections[0].header.paragraphs[0].text, "读书会")
        self.assertEqual(report["schema_version"], 3)
        definition = report["renderer"]["definitions"]["write::note-body"]
        self.assertEqual(definition["selector"], "Div.reading-note > Para")
        self.assertTrue(any(r["identifier"] == "write::note-body" for r in report["renderer"]["write"]))
        self.assertTrue(any("layout::reading-header" in scope for scope in report["renderer"]["layout"]))
        self.run_python(root, "-m", "unittest", "discover", "-s", "tests", "-v")

    def test_init_dot_preserves_environment_and_uses_the_current_directory(self):
        root = self.temp_dir() / "Book Club"
        existing = (".venv/pyvenv.cfg", ".git/HEAD", "notes.txt", "manuscript/chapters/mine.md")
        for name in existing:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("keep", encoding="utf-8")
        result = self.run_cli(root, "init", ".", "--starter", "combined", "--lang", "zh", "--json")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["path"], str(root))
        self.assertEqual(payload["project_slug"], "book-club")
        self.assertEqual(payload["entry"], str(root / "manuscript/main.md"))
        self.assertEqual(payload["lang"], "zh-CN")
        self.assertEqual(load_config(root)["plugins"], [{"factory": "typeast_book_club_plugin::Plugin", "path": "src"}])
        self.assertTrue((root / "src/typeast_book_club_plugin/renderer.py").is_file())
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
            'dependencies = ["typeast==0.2.0a5", "some-library"]  # keep this\n'
            '[build-system]\nrequires = ["poetry-core"]\nbuild-backend = "poetry.core.masonry.api"\n'
            '[tool.poetry]\npackages = [{ include = "existing" }]\n[tool.ruff]\nline-length = 96\n'
            '[tool.setuptools.packages.find]\nwhere = ["lib"]'
        ).replace("\n", "\r\n").encode("utf-8-sig")
        project.write_bytes(raw)
        keep = ("README.md", ".gitignore", "AGENTS.md", "src/AGENTS.md", "poetry.lock", "lib/existing/__init__.py")
        for name in keep:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(b"# existing\n")
        self.run_cli(root, "init", ".", "--starter", "combined", "--lang", "zh-CN")
        actual = project.read_bytes()
        self.assertTrue(actual.startswith(raw + b"\r\n\r\n[tool.typeast]\r\n"))
        self.assertNotIn(b"\n", actual.replace(b"\r\n", b""))
        data = parse_project_toml(actual, project)
        workspace = data["tool"].pop("typeast")
        self.assertEqual(data, parse_project_toml(raw, project))
        self.assertEqual(workspace["plugins"], [{"factory": "typeast_my_report_plugin::Plugin", "path": "src"}])
        for name in keep:
            self.assertEqual((root / name).read_bytes(), b"# existing\n")
        self.run_cli(root, "inspect", "renderer", "reading-note")
        self.run_cli(root, "parse", "manuscript/main.md")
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
                self.assertNotIn(b"tool.typeast.plugins", new)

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
        self.assertEqual(error["schema_version"], 3)
        self.assertEqual(error["diagnostics"][0]["code"], "output_exists")

        rerun = json.loads(self.run_cli(parent, "init", "demo", "--overwrite", "--json").stdout)
        self.assertTrue(rerun["ok"])
        self.assertEqual(Path(rerun["path"]), first)

    def test_init_defaults_to_interactive_when_no_template_options_are_given(self):
        parent = self.temp_dir()
        with patch("cookiecutter.prompt.read_user_variable", return_value="Review Plugin"), \
                patch("cookiecutter.prompt.read_user_choice", side_effect=["zh-CN", "plugin"]):
            created = init_workspace(output_dir=parent)
        self.assertEqual(created, parent / "review-plugin")
        self.assertTrue((created / "src/review_plugin/renderer.py").is_file())
        self.assertFalse((created / "manuscript").exists())
        self.assertIn("工作区协作约定", (created / "AGENTS.md").read_text("utf-8"))
