"""Default declarations for standalone rendering and workspace publication."""
from typeast import RenderPipeline

from . import composable_markdown
from .hooks.blank_compact import blank_compact
from .hooks.numbered_references import numbered_references
from .hooks.svg_rasterize import svg_rasterize
from .parsers.composition import COMPOSABLE_MARKDOWN as DEFAULT_PARSER
from .renderer import (keep_together, page_defaults, page_layout, running_header, section,
                       table_header, validate_page_defaults)


def register_render_extensions(engine: RenderPipeline) -> None:
    engine.register(composable_markdown, running_header, section, keep_together, table_header,
                    page_defaults, page_layout, blank_compact, numbered_references, svg_rasterize)
    engine.register_parameter_check(validate_page_defaults, root_layout=page_defaults)


def default_input():
    from .filesystem import filesystem
    return filesystem


def workspace_extensions():
    """Only a workspace needs input providers and publication actions."""
    from .git_input import git_input
    from .hooks.git_review import git_review
    from .hooks.post_publish import export_pdf, open_published_output
    from .hooks.pre_publish import close_published_output, word_update

    return (default_input(), git_input, git_review, word_update, close_published_output,
            export_pdf, open_published_output)
