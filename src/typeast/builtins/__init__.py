"""Public helpers for composable Markdown and DOCX comparison."""
from typing import Literal

from .parsers.composable_markdown import assemble, composable_markdown
from .parsers.markdown_reader import parse_markdown

__all__ = ["assemble", "compare_docx", "composable_markdown", "parse_markdown"]


def compare_docx(baseline: bytes, target: bytes, *, base_label: str = 'baseline',
                 deletions: Literal['comments', 'strike'] = 'comments') -> tuple[bytes, dict[str, int]]:
    """Return (annotated target bytes, counts). Neither input is mutated."""
    if deletions not in {'comments', 'strike'}:
        raise ValueError('deletions must be comments or strike')
    from .hooks.docx_diff import _compare_docx

    return _compare_docx(baseline, target, base_label=base_label, deletions=deletions)
