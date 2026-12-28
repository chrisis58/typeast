"""Public rendering contracts and the default engine."""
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
from .markdown_reader import FRONT_MATTER, PANDOC_FORMAT, Template, nodes, pandoc, pandoc_executable, parse_markdown
from .pipeline import ParserContext, PostParseContext, PreParseContext, PreRenderContext, RenderPipeline
from .source_parameters import read_source_parameters
from .postpublish import PostPublishContext, PostPublishResult
from .rules import TransformContext, WriteContext
from .selectors import select
from .resources import image_target, resource_path
from .styles import StyleSet, StyleSpec


class RenderEngine(RenderPipeline):
    """Assemble the default rendering extensions and caller-supplied handlers."""

    def __init__(self, *handlers, progress=None):
        from ..builtins import RENDER_EXTENSIONS, composable_markdown

        super().__init__(progress=progress, default_parser=composable_markdown.__typeast_parser__.name)
        with self.plugin('typeast.builtins', -1):
            self.register(*RENDER_EXTENSIONS)
        self.register(*handlers)
