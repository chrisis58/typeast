"""Export the canonical expanded Markdown for review or replay."""
from pathlib import Path

from .bindings import dump_params, source_name
from .pipeline import markdown_bytes, relative_target


def expanded_markdown(source, directory, *, engine=None):
    from . import RenderEngine

    source = Path(source).resolve()
    directory = Path(directory).resolve()
    tree = (engine or RenderEngine())._export_tree(source, directory, markdown=True)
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
