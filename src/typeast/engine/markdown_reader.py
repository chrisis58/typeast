"""Pandoc Markdown input and source templates, independent of rendering."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess

from .diagnostics import DiagnosticError
from .html_blocks import normalize_col_tags, normalize_html_blocks
from .html_images import normalize_html_images
from .metadata import resolve_metadata_includes, yaml_mapping
from .sources import classes


PANDOC_FORMAT = "markdown+fenced_divs"
FRONT_MATTER = re.compile(r"\A(?:[ \t]*\n)*---[ \t]*\n(?P<yaml>.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.M | re.S)


def pandoc_executable():
    """Resolve the same executable for every frontend without mutating PATH."""
    import pypandoc

    try:
        candidate = pypandoc.get_pandoc_path()
    except OSError as error:
        raise DiagnosticError("pandoc_unavailable", str(error),
                              hint="Install pypandoc-binary or configure PYPANDOC_PANDOC.") from error
    return str(Path(shutil.which(candidate) or candidate).resolve())


def _run_pandoc(args, source_dir, data=None, *, fail_on_warnings=True):
    flags = ["--fail-if-warnings"] if fail_on_warnings else []
    process = subprocess.run(
        [pandoc_executable(), *flags, *args], input=data, cwd=source_dir,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if process.returncode:
        raise ValueError(process.stderr.decode("utf-8", errors="replace").strip())
    return process


def pandoc(args, source_dir, data=None, *, fail_on_warnings=True):
    return _run_pandoc(args, source_dir, data, fail_on_warnings=fail_on_warnings).stdout


def decode_markdown(data, directory):
    """Decode a Pandoc document, skipping whole-tree rewrites it cannot need."""
    kinds = set()

    def record(node):
        kind = node.get('t')
        if isinstance(kind, str):
            kinds.add(kind)
        return node

    tree = json.loads(data, object_hook=record)
    if 'RawBlock' in kinds:
        tree = normalize_html_blocks(tree, directory, pandoc)
    # Raw HTML can produce images. Native images can also set data-docx-width.
    if kinds.intersection(('RawBlock', 'RawInline', 'Image')):
        tree = normalize_html_images(tree)
    return tree


def read_markdown(text, directory, *, fail_on_warnings=True):
    """Keep reader diagnostics so a speculative read can be reused when clean."""
    process = _run_pandoc(["-f", PANDOC_FORMAT, "-t", "json"], directory, normalize_col_tags(text).encode(),
                          fail_on_warnings=fail_on_warnings)
    return decode_markdown(process.stdout, directory), process.stderr


def parse_markdown(text, directory, *, fail_on_warnings=True):
    tree, _ = read_markdown(text, directory, fail_on_warnings=fail_on_warnings)
    return tree


def nodes(value, kind):
    """Yield each matching Pandoc payload in document order, or None for a tag without c."""
    if isinstance(value, dict):
        if value.get("t") == kind:
            yield value.get("c")
        # Metadata maps have arbitrary keys. Only containers can hold more nodes.
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return
    for child in children:
        if isinstance(child, (dict, list)):
            yield from nodes(child, kind)


@dataclass
class Template:
    path: Path
    params: dict  # YAML values, excluding the parser field
    body: str
    parser: str | None = None
    identifier: str | None = None

    @classmethod
    def load(cls, path, *, packages=None):
        text = path.read_text(encoding="utf-8-sig")
        header = FRONT_MATTER.match(text)
        meta = {}
        if header:
            raw = header.group('yaml')
            # A thematic break followed by ordinary prose is still Markdown.
            if ':' not in raw and parse_markdown(header[0], path.parent)['blocks']:
                header = None
            else:
                meta = resolve_metadata_includes(yaml_mapping(raw, path), path, packages=packages)
        classes(meta, path)
        if 'parser' in meta and (not isinstance(meta['parser'], str) or not meta['parser'].strip()):
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
        parser = meta.pop('parser', None)
        return cls(path, meta, text[header.end():] if header else text, parser=parser)
