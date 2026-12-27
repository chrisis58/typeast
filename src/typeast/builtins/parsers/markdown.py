"""The Markdown parser owns composition, including graph discovery and assembly."""
from typeast.engine import parse_markdown, parser

from .assembly import Assembly
from .composition import CompositionGraph, references


@parser("markdown", summary="Parse Markdown and compose linked templates with Pandoc.",
        docs="typeast::docs/markdown-parser.md")
def markdown(ctx):
    template = ctx.template
    if '.compose' in template.body:
        refs, tree = references(template)
        if tree is not None:
            return tree
        if refs:
            graph = CompositionGraph(ctx).discover(refs)
            return Assembly(ctx).read(graph, include_entry=True)
    return parse_markdown(template.body, template.path.parent)


def assemble(ctx, children):
    """Use the joint reader with paths or generated Template objects from a plugin."""
    graph = CompositionGraph(ctx).discover(children)
    return Assembly(ctx).read(graph)
