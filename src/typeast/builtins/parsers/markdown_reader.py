"""Pandoc Markdown dialect and HTML normalization for standalone and joint reads."""
import json
from pathlib import Path
from typing import Any

from typeast import pandoc
from typeast.engine.pandoc_io import run_pandoc

from .html_blocks import normalize_col_tags, normalize_html_blocks
from .html_images import normalize_html_images


PANDOC_FORMAT = "markdown+fenced_divs"


def decode_markdown(data, directory, *, sources=None):
    """Decode a Pandoc document, skipping whole-tree rewrites it cannot need."""
    kinds = set()

    def record(node):
        kind = node.get('t')
        if isinstance(kind, str):
            kinds.add(kind)
        return node

    tree = json.loads(data, object_hook=record)
    if 'RawBlock' in kinds:
        tree = normalize_html_blocks(tree, directory, pandoc, sources=sources)
    # Raw HTML can produce images. Native images can also set data-docx-width.
    if kinds.intersection(('RawBlock', 'RawInline', 'Image')):
        tree = normalize_html_images(tree)
    return tree


def _read(text, directory, *, fail_on_warnings):
    # A fragment can come from a restored hook with no manuscript directory.
    # Pandoc reads stdin and preserves relative targets for the assembled tree.
    args = ["-f", PANDOC_FORMAT, "-t", "json", f"--resource-path={directory}"]
    return run_pandoc(args, Path.cwd(), normalize_col_tags(text).encode(), fail_on_warnings=fail_on_warnings)


def read_metadata(text, directory):
    """The joint reader already checked and converted the body. Only recover local metadata."""
    process = _read(text, directory, fail_on_warnings=False)
    return json.loads(process.stdout)['meta']


def read_markdown(text, directory, *, fail_on_warnings=True):
    """Keep reader diagnostics so a speculative read can be reused when clean."""
    process = _read(text, directory, fail_on_warnings=fail_on_warnings)
    return decode_markdown(process.stdout, directory), process.stderr


def parse_markdown(text: str, directory: str | Path, *, fail_on_warnings: bool = True) -> dict[str, Any]:
    """Parse a Markdown/HTML fragment. Its resource directory need not exist."""
    tree, _ = read_markdown(text, directory, fail_on_warnings=fail_on_warnings)
    return tree
