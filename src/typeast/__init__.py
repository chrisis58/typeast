"""Public API for Typeast plugins and standalone rendering."""
from ._api import RenderEngine, read_source, render_docx
from .engine.diagnostics import DiagnosticError
from .engine.docx_hooks import PostRenderContext, PrePublishContext
from .engine.execution import ProgressEvent
from .engine.extensions import (
    LayoutTarget, input_provider, layout, parser, post_parse, post_publish, post_render,
    pre_parse, pre_publish, pre_render, transform, write,
)
from .engine.inputs import BuildInput
from .engine.layouts import LayoutContext
from .engine.metadata import (
    from_meta, merge_metadata, metadata_bool, metadata_list, metadata_mapping, metadata_text, plain, to_meta,
)
from .engine.options import CliOption
from .engine.parameters import Metadata
from .engine.pandoc_io import nodes
from .engine.pipeline import ParserContext, PostParseContext, PreParseContext, PreRenderContext, RenderPipeline
from .engine.postpublish import PostPublishContext, PostPublishResult
from .engine.resources import image_target, resource_path
from .engine.rules import TransformContext, WriteContext
from .engine.selectors import select
from .engine.source_parameters import LoadedSource, ParameterLoader, SourceMatch, SourceView
from .engine.styles import StyleSet, StyleSpec
from .engine.template import Template

__all__ = [
    "BuildInput", "CliOption", "DiagnosticError", "LayoutContext", "LayoutTarget", "LoadedSource", "Metadata",
    "ParameterLoader", "ParserContext", "PostParseContext", "PostPublishContext", "PostPublishResult",
    "PostRenderContext", "PreParseContext", "PrePublishContext", "PreRenderContext", "ProgressEvent",
    "RenderEngine", "RenderPipeline", "SourceMatch", "SourceView", "StyleSet", "StyleSpec", "Template",
    "TransformContext", "WriteContext", "from_meta", "image_target", "input_provider", "layout", "merge_metadata",
    "metadata_bool", "metadata_list", "metadata_mapping", "metadata_text", "nodes", "parser", "plain",
    "post_parse", "post_publish", "post_render", "pre_parse", "pre_publish", "pre_render", "read_source",
    "render_docx", "resource_path", "select", "to_meta", "transform", "write",
]
