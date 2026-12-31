"""Load a source and its optional YAML parameters before selecting any parser."""
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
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


def pop_parser(params, path, fallback=None):
    """Keep parser selection separate from document fields at every layer."""
    if 'parser' not in params and fallback is None:
        return None
    parser = params.pop('parser', fallback)
    if not isinstance(parser, str) or not parser.strip():
        raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
    return parser


@dataclass
class Template:
    path: Path
    params: dict  # YAML values, excluding the parser field
    body: str
    parser: str | None = None
    identifier: str | None = None
    # Template.load expands includes. Keep the original mapping for a subsequent
    # ParameterLoader.load(template) without rereading the file or its includes.
    _declared: dict | None = field(default=None, kw_only=True, repr=False, compare=False)

    @classmethod
    def load(cls, path: Path, *, packages: Mapping | None = None) -> "Template":
        text = path.read_text(encoding="utf-8-sig")
        header = FRONT_MATTER.match(text)
        declared = {}
        if header and _is_frontmatter(header['yaml']):
            offset = text.count('\n', 0, header.start('yaml'))
            declared = yaml_mapping(header['yaml'], path, line_offset=offset)
            text = text[header.end():]
        return cls._from_declared(path, declared, text, packages)

    @classmethod
    def _from_declared(cls, path, declared, body, packages, identifier=None):
        params = resolve_metadata_includes(declared, path, packages=packages) if declared else {}
        classes(params, path)
        parser = pop_parser(params, path)
        return cls(path, params, body, parser, identifier, _declared=declared)

    def _snapshot(self, path, packages):
        if self._declared is not None:
            # A file-backed template has already resolved all of its includes.
            return replace(self, path=path, params=deepcopy(self.params), _declared=deepcopy(self._declared))
        declared = deepcopy(self.params)
        if self.parser is not None:
            declared.setdefault('parser', self.parser)
        return self._from_declared(path, declared, self.body, packages, self.identifier)
