"""Default single-source Pandoc reader."""
from typeast.engine import parse_markdown, parser


@parser("markdown", summary="Parse a Markdown template with Pandoc.", docs="typeast::docs/markdown.md")
def markdown(ctx):
    return parse_markdown(ctx.template.body, ctx.template.path.parent)
