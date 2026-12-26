"""Public rendering contracts and the default engine."""
from .execution import ProgressEvent
from .docx_hooks import PostRenderContext, PrePublishContext
from .layouts import LayoutContext
from .docx_writer import render_docx
from .markdown import expanded_markdown
from .extensions import (
    Hook, Layout, LayoutTarget, layout, Renderer, TemplateAlias, RendererResult, post_parse, post_publish, post_render, pre_parse,
    parser, pre_publish, pre_render, renderer, template_alias,
)
from .metadata import parse_yaml_metadata, plain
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
        from ..builtins import RENDER_EXTENSIONS
        from ..builtins.layouts import PageDefaults

        self._docx_defaults = PageDefaults

        super().__init__(*RENDER_EXTENSIONS, *handlers, progress=progress)
