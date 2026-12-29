"""Default extensions. Registration does not schedule an action."""
from .hooks.blank_compact import blank_compact
from .parsers import assemble as assemble, composable_markdown, parse_markdown as parse_markdown
from .git_input import git_input
from .hooks.git_review import git_review
from .hooks.numbered_references import numbered_references
from .hooks.post_publish import export_pdf, open_published_output
from .hooks.pre_publish import close_published_output, word_update
from .hooks.svg_rasterize import svg_rasterize
from .layouts import page_defaults, page_layout, validate_page_defaults
from .rules import running_header, keep_together, section, table_header


RENDER_EXTENSIONS = (composable_markdown, running_header, section, keep_together, table_header,
                     page_defaults, page_layout, blank_compact,
                     numbered_references, svg_rasterize)
WORKSPACE_EXTENSIONS = (git_input, git_review, word_update, close_published_output, export_pdf, open_published_output)


def register_render_extensions(engine):
    engine.register(*RENDER_EXTENSIONS)
    engine.register_parameter_check(validate_page_defaults, root_layout=page_defaults)
