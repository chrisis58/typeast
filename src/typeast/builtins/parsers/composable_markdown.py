"""Composable Markdown discovers the reference graph and assembles the document."""
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from typeast import ParserContext, Template, parser

from .assembly import Assembly
from .composition import COMPOSABLE_MARKDOWN, CompositionGraph, references
from .markdown_reader import parse_markdown


@parser(COMPOSABLE_MARKDOWN, summary="Parse Markdown and compose linked templates with Pandoc.",
        docs="typeast::docs/composable-markdown.md")
def composable_markdown(ctx: ParserContext) -> dict[str, Any]:
    template = ctx.template
    tree = None
    if '.compose' in template.body:
        refs, tree = references(template)
        if refs:
            graph = CompositionGraph(ctx).discover(refs)
            return Assembly(ctx).read(graph, include_entry=True)
    if tree is None:
        tree = parse_markdown(template.body, template.path.parent)
    ctx._session.observe(tree)
    return tree


def assemble(ctx: ParserContext, children: Iterable[str | Path | Template]) -> dict[str, Any]:
    """Use the joint reader with paths or generated Template objects from a plugin."""
    graph = CompositionGraph(ctx).discover(children)
    return Assembly(ctx).read(graph)
