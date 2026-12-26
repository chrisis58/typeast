"""Write the parser output as an ordinary Markdown source file."""
import json
from pathlib import Path
import re
from uuid import uuid4

from .bindings import dump_params, source_name
from .pipeline import PANDOC_FORMAT, pandoc, relative_target


def markdown_bytes(tree, directory):
    """Keep literal punctuation that the smart Markdown writer would reinterpret."""
    prefix = 'quotation' + uuid4().hex
    tokens = {char: prefix + str(index) + 'end' for index, char in enumerate('‘’“”')}

    def protect(value):
        if isinstance(value, list):
            return [protect(item) for item in value]
        if not isinstance(value, dict):
            return value
        kind = value.get('t')
        if kind == 'Str':
            # A standalone em dash becomes "---", a rule or table separator
            # on the next read. Keep the original glyph and column width.
            if re.fullmatch('[–—]+', value['c']):
                return {'t': 'RawInline', 'c': ['markdown', value['c']]}
            return dict(value, c=value['c'].translate(str.maketrans(tokens)))
        return {key: protect(item) for key, item in value.items()}

    options = ['-f', 'json', '-t', PANDOC_FORMAT, '--wrap=preserve']
    data = pandoc(options, directory, json.dumps(protect(tree)).encode())
    for char, token in tokens.items():
        data = data.replace(token.encode(), char.encode())
    return data


def expanded_markdown(source, directory, *, engine=None, overrides=None, profile=None):
    """Export Markdown after source preprocessing and parsing, before any AST hook."""
    from . import RenderEngine

    source = Path(source).resolve()
    directory = Path(directory).resolve()
    engine = engine or RenderEngine()
    root, tree = engine._parser_output(source, directory, overrides=overrides, profile=profile)
    engine._scan(root, tree, resources='save')
    meta = tree['meta']
    for key in ("bibliography", "csl", "citation-abbreviations"):
        value = meta.get(key)
        if value:
            paths = value if isinstance(value, list) else [value]
            values = [relative_target(p, source.parent, directory) for p in paths]
            meta[key] = values if isinstance(value, list) else values[0]
    docx = meta.get("docx", {})
    if isinstance(docx.get("reference-doc"), str):
        docx["reference-doc"] = source_name((source.parent / docx["reference-doc"]).resolve(), directory)
    header = f"---\n{dump_params(meta)}\n---\n\n".encode()
    return header + markdown_bytes(dict(tree, meta={}), directory)
