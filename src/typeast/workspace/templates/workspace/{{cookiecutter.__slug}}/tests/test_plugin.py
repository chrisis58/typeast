"""Regression tests for local workspace extensions using isolated temporary inputs."""

import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from typeast import DiagnosticError
from typeast.workspace import publish


class LocalPluginTests(unittest.TestCase):
    def test_reading_note_renders_label_and_registers_style_set(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            package = Path("src") / "{{ cookiecutter.__module }}"
            copytree(Path(__file__).resolve().parents[1] / package, root / package)
            (root / "pyproject.toml").write_text(
                '[tool.typeast]\n'
                '[[tool.typeast.plugins]]\n'
                'factory = "{{ cookiecutter.__module }}::Plugin"\n'
                'path = "src"\n',
                encoding="utf-8",
            )
            entry = root / "main.md"
            entry.write_text(
                '---\ninclude: {{ cookiecutter.__module }}::presets/reading.yml\n---\n'
                '::: {.reading-note}\nFirst note.\n:::\n\n'
                '::: {.reading-note label="Check"}\n'
                "Keep **formatted** body text.\n"
                ":::\n",
                encoding="utf-8",
            )
            doc = Document(publish(entry))
            labels = [p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"]
            self.assertEqual(labels, ["{% if cookiecutter.language == 'zh-CN' %}会前准备{% else %}Before the meeting{% endif %}", "Check"])
            self.assertEqual(doc.sections[0].header.paragraphs[0].text,
                             "{% if cookiecutter.language == 'zh-CN' %}读书会{% else %}Book club{% endif %}")
            self.assertEqual(doc.paragraphs[1].paragraph_format.left_indent.pt, 12)
            output = publish(entry, overrides={"params": {"transform": {"reading-note": {"label": 42}}}})
            doc = Document(output)
            labels = [p.text for p in doc.paragraphs if p.style.name == "Reading Note Label"]
            self.assertEqual(labels, ["42", "Check"])
            report = json.loads(output.with_suffix(".build.json").read_bytes())
            self.assertEqual(report["schema_version"], 3)
            self.assertEqual(report["input"], {"provider": "filesystem", "identity": None})
            self.assertTrue(report["typeast_version"])
            self.assertIn("reading.notes", report["style_sets"])
            calls = report["renderer"]
            self.assertEqual(calls["definitions"]["write::note-body"]["selector"], "Div.reading-note > Para")
            self.assertEqual(calls["definitions"]["transform::reading-note"]["when"], "leave")
            self.assertIn("layout::reading-header", calls["definitions"])
            self.assertEqual([r["report"]["body_blocks"] for r in calls["transform"]
                              if r["identifier"] == "transform::reading-note"], [1, 1])
            self.assertEqual([r["identifier"] for r in calls["write"]], ["write::note-body"] * 2)
            self.assertTrue(any("layout::reading-header" in scope for scope in calls["layout"]))
            for invalid in ("   ", False):
                with self.subTest(label=invalid), self.assertRaisesRegex(
                    DiagnosticError, r"reading-note\.label must be nonempty text"
                ):
                    publish(entry, overrides={"params": {"transform": {"reading-note": {"label": invalid}}}})


if __name__ == "__main__":
    unittest.main()
