"""Public API for Typeast plugins and standalone rendering."""
from typing import TYPE_CHECKING as _TYPE_CHECKING

from ._api import RenderEngine, hook, read_source, render_docx, renderer, toolkit
from .engine.diagnostics import DiagnosticError
from .engine.docx_hooks import PostRenderContext
from .engine.execution import ProgressEvent
from .engine.extensions import LayoutTarget, parser
from .engine.layouts import LayoutContext
from .engine.options import CliOption
from .engine.parameters import Metadata
from .engine.pandoc_io import nodes, pandoc
from .engine.pipeline import ParserContext, PostParseContext, PreParseContext, PreRenderContext, RenderPipeline
from .engine.postpublish import PostPublishContext, PostPublishResult
from .engine.rules import TransformContext, WriteContext
from .engine.selectors import select
from .engine.source_parameters import LoadedSource, ParameterLoader, SourceMatch, SourceView
from .engine.styles import StyleSet, StyleSpec
from .engine.template import Template

# Standalone rendering must work without loading the workspace package.
if _TYPE_CHECKING:
    from .workspace._contracts import BuildInput, PrePublishContext, input_provider
else:
    def __dir__() -> list[str]:
        return sorted(set(globals()).union(__all__))

    def __getattr__(name: str):
        if name in {'BuildInput', 'PrePublishContext', 'input_provider'}:
            from .workspace import _contracts
            return getattr(_contracts, name)
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


__all__ = [
    "BuildInput", "CliOption", "DiagnosticError", "LayoutContext", "LayoutTarget", "LoadedSource", "Metadata",
    "ParameterLoader", "ParserContext", "PostParseContext", "PostPublishContext", "PostPublishResult",
    "PostRenderContext", "PreParseContext", "PrePublishContext", "PreRenderContext", "ProgressEvent",
    "RenderEngine", "RenderPipeline", "SourceMatch", "SourceView", "StyleSet", "StyleSpec", "Template",
    "TransformContext", "WriteContext", "hook", "input_provider", "nodes", "pandoc", "parser", "read_source",
    "render_docx", "renderer", "select", "toolkit",
]
