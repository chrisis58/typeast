"""The same plugin should type-check against a published wheel and a local install."""
from importlib.resources import files
import inspect
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Literal, get_args, get_type_hints
import unittest

import typeast
import typeast.workspace as workspace
from typeast import DiagnosticError, TransformContext, hook, renderer
from typeast.engine.extensions import Rule
from typeast.engine.sections import SectionMark


class ExtensionTypingTests(unittest.TestCase):
    def test_type_hints_and_runtime_choices_agree(self):
        when = get_type_hints(renderer.transform)['when']
        self.assertEqual(when, Literal['enter', 'leave'])
        self.assertEqual(get_type_hints(Rule)['when'], when | None)
        self.assertEqual(inspect.signature(renderer.transform).parameters['when'].default, 'enter')
        for timing in get_args(when):
            def handler(ctx: TransformContext) -> None:
                pass

            callback = renderer.transform('.chapter', when=timing)(handler)
            self.assertIs(callback, handler)
            self.assertEqual(callback.__typeast_rule__.when, timing)
        with self.assertRaisesRegex(ValueError, 'enter.*leave'):
            renderer.transform('.chapter', when='exit')

        writer = get_type_hints(TransformContext)['section']
        page_break = get_type_hints(writer.mark)['page_break']
        self.assertEqual(page_break, Literal['none', 'before', 'after', 'all'])
        self.assertEqual(get_type_hints(SectionMark)['page_break'], page_break)
        self.assertEqual(inspect.signature(writer.mark).parameters['page_break'].default, 'none')
        for value in get_args(page_break):
            writer('chapter').mark(page_break=value)
        with self.assertRaises(DiagnosticError) as caught:
            writer('chapter').mark(page_break='both')
        self.assertEqual((caught.exception.code, caught.exception.field), ('invalid_section_mark', 'page_break'))

    def test_decorators_describe_their_options_and_return_the_original_callable(self):
        for decorate in (typeast.parser, typeast.input_provider, renderer.transform, renderer.write, renderer.layout,
                         hook.pre_parse, hook.post_parse, hook.pre_render, hook.post_render,
                         hook.pre_publish, hook.post_publish):
            with self.subTest(decorator=decorate.__name__):
                hints = get_type_hints(decorate)
                self.assertEqual(set(hints), {*inspect.signature(decorate).parameters, 'return'})
                first = 'selector' if 'selector' in hints else 'name'
                self.assertIs(hints[first], str)
                signature, result = get_args(hints['return'])
                self.assertIs(signature[0], result)

    def test_workspace_annotations_and_inspection_fields_match_runtime(self):
        for name in workspace.__all__:
            entry = getattr(workspace, name)
            if inspect.isfunction(entry) or entry is workspace.WorkspaceEngine:
                with self.subTest(name=name):
                    function = entry.__init__ if inspect.isclass(entry) else entry
                    hints = get_type_hints(function)
                    self.assertEqual(set(hints), (set(inspect.signature(function).parameters) - {'self'}) | {'return'})

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'pyproject.toml').write_text('[tool.typeast]\n', encoding='utf-8')
            source = root / 'main.md'
            source.write_text('Body', encoding='utf-8')
            schema = get_type_hints(workspace.inspect_pipeline)['return']
            preview = workspace.inspect_pipeline(source)
            final = workspace.inspect_pipeline(source, explain='Para', final=True)
            self.assertEqual(schema.__required_keys__, preview.keys())
            self.assertEqual(set(get_type_hints(schema)), final.keys())
            registry = workspace.inspect_extensions(builtins=True)
            detail = workspace.inspect_extensions('renderer', name='section', builtins=True)
            schema = get_type_hints(workspace.inspect_extensions)['return']
            self.assertEqual(set(get_type_hints(schema)), registry.keys() | detail.keys())

    def test_workspace_calls_type_check_outside_the_checkout(self):
        self.check_types({'workspace_api.py': """
from pathlib import Path
from typing import Literal
from typeast import PrePublishContext
from typeast.workspace import (
    ParsedDocument, WorkspaceEngine, configure_pandoc, init_workspace, inspect_extensions,
    inspect_pipeline, parse, publish, render, render_bytes,
)

def profile(names: frozenset[str]) -> str | None:
    return "draft" if "draft" in names else None

root: Path = init_workspace(".", output_dir=Path("."), lang="zh-CN", starter="combined")
entry = root / "main.md"
engine = WorkspaceEngine(root, entry, progress=print)
version: str = configure_pandoc()
tree: ParsedDocument = parse(entry, profile=profile, overrides={"draft": True}, input="filesystem")
draft: Path = render(tree, output="draft.docx", progress=print)
data: bytes = render_bytes(tree)
render(entry, profile=profile, skip_hooks={"test"})
render_bytes("main.md", config=root / "pyproject.toml", input="git::HEAD")
out: Path = publish(entry, output=draft, progress=print, keep_intermediate=True)
plan = inspect_pipeline(entry, explain="Para", final=True, profile=profile)
steps: list[str] = plan["coverage"]["executed"]
stage: Literal["post-parse", "final"] = plan["ast_stage"]
extensions = inspect_extensions("renderer", name="section", lang="zh")
config: str | None = extensions["config"]

def review(ctx: PrePublishContext) -> bytes:
    ctx.render_bytes(input=entry)  # type: ignore[arg-type]
    ctx.render_bytes(role=5)  # type: ignore[arg-type]
    return ctx.render_bytes(input="git::HEAD", profile=profile, role="baseline")

init_workspace(".", starter="unknown")  # type: ignore[arg-type]
WorkspaceEngine(root, 3)  # type: ignore[arg-type]
publish(tree)  # type: ignore[arg-type]
publish(entry, keep_intermediate="false")  # type: ignore[arg-type]
publish(entry, output=42)  # type: ignore[arg-type]
wrong: str = publish(entry)  # type: ignore[assignment]
render(tree, profile="draft")  # type: ignore[call-overload]
render_bytes(tree, input="git::HEAD")  # type: ignore[call-overload]
parse(entry, overrides="title=x")  # type: ignore[arg-type]
parse(entry, progress=1)  # type: ignore[arg-type]
parse(entry, skip_hooks=[1])  # type: ignore[list-item]
inspect_pipeline(entry, final="yes")  # type: ignore[arg-type]
inspect_extensions("unknown")  # type: ignore[arg-type]
inspect_extensions("hooks", lang="de")  # type: ignore[arg-type]
plan["coverage"]["unknown"]  # type: ignore[typeddict-item]
extensions["bad"]  # type: ignore[typeddict-item]
"""})

    def test_plugin_type_checks_outside_the_checkout(self):
        # --strict includes --warn-unused-ignores. Each suppression must be needed,
        # so silently widening an option or a decorated handler to Any fails this test.
        plugin = """
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from docx.table import Table
from typeast import (
    CliOption, LayoutContext, LayoutTarget, ParserContext, PostParseContext, PostRenderContext,
    BuildInput, PreParseContext, PrePublishContext, PreRenderContext, Template, input_provider,
    RenderEngine, RenderPipeline, SourceMatch, SourceView, StyleSet, StyleSpec, TransformContext, WriteContext,
    hook, nodes, pandoc, parser, renderer, toolkit,
)
from typeast.builtins import assemble, compare_docx, composable_markdown, parse_markdown
from typeast.workspace import AppliedWordLayout, WorkspaceEngine


@input_provider("edition")
@contextmanager
def edition(host: BuildInput, selector: str | None) -> Iterator[BuildInput]:
    yield host.relocate(host.root / (selector or "draft"))


@hook.pre_publish("compare")
def compare(ctx: PrePublishContext) -> bytes:
    host: BuildInput = ctx.input.original
    host.pin(1234)  # type: ignore[arg-type]
    return ctx.render_bytes(input="edition::previous")


def install(engine: WorkspaceEngine) -> None:
    engine.register(edition, compare)
    engine.register(42)  # type: ignore[arg-type]


layout_bytes: bytes = AppliedWordLayout(b"data").data
heading = StyleSpec("heading", kind="paragraph")
styles = StyleSet("study", (heading,))


@renderer.transform("Div.chapter", styles=[styles], cli={"--level": CliOption("level", type=int)})
def open_chapter(ctx: TransformContext) -> None:
    ctx.section.mark(page_break="before", exclusive=True)
    ctx.section.export("label", ctx.path.stem)
    ctx.section.export({"number": 1})
    ctx.local["heading"] = heading.wrap(ctx.node["c"][1])
    ctx.local["attribute"] = heading.attribute()
    ctx.local["definition"] = heading.definition()
    ctx.local["metadata"] = heading.to_metadata()
    if ctx.root.matches(":root"):
        ctx.state["chapters"] = len(ctx.root.select("Div.chapter"))
    ctx.defer(lambda: ctx.report.update(done=True))
    ctx.section.mark(page_break="both")  # type: ignore[arg-type]
    def needs_argument(required: str) -> None:
        pass
    ctx.defer(needs_argument)  # type: ignore[arg-type]


class Rules:
    @renderer.transform("Div.chapter", when="leave")
    def close_chapter(self, ctx: TransformContext) -> None:
        ctx.local["count"] = len(ctx.select("Table"))
        ctx.root.state["path"] = ctx.path
        parent = ctx.closest("Div.book")
        if parent is not None:
            parent.state["label"] = ctx.meta.param("label", ctx.path.stem)
            book = parent.closest("Div.book")
            if book is not None:
                book.state["last"] = ctx.path


@renderer.write("Table")
def table(ctx: WriteContext) -> None:
    block = ctx.native
    if isinstance(block, Table):
        block.autofit = False


@renderer.layout("Div.chapter", writes=[LayoutTarget.HEADER, "custom.target"])
def apply(ctx: LayoutContext) -> None:
    ctx.section.header.is_linked_to_previous = False
    ctx.report["label"] = ctx.exports.get("label")


@hook.pre_parse("before")
def before(ctx: PreParseContext) -> Template:
    ctx.resources.add("data.csv")
    return ctx.template


@parser("one")
def parse_one(ctx: ParserContext) -> dict[str, object]:
    ctx.resources.add(Path("data.csv"), relative_to=ctx.template.path)
    ctx.resources.add(1)  # type: ignore[arg-type]
    ctx.document(blocks=[], meta={"title": {"t": "MetaString", "c": "Example"}})
    ctx.document(blocks=42)  # type: ignore[arg-type]
    return ctx.parse(ctx.load_template("part.md"))


@hook.post_parse("after")
def after(ctx: PostParseContext) -> None:
    for source in ctx.sources:
        ctx.resources.add("data.csv", relative_to=source.source_path)
    view: SourceView = ctx.view
    for hit in view.select("Div.catalog"):
        ctx.resources.add("data.csv", relative_to=hit.path, field="data")
    ctx.resources.add("data.csv", relative_to=42)  # type: ignore[arg-type]
    ctx.resources.add("data.csv", field=42)  # type: ignore[arg-type]


@hook.pre_render("images")
def images(ctx: PreRenderContext) -> None:
    for hit in ctx.view.select("Image"):
        owner: SourceMatch | None = hit.closest("Div.chapter")
    ctx.resources.add("late.csv")  # type: ignore[attr-defined]
    ctx.advance("Images", 0, len(ctx.select("Image")), path=Path("part.md"))


@hook.post_render("measure")
def measure(ctx: PostRenderContext) -> None:
    ctx.report["bytes"] = len(ctx.data)


def check(ctx: TransformContext, hit: SourceMatch) -> None:
    rules = Rules()
    pipeline: RenderPipeline = RenderEngine(
        open_chapter, rules.close_chapter, table, apply, parse_one, images, measure,
    )
    list(nodes(pipeline.parse(ctx.path), "Table"))
    output: bytes = pandoc(["-t", "json", ctx.path], ctx.path.parent, fail_on_warnings=True)
    pandoc(["-t", "plain"], ".", output)
    pandoc([], ".", "text")  # type: ignore[arg-type]
    fields = toolkit.mapping(toolkit.from_meta(toolkit.to_meta({"title": "Introduction"})), "fields")
    title: str = toolkit.text(toolkit.merge_metadata(fields, {})["title"], "title", nonempty=True)
    items: list[object] = toolkit.list([], "tags")
    draft: bool = toolkit.bool(True, "draft")
    preview: str = toolkit.plain(ctx.node)
    target: str = toolkit.image_target(toolkit.resource_path(ctx.path, "logo.png"))
    toolkit.text(title, "title", nonempty="yes")  # type: ignore[arg-type]
    toolkit.image_target("image.png")  # type: ignore[arg-type]
    toolkit.metadata_bool(True, "draft")  # type: ignore[attr-defined]
    RenderPipeline(composable_markdown)
    rules.close_chapter(ctx)
    hit.meta_for("transform", "open_chapter")
    ancestor: SourceMatch | None = hit.closest("Div.chapter")
    if ancestor is not None:
        ancestor.meta_for("transform", "open_chapter")
    hit.closest(1)  # type: ignore[arg-type]
    renderer.transform("Div", when="exit")  # type: ignore[arg-type]
    renderer.writer("Table")  # type: ignore[attr-defined]
    hook.transform("Div")  # type: ignore[attr-defined]
    measure(ctx)  # type: ignore[arg-type]
    rules.close_chapter("wrong")  # type: ignore[arg-type]
    hit.meta_for("typo", "open_chapter")  # type: ignore[arg-type]
    StyleSpec("caption", kind="inline")  # type: ignore[arg-type]
    compare_docx(b"", b"", deletions="hide")  # type: ignore[arg-type]
"""
        self.check_types({'plugin.py': plugin})

    def test_typed_examples_in_the_bilingual_site_and_offline_help(self):
        docs = Path(__file__).resolve().parents[1] / 'docs'
        samples = {}

        def add_examples(language, topic, page):
            snippets = re.findall(r'^```python\n(.+?)^```$', page, re.M | re.S)
            typed = [example for example in snippets if 'ctx: ' in example]
            self.assertTrue(typed, (language, topic))
            for i, example in enumerate(typed):
                samples[f"{language}_{Path(topic).name.replace('-', '_')}_{i}.py"] = example

        for lang, suffix in (('en', ''), ('zh', '.zh-CN')):
            for topic in ('section', 'layout', 'running-title', 'compose', 'blank-compact'):
                page = files('typeast').joinpath('docs').joinpath(f'{topic}{suffix}.md').read_text(encoding='utf8')
                add_examples(lang, topic, page)
            # The standalone documentation site is intentionally absent from the sdist.
            if (docs / 'extending').is_dir():
                base = docs / ('zh-CN' if suffix else '')
                for topic in ('reference/python-api', 'extending/lifecycle-and-hooks', 'extending/renderer'):
                    page = (base / (topic + '.md')).read_text(encoding='utf8')
                    add_examples(lang, topic, page)
        self.check_types(samples)

    def check_types(self, samples):
        with TemporaryDirectory() as folder:
            for name, source in samples.items():
                (Path(folder) / name).write_text(source, encoding='utf8')
            env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'MYPYPATH', 'MYPY_CACHE_DIR'}}
            result = subprocess.run(
                [sys.executable, '-I', '-m', 'mypy', '--strict', '--no-incremental', *samples],
                cwd=folder, env=env, timeout=90, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
