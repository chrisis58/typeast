"""Expand Markdown or render an editable DOCX with Pandoc."""
import argparse
from pathlib import Path

from . import RenderEngine, expanded_markdown, render_docx
from .metadata import parse_overrides


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--profile", help="Select an entry profile instead of build.profile")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE",
                        help="Override an entry parameter with a YAML value (dotted key, repeatable)")
    parser.add_argument("--extension", type=Path, action="append", default=[],
                        help="Python file or directory containing decorated extensions; repeatable")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() not in {".docx", ".md"} or output.exists():
        parser.error("Choose a new .docx or .md output file")
    try:
        engine = RenderEngine()
        options = dict(engine=engine, profile=args.profile, overrides=parse_overrides(args.overrides))
        engine.load_extensions(*args.extension)
        if output.suffix.lower() == ".md":
            data = expanded_markdown(args.source, output.parent, **options)
        else:
            data = render_docx(args.source, output_dir=output.parent, **options)
        with output.open("xb") as stream:
            stream.write(data)
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
