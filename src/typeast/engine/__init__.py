"""Public rendering contracts and the default engine."""
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

# Explicit re-exports keep the engine API visible to strict type checkers.
from .diagnostics import DiagnosticError as DiagnosticError
from .docx_hooks import PostRenderContext as PostRenderContext, PrePublishContext as PrePublishContext
from .docx_writer import render_docx as render_docx
from .execution import ProgressEvent as ProgressEvent
from .extensions import (
    Hook as Hook, LayoutTarget as LayoutTarget, Rule as Rule, input_provider as input_provider,
    layout as layout, parser as parser, post_parse as post_parse, post_publish as post_publish,
    post_render as post_render, pre_parse as pre_parse, pre_publish as pre_publish,
    pre_render as pre_render, transform as transform, write as write,
)
from .inputs import BuildInput as BuildInput
from .layouts import LayoutContext as LayoutContext
from .metadata import ProfileSelector, parse_yaml_metadata as parse_yaml_metadata, plain as plain
from .options import CliOption as CliOption
from .parameters import Metadata as Metadata
from .pandoc_io import nodes as nodes, pandoc as pandoc, pandoc_executable as pandoc_executable
from .template import FRONT_MATTER as FRONT_MATTER, Template as Template
from .pipeline import (
    ParserContext as ParserContext, PostParseContext as PostParseContext,
    PreParseContext as PreParseContext, PreRenderContext as PreRenderContext,
    RenderPipeline as RenderPipeline,
)
from .source_parameters import (
    LoadedSource as LoadedSource, ParameterLoader as ParameterLoader, SourceMatch as SourceMatch,
    SourceView as SourceView,
)
from .postpublish import PostPublishContext as PostPublishContext, PostPublishResult as PostPublishResult
from .rules import TransformContext as TransformContext, WriteContext as WriteContext
from .selectors import select as select
from .resources import image_target as image_target, resource_path as resource_path
from .styles import StyleSet as StyleSet, StyleSpec as StyleSpec


def parse_markdown(text: str, directory: str | Path, *, fail_on_warnings: bool = True) -> dict[str, Any]:
    """Read one Markdown fragment using the built-in parser, without assembly."""
    from ..builtins import parse_markdown as read

    return read(text, directory, fail_on_warnings=fail_on_warnings)


def read_source(source: str | Path | Template | LoadedSource, tree: dict | None = None, *,
                engine: RenderPipeline | None = None, profile: str | ProfileSelector | None = None,
                overrides: Mapping | None = None) -> SourceView:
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

    def __init__(self, *handlers: Callable[..., Any] | StyleSet, progress: Callable[[str], object] | None = None,
                 parameter_loader: ParameterLoader | None = None) -> None:
        from ..builtins import composable_markdown, register_render_extensions

        super().__init__(progress=progress, default_parser=getattr(composable_markdown, '__typeast_parser__').name,
                         parameter_loader=parameter_loader)
        with self.plugin('typeast.builtins', -1):
            register_render_extensions(self)
        self.register(*handlers)
