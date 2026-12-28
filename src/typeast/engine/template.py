"""Load a source and its optional YAML parameters before selecting any parser."""
from dataclasses import dataclass
from pathlib import Path
import re

from .diagnostics import DiagnosticError
from .metadata import resolve_metadata_includes, yaml_mapping
from .sources import classes


FRONT_MATTER = re.compile(r"\A(?:[ \t]*\n)*---[ \t]*\n(?P<yaml>.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.M | re.S)


def _is_frontmatter(raw):
    """Reserve adjacent delimiters for an empty header and mapping syntax for YAML."""
    if not raw:
        return True
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        # Only the first data line can start a header. A colon in a URL,
        # a time or a run of colons is not a YAML key/value separator.
        return line.startswith(('{', '? ')) or re.search(r'(?<!:):(?:\s|$)', line) is not None
    return False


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
        if header and _is_frontmatter(header['yaml']):
            meta = resolve_metadata_includes(yaml_mapping(header['yaml'], path), path, packages=packages)
            text = text[header.end():]
        classes(meta, path)
        if 'parser' in meta and (not isinstance(meta['parser'], str) or not meta['parser'].strip()):
            raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
        parser = meta.pop('parser', None)
        return cls(path, meta, text, parser=parser)
