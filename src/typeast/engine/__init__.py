"""Public rendering contracts and the default engine."""
from .diagnostics import DiagnosticError
from .docx_hooks import PostRenderContext, PrePublishContext
from .docx_writer import render_docx
from .execution import ProgressEvent
from .extensions import (
    Hook, Layout, LayoutTarget, Renderer, RendererResult, TemplateAlias, input_provider,
    layout, parser, post_parse, post_publish, post_render, pre_parse, pre_publish, pre_render,
    renderer, template_alias,
)
from .inputs import BuildInput
from .layouts import LayoutContext
from .markdown import expanded_markdown
from .metadata import parse_yaml_metadata, plain
from .options import CliOption
from .parameters import Metadata
from .pipeline import (
    FRONT_MATTER, PANDOC_FORMAT, ParserContext, PostParseContext, PreParseContext, PreRenderContext,
    RenderPipeline, RendererContext, Template, edit_bindings, nodes, pandoc,
    pandoc_executable, parse_markdown,
)
from .postpublish import PostPublishContext, PostPublishResult
from .resources import image_target, resource_path
from .styles import StyleSet, StyleSpec


class RenderEngine(RenderPipeline):
    """Assemble the default rendering extensions and caller-supplied handlers."""

    def __init__(self, *handlers, progress=None):
        from ..builtins import RENDER_EXTENSIONS, markdown, render_markdown
        from ..builtins.layouts import PageDefaults

        self._docx_defaults = PageDefaults

        super().__init__(*RENDER_EXTENSIONS, *handlers, progress=progress,
                         default_parser=markdown.__typeast_parser__.name,
                         default_renderer=render_markdown.__typeast_renderer__.name)
