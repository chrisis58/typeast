"""Default extensions. Registration does not schedule an action."""
from .hooks.blank_compact import blank_compact
from .parsers import assemble, composable_markdown, compose_templates, markdown, template_paths
from .hooks.git_review import git_review
from .hooks.post_publish import export_pdf, open_published_output
from .hooks.pre_publish import close_published_output, word_update
from .hooks.svg_rasterize import svg_rasterize
from .layouts import page_layout
from .renderers import render_markdown


RENDER_EXTENSIONS = (markdown, composable_markdown, render_markdown, page_layout, blank_compact, svg_rasterize)
WORKSPACE_EXTENSIONS = (git_review, word_update, close_published_output, export_pdf, open_published_output)
