"""Public rendering contracts and the default engine."""
from pathlib import Path

from .diagnostics import DiagnosticError
from .docx_hooks import PostRenderContext, PrePublishContext
from .docx_writer import render_docx
from .execution import ProgressEvent
from .extensions import (
    Hook, LayoutTarget, Rule, input_provider,
    layout, parser, post_parse, post_publish, post_render, pre_parse, pre_publish, pre_render,
    transform, write,
)
from .inputs import BuildInput
from .layouts import LayoutContext
from .metadata import parse_yaml_metadata, plain
from .options import CliOption
from .parameters import Metadata
from .pandoc_io import nodes, pandoc, pandoc_executable
from .template import FRONT_MATTER, Template
from .pipeline import ParserContext, PostParseContext, PreParseContext, PreRenderContext, RenderPipeline
from .source_parameters import ParameterLoader as _ParameterLoader, SourceMatch, SourceView
from .postpublish import PostPublishContext, PostPublishResult
from .rules import TransformContext, WriteContext
from .selectors import select
from .resources import image_target, resource_path
from .styles import StyleSet, StyleSpec


def parse_markdown(text, directory, *, fail_on_warnings=True):
    """Read one Markdown fragment using the built-in parser, without assembly."""
    from ..builtins import parse_markdown as read

    return read(text, directory, fail_on_warnings=fail_on_warnings)


def read_source(source: str | Path | Template, tree: dict | None = None, *,
                engine=None, profile=None, overrides=None) -> SourceView:
    """Read one source for scoped queries without composition or build callbacks.

    Supply a Pandoc document to reuse it without starting Pandoc. Otherwise
    the built-in Markdown reader parses the body once. Treat the returned
    tree and its nodes as read-only while using the view.
    """
    loader = engine._parameter_loader() if engine is not None else _ParameterLoader()
    return loader.read(source, tree, read_body=parse_markdown, profile=profile, overrides=overrides)


def read_source_parameters(source: str | Path | Template, tree: dict | None = None, *,
                           engine=None, profile=None, overrides=None) -> tuple[tuple[Path, dict], ...]:
    """Return the entry and local declarations from read_source() in document order."""
    return read_source(source, tree, engine=engine, profile=profile, overrides=overrides).parameters


class RenderEngine(RenderPipeline):
    """Assemble the default rendering extensions and caller-supplied handlers."""

    def __init__(self, *handlers, progress=None):
        from ..builtins import RENDER_EXTENSIONS, composable_markdown

        super().__init__(progress=progress, default_parser=composable_markdown.__typeast_parser__.name)
        with self.plugin('typeast.builtins', -1):
            self.register(*RENDER_EXTENSIONS)
        self.register(*handlers)
