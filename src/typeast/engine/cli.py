"""Expand Markdown or render an editable DOCX with Pandoc."""
import argparse
from pathlib import Path

from . import RenderEngine, expanded_markdown, render_docx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--extension", type=Path, action="append", default=[],
                        help="Python file or directory containing decorated extensions; repeatable")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() not in {".docx", ".md"} or output.exists():
        parser.error("Choose a new .docx or .md output file")
    try:
        engine = RenderEngine()
        engine.load_extensions(*args.extension)
        if output.suffix.lower() == ".md":
            data = expanded_markdown(args.source, output.parent, engine=engine)
        else:
            data = render_docx(args.source, engine=engine, output_dir=output.parent)
        with output.open("xb") as stream:
            stream.write(data)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
