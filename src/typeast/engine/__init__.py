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
from .source_parameters import LoadedSource, ParameterLoader, SourceMatch, SourceView
from .postpublish import PostPublishContext, PostPublishResult
from .rules import TransformContext, WriteContext
from .selectors import select
from .resources import image_target, resource_path
from .styles import StyleSet, StyleSpec


def parse_markdown(text, directory, *, fail_on_warnings=True):
    """Read one Markdown fragment using the built-in parser, without assembly."""
    from ..builtins import parse_markdown as read

    return read(text, directory, fail_on_warnings=fail_on_warnings)


def read_source(source: str | Path | Template | LoadedSource, tree: dict | None = None, *,
                engine=None, profile=None, overrides=None) -> SourceView:
    """Read one source for scoped queries without composition or build callbacks.

    A LoadedSource already has its configuration. Supply a Pandoc document to
    skip body parsing too. Treat the tree as read-only while using the view.
    """
    if isinstance(source, LoadedSource):
        if engine is not None or profile is not None or overrides is not None:
            raise DiagnosticError('invalid_source', 'A LoadedSource already has resolved parameters.',
                                  path=source.path, field='source',
                                  hint='Set engine, profile or overrides when loading the source.')
    else:
        loader = engine.parameter_loader if engine is not None else ParameterLoader()
        source = loader.load(source, profile=profile, overrides=overrides)
    return SourceView._read(source, tree, parse_markdown)


class RenderEngine(RenderPipeline):
    """Assemble the default rendering extensions and caller-supplied handlers."""

    def __init__(self, *handlers, progress=None, parameter_loader: ParameterLoader | None = None):
        from ..builtins import composable_markdown, register_render_extensions

        super().__init__(progress=progress, default_parser=composable_markdown.__typeast_parser__.name,
                         parameter_loader=parameter_loader)
        with self.plugin('typeast.builtins', -1):
            register_render_extensions(self)
        self.register(*handlers)
